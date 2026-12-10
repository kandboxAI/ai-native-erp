from datetime import datetime, time, timedelta
from sqlalchemy import func, or_
from sqlmodel import select
from app.auth.scope_filters import scoped_conditions, resolve_effective_data_scope
from app.core.exceptions import AppException
from app.framework.datetime_local import LOCAL_TIMEZONE
from app.modules.education.models import EduClass, EduTeacher, EduClassHeadTeacher, EduClassMember, EduStudent, EduAttendanceSession, EduAttendanceRecord
from app.modules.education.scope import _open
from app.modules.education.dormitory_models import EduDormAssignment, EduDormCheck, EduDormCheckLine
from app.modules.education.dormitory_repository import stay_student_filters
from app.modules.masterdata.models import MdPerson
from app.modules.hygiene.models import EduHygieneReport
from app.modules.file.service import PHOTO_MAX_BYTES, register_file_access, register_file_scene, service as file_service

from .models import EduDutyEightPunch as Punch

# 现场照片统一使用文件模块（file-attachment-design.md）
BUSINESS_TYPE = "edu_safe_duty_punch"
SCENE_PHOTO = "duty_punch_photo"
register_file_scene(SCENE_PHOTO, kinds={"image"}, max_bytes=PHOTO_MAX_BYTES, max_count=1)


def assignments(user, day, action="list", teacher=False):
    stmt = select(EduClass, EduTeacher, MdPerson.full_name).join(EduClassHeadTeacher,
        (EduClassHeadTeacher.class_id == EduClass.id) & (EduClassHeadTeacher.org_id == EduClass.org_id)).join(
        EduTeacher, EduTeacher.id == EduClassHeadTeacher.teacher_id).join(
        MdPerson, MdPerson.party_id == EduTeacher.party_id).where(
        _open(EduClassHeadTeacher, day), EduClass.deleted_at.is_(None), EduTeacher.deleted_at.is_(None),
        MdPerson.deleted_at.is_(None))
    if teacher:
        stmt = stmt.where(EduTeacher.party_id == user.party_id)
    else:
        permission = f"duty_eight:{action}"
        scope = resolve_effective_data_scope(user, permission)
        if scope in ("self", "related"):
            stmt = stmt.where(EduTeacher.party_id == user.party_id)
        else:
            stmt = stmt.where(*scoped_conditions(EduClass, user, permission))
    return stmt.distinct()


async def require_assignment(session, user, day, class_id, teacher_id=None, action="detail", teacher=False, lock=False):
    if lock:
        # Serialize submissions for this class, including two simultaneous requests for one slot.
        await session.exec(select(EduClass.id).where(EduClass.id == class_id).with_for_update())
    stmt = assignments(user, day, action, teacher).where(EduClass.id == class_id)
    if teacher_id:
        stmt = stmt.where(EduTeacher.id == teacher_id)
    rows = (await session.exec(stmt)).all()
    if not rows:
        raise AppException("班主任任职记录不存在、已失效或无权访问该班八到", 404)
    if len(rows) > 1:
        raise AppException("当前账号对应多个教师档案，请先核对教师身份", 409)
    return rows[0]


async def list_assignments(session, user, day, params, teacher=False):
    stmt = assignments(user, day, teacher=teacher)
    if params.class_id:
        stmt = stmt.where(EduClass.id == params.class_id)
    if params.keyword:
        term = "%" + params.keyword.strip() + "%"
        stmt = stmt.where(or_(EduClass.class_name.ilike(term), MdPerson.full_name.ilike(term)))
    total = (await session.exec(select(func.count()).select_from(stmt.subquery()))).one()
    rows = (await session.exec(stmt.order_by(EduClass.class_name, EduClass.id, EduTeacher.id)
        .offset((params.page-1)*params.page_size).limit(params.page_size))).all()
    return rows, total


