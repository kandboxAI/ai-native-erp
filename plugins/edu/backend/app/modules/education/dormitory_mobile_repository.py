from datetime import datetime, time, timedelta
from uuid import UUID
from sqlalchemy import or_
from sqlalchemy.orm import defer
from sqlmodel import select
from app.auth.scope_filters import resolve_effective_data_scope, scoped_conditions
from app.core.exceptions import AppException
from app.framework.datetime_local import LOCAL_TIMEZONE, format_display_datetime
from app.modules.file.models import FileAttachment
from app.modules.file.service import file_item, service as file_service
from app.modules.hygiene.repository import teacher_classes
from app.modules.user_profile.models import SysUser
from app.modules.masterdata.models import MdPerson
from .models import EduStudent, EduClass, EduClassMember
from .scope import _open
from .dormitory_repository import DORM_CHECK_BUSINESS, SCENE_CHECK_PHOTO, SCENE_MOBILE_PHOTO, stay_student_filters
from .dormitory_models import EduDormRoom as Room, EduDormBed as Bed, EduDormAssignment as Assignment, EduDormCheck as Check, EduDormCheckLine as Line
from .dormitory_duty_repository import DutyAccess


async def access(session, user, write=False):
    permission = 'dormitory:check:manage' if write else 'dormitory:list'
    # School staff use existing configured permissions. A homeroom teacher's separate
    # mobile capability is limited to students of actual current headteacher classes.
    broad_read = 'dormitory:list' in user.permissions and resolve_effective_data_scope(user, 'dormitory:list') not in ('self','related')
    broad_write = broad_read and 'dormitory:check:manage' in user.permissions and resolve_effective_data_scope(user, 'dormitory:check:manage') not in ('self','related')
    if broad_write:
        return permission
    if user.party_id and (await session.exec(teacher_classes(user))).first():
        return None
    if broad_read and not write:
        return 'dormitory:list'
    raise AppException('仅在任班主任或具有住宿查寝权限的工作人员可使用', 403)


async def roster_rows(session, user, day, permission, room_id=None, class_id=None, building=None):
    end = datetime.combine(day + timedelta(days=1), time.min, tzinfo=LOCAL_TIMEZONE)
    # 一名学生可能同时属于多个班级；班级仅作展示及范围筛选，不能把入住记录展开成多人。
    # 先限制可见班级，再取最近生效的一条，避免取到其他班级而绕过班主任/班级筛选。
    klass = select(EduClassMember.class_id).join(
        EduClass, (EduClass.id == EduClassMember.class_id) & (EduClass.org_id == EduClassMember.org_id)
    ).where(
        EduClassMember.student_id == EduStudent.id, EduClassMember.org_id == Room.org_id,
        _open(EduClassMember, day), EduClass.deleted_at.is_(None),
    )
    if not permission:
        klass = klass.where(EduClass.id.in_(teacher_classes(user).with_only_columns(EduClass.id)))
    if class_id:
        klass = klass.where(EduClass.id == class_id)
    klass = klass.order_by(EduClassMember.valid_from.desc(), EduClassMember.id.desc()).limit(1).correlate(EduStudent, Room).scalar_subquery()
    stmt = select(Room, Bed, Assignment, EduStudent, MdPerson.full_name, EduClass).join(
        Bed, (Bed.room_id == Room.id) & (Bed.org_id == Room.org_id)).join(
        Assignment, (Assignment.bed_id == Bed.id) & (Assignment.org_id == Room.org_id)).join(
        EduStudent, (EduStudent.id == Assignment.student_id) & (EduStudent.org_id == Room.org_id)).join(
        MdPerson, MdPerson.party_id == EduStudent.party_id).join(
        EduClass, (EduClass.id == klass) & (EduClass.org_id == Room.org_id)).where(
        Room.is_active, EduStudent.deleted_at.is_(None), MdPerson.deleted_at.is_(None),
        EduClass.deleted_at.is_(None), Assignment.check_in_at < end,
        or_(Assignment.checkout_at.is_(None), Assignment.checkout_at >= end))
    # 周五至周日只返回有留宿登记的学生；无留宿的宿舍不会出现在查寝列表。
    if stay_filters := stay_student_filters(EduStudent.id, day):
        stmt = stmt.where(*stay_filters)
    if isinstance(permission, DutyAccess):
        stmt = stmt.where(Room.org_id == permission.org_id)
    elif permission:
        stmt = stmt.where(*scoped_conditions(Room, user, permission), *scoped_conditions(EduStudent, user, permission),
            *scoped_conditions(Room, user, "dormitory:list"), *scoped_conditions(EduStudent, user, "dormitory:list"))
    if room_id:
        stmt = stmt.where(Room.id == room_id)
    if building is not None:
        stmt = stmt.where(Room.building == building)
    return (await session.exec(stmt.order_by(Room.building, Room.room_no, Room.id, Bed.bed_no))).all()


async def checks(session, room_ids, day, full=True):
    stmt = select(Check).where(Check.room_id.in_(room_ids), Check.check_date == day)
    if not full:
        stmt = stmt.options(defer(Check.flex_form))
    rows = (await session.exec(stmt.order_by(Check.updated_at.desc(), Check.id.desc()))).all()
    latest = {}
    for row in rows:
        latest.setdefault(row.room_id, row)
    lines = (await session.exec(select(Line).where(Line.check_id.in_([r.id for r in latest.values()])))).all()
    return latest, {(l.check_id, l.assignment_id, l.student_id): l for l in lines}