async def evidence(session, class_ids, day, full=False, pairs=None):
    punches = select(Punch).where(Punch.class_id.in_(class_ids), Punch.date == day)
    if pairs is not None:
        from sqlalchemy import tuple_
        punches = punches.where(tuple_(Punch.class_id, Punch.teacher_id).in_(pairs))
    punched = (await session.exec(punches)).all()
    photos = {}
    if full and punched:
        grouped = await file_service.items_for_business(session, BUSINESS_TYPE, [p.id for p in punched])
        photos = {punch_id: items[0] for punch_id, items in grouped.items() if items}
    attendance = (await session.exec(select(EduAttendanceSession).join(EduClass,
        (EduClass.id == EduAttendanceSession.class_id) & (EduClass.org_id == EduAttendanceSession.org_id)).where(
        EduAttendanceSession.class_id.in_(class_ids), EduAttendanceSession.session_date == day,
        EduAttendanceSession.session_type_code == "class",
        func.coalesce(EduAttendanceSession.flex_form["status"].as_string(), "confirmed") == "confirmed",
        select(EduAttendanceRecord.id).where(EduAttendanceRecord.session_id == EduAttendanceSession.id,
            EduAttendanceRecord.org_id == EduAttendanceSession.org_id).exists()))).all()
    hygiene = (await session.exec(select(EduHygieneReport).join(EduClass,
        (EduClass.id == EduHygieneReport.class_id) & (EduClass.org_id == EduHygieneReport.org_id)).where(
        EduHygieneReport.class_id.in_(class_ids), EduHygieneReport.date == day,
        EduHygieneReport.deleted_at.is_(None)))).all()
    # Determine membership and residence at the end of the selected date, matching dorm roster semantics.
    # Weekend coverage uses stay registrations only (same rule as dorm check roster).
    end = datetime.combine(day + timedelta(days=1), time.min, tzinfo=LOCAL_TIMEZONE)
    residents = (await session.exec(select(EduClassMember.class_id, EduDormAssignment.id, EduStudent.id)
        .join(EduStudent, (EduStudent.id == EduClassMember.student_id) & (EduStudent.org_id == EduClassMember.org_id))
        .join(EduDormAssignment, (EduDormAssignment.student_id == EduStudent.id) & (EduDormAssignment.org_id == EduStudent.org_id))
        .where(EduClassMember.class_id.in_(class_ids), _open(EduClassMember, day),
            EduStudent.deleted_at.is_(None), EduDormAssignment.check_in_at < end,
            or_(EduDormAssignment.checkout_at.is_(None), EduDormAssignment.checkout_at >= end),
            *stay_student_filters(EduStudent.id, day)).distinct())).all()
    lines = (await session.exec(select(EduDormCheckLine.assignment_id, EduDormCheckLine.student_id, EduDormCheck.updated_at)
        .join(EduDormCheck, (EduDormCheck.id == EduDormCheckLine.check_id) & (EduDormCheck.org_id == EduDormCheckLine.org_id))
        .join(EduDormAssignment, (EduDormAssignment.id == EduDormCheckLine.assignment_id) &
            (EduDormAssignment.org_id == EduDormCheckLine.org_id) & (EduDormAssignment.student_id == EduDormCheckLine.student_id))
        .where(EduDormCheck.check_date == day, EduDormAssignment.id.in_([r[1] for r in residents])))).all()
    return punched, attendance, hygiene, residents, lines, photos


async def save(session, user, body, assignment, now):
    cls, teacher, name = assignment
    existing = (await session.exec(select(Punch.id).where(Punch.teacher_id == teacher.id,
        Punch.class_id == cls.id, Punch.date == now.date(), Punch.slot_key == body.slot_key))).first()
    if existing:
        raise AppException("该到岗项今天已提交，请勿重复打卡", 409)
    row = Punch(org_id=cls.org_id, teacher_id=teacher.id, class_id=cls.id, date=now.date(),
        teacher=name, class_name=cls.class_name, slot_key=body.slot_key, punched_at=now,
        remark=body.remark, created_by=user.user_id)
    session.add(row)
    await session.flush()
    await file_service.bind(session, [body.photo_id], user=user, org_id=cls.org_id, scene_code=SCENE_PHOTO,
        business_type_code=BUSINESS_TYPE, business_id=row.id)
    return row


async def _can_read_punch_files(session, user, punch_id) -> bool:
    """到岗照片：打卡教师本人，或有一天八到详情权限且能查看该班级到岗的人。"""
    punch = await session.get(Punch, punch_id)
    if punch is None:
        return False
    if punch.created_by == user.user_id:
        return True
    if "duty_eight:detail" not in user.permissions:
        return False
    try:
        await require_assignment(session, user, punch.date, punch.class_id, punch.teacher_id)
    except AppException:
        return False
    return True


register_file_access(BUSINESS_TYPE, _can_read_punch_files)