def people(rows, check, lines):
    result = []
    for room, bed, assignment, student, name, cls in rows:
        line = lines.get((check.id, assignment.id, student.id)) if check else None
        result.append(dict(student=str(student.id), student_no=student.student_no, student_name=name,
            class_id=str(cls.id), class_name=cls.class_name, bed_no=bed.bed_no,
            can_use_in_portrait=line.can_use_in_portrait if line else True, status=line.status if line else '在寝', checked=bool(line)))
    return result


async def room_item(session, rows, check, lines, user, full=False, staff=False):
    room = rows[0][0]
    occupants = people(rows, check, lines)
    completed = all(p['checked'] for p in occupants)
    record = None
    if check and any(p['checked'] for p in occupants):
        issues = [p for p in occupants if p['checked'] and p['status'] != '在寝']
        submissions = (check.flex_form or {}).get('mobile_submissions', {}) if full else {}
        own = submissions.get(str(user.user_id))
        # Do not return another teacher's photo or private note to a homeroom teacher.
        staff = full and staff
        chosen = (submissions.get(str(check.updated_by)) or max(submissions.values(), key=lambda s:s['checked_at'], default=None)) if staff else own
        actor = await session.get(SysUser, check.updated_by or check.created_by) if staff and not chosen else None
        record = dict(id=str(check.id), version=check.version, date=str(check.check_date), building=room.building,
            room=room.room_no, result=' '.join(f"{p['student_name']}·{p['status']}" for p in issues) or '全部在寝',
            checked_at=chosen['checked_at'] if chosen else format_display_datetime(check.updated_at),
            inspector=chosen['inspector'] if chosen else actor.display_name if actor else '',
            remark=chosen['remark'] if chosen else check.remark if staff else '', occupants=occupants)
        if full:
            if chosen:
                photo = await session.get(FileAttachment, UUID(chosen['photo_file_id'])) if chosen.get('photo_file_id') else None
                record['photos'] = [file_item(photo)] if photo is not None else []
            else:
                record['photos'] = (await file_service.items_for_business(session, DORM_CHECK_BUSINESS, [check.id], scene_code=SCENE_CHECK_PHOTO))[check.id] if staff else []
    return dict(room_id=str(room.id), building=room.building, room=room.room_no, occupants=occupants,
        check=record if completed else None, record=record if full else None,
        check_id=str(check.id) if check else None, version=check.version if check else None)


async def room_lock(session, room_id):
    await session.exec(select(Room.id).where(Room.id == room_id).with_for_update())


async def save(session, user, body, rows, now):
    room = rows[0][0]
    latest, lines = await checks(session, [room.id], now.date())
    check = latest.get(room.id)
    if (check and (body.check_id != check.id or body.version != check.version)) or (not check and (body.check_id or body.version)):
        raise AppException('查寝记录已更新，请重新加载后提交', 409)
    expected = {student.id for _,_,_,student,_,_ in rows}
    actual = [p.student_id for p in body.occupants]
    if len(actual) != len(set(actual)) or set(actual) != expected:
        raise AppException('入住名单已变化或提交名单不完整，请重新加载查寝名单', 409)
    actor = await session.get(SysUser, user.user_id)
    if not actor or actor.deleted_at or not actor.is_active:
        raise AppException('当前账号不可用', 403)
    if not check:
        check = Check(org_id=room.org_id, room_id=room.id, check_date=now.date(), source='mobile',
            created_by=user.user_id, updated_by=user.user_id)
        session.add(check)
        await session.flush()
    else:
        check.version += 1
    check.updated_by, check.updated_at = user.user_id, now
    submissions = dict((check.flex_form or {}).get('mobile_submissions', {}))
    previous = submissions.get(str(user.user_id), {}).get('photo_file_id')
    if previous and previous != str(body.photo_id):
        old = await session.get(FileAttachment, UUID(previous))
        if old is not None:
            await file_service.delete_row(session, old)
    if previous != str(body.photo_id):
        await file_service.bind(session, [body.photo_id], user=user, org_id=check.org_id, scene_code=SCENE_MOBILE_PHOTO,
            business_type_code=DORM_CHECK_BUSINESS, business_id=check.id)
    submissions[str(user.user_id)] = dict(photo_file_id=str(body.photo_id), remark=body.remark,
        inspector=actor.display_name, checked_at=format_display_datetime(now), student_ids=[str(s) for s in expected])
    check.flex_form = {**(check.flex_form or {}), 'mobile_submissions':submissions}
    session.add(check)
    marks = {p.student_id:p.status for p in body.occupants}
    for _,bed,assignment,student,name,cls in rows:
        line = lines.get((check.id, assignment.id, student.id))
        if not line:
            # A changed residence may have a previous line in the same room/day.
            line = (await session.exec(select(Line).where(Line.check_id == check.id, Line.student_id == student.id))).first()
        if not line:
            line = Line(org_id=room.org_id, check_id=check.id, student_id=student.id, created_by=user.user_id)
        line.assignment_id, line.student_name, line.student_no = assignment.id, name, student.student_no
        line.class_name, line.bed_no, line.status = cls.class_name, bed.bed_no, marks[student.id]
        inclusion = next(p.can_use_in_portrait for p in body.occupants if p.student_id == student.id)
        if inclusion is not None and line.can_use_in_portrait != inclusion:
            line.can_use_in_portrait = inclusion
            from .student_portrait_scope_service import invalidate_sources
            await invalidate_sources(session, [student.id], room.org_id, user.user_id)
        line.updated_at, line.updated_by = now, user.user_id
        session.add(line)
    await session.flush()
    return dict(id=str(check.id), version=check.version, checked_at=format_display_datetime(now))
