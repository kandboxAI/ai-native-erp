"""住宿查询、历史快照和事务内床位锁。"""
from datetime import date, datetime, time, timedelta
from uuid import UUID
from sqlalchemy import or_, func, true
from sqlmodel import select
from app.auth.scope_filters import scoped_conditions, register_related_scope, resolve_write_org_id, accessible_org_ids, resolve_effective_data_scope, org_column_scope_condition
from app.core.exceptions import AppException
from app.framework.db.models import utc_now
from app.framework.db.list_sorting import sort_list_records
from app.framework.datetime_local import local_now, format_display_datetime
from app.modules.file.service import PHOTO_MAX_BYTES, register_file_access, register_file_scene, service as file_service
from app.modules.masterdata.models import MdPerson
from app.modules.user_profile.models import SysUser
from .models import EduStudent, EduClass, EduClassMember, EduClassHeadTeacher, EduTeacher
from .organization_rules import school_family_ids
from .scope import visible_student_condition
from .scope import _open
from .phone_repository import teacher_name
from .dormitory_models import EduDormRoom as Room, EduDormBed as Bed, EduDormAssignment as Assignment, EduDormAdjustment as Adjustment, EduDormStay as Stay, EduDormCheck as Check, EduDormCheckLine as Line, EduDormRoomClass as RoomClass


def weekend_friday_of(day: date) -> date | None:
    """周五至周日归属该周末的星期五；周一至周四返回 None（工作日查寝按全部在住）。"""
    if day.weekday() < 4:
        return None
    return day - timedelta(days=day.weekday() - 4)


def stay_student_filters(student_id_column, day: date) -> list:
    """周末查寝仅保留已登记留宿且未取消的学生；工作日返回空列表。"""
    friday = weekend_friday_of(day)
    if friday is None:
        return []
    return [student_id_column.in_(
        select(Stay.student_id).where(
            Stay.weekend_friday == friday,
            Stay.cancelled_at.is_(None),
            or_(Stay.stay_dates.is_(None), Stay.stay_dates.contains([day.isoformat()])),
        )
    )]


# 房间/空床是组织内共享资源；在住学生身份仍逐条按 student 数据范围过滤。
# 否则关联范围的班主任无法给本班学生分配尚无人入住的宿舍。
register_related_scope('edu_dorm_room', lambda t, u: true() if u.org_access_mode_code == 'all' else t.org_id.in_(accessible_org_ids(u)))
for table in (Assignment, Adjustment, Stay, Line):
    register_related_scope(table.__tablename__, lambda t, u: visible_student_condition(t.student_id, u))
register_related_scope('edu_dorm_check', lambda t, u: t.id.in_(select(Line.check_id).where(visible_student_condition(Line.student_id, u))))


# 查寝照片统一使用文件模块（file-attachment-design.md）：管理端一张、移动端每位查寝人一张
DORM_CHECK_BUSINESS = "edu_dorm_check"
SCENE_CHECK_PHOTO = "dorm_check_photo"
SCENE_MOBILE_PHOTO = "dorm_mobile_photo"
register_file_scene(SCENE_CHECK_PHOTO, kinds={"image"}, max_bytes=PHOTO_MAX_BYTES, max_count=1)
register_file_scene(SCENE_MOBILE_PHOTO, kinds={"image"}, max_bytes=PHOTO_MAX_BYTES, max_count=1)


async def student_in_scope(session, student_id, user, permission='dormitory:list'):
    return (await session.exec(select(EduStudent.id).where(EduStudent.id == student_id, *scoped_conditions(EduStudent, user, permission)))).first() is not None


def stay_head_class_ids(user, permission):
    """留宿关联范围只认当前班主任任职，不含任课或监护关系。"""
    today = local_now().date()
    conditions = [EduClass.deleted_at.is_(None), EduClassHeadTeacher.org_id == EduClass.org_id,
        EduTeacher.party_id == user.party_id, EduTeacher.deleted_at.is_(None),
        EduTeacher.is_active.is_(True), _open(EduClassHeadTeacher, today)]
    org_scope = org_column_scope_condition(EduClass.org_id, user, permission)
    if org_scope is not None:
        conditions.append(org_scope)
    return (select(EduClass.id).join(EduClassHeadTeacher, EduClassHeadTeacher.class_id == EduClass.id)
        .join(EduTeacher, EduTeacher.id == EduClassHeadTeacher.teacher_id).where(*conditions).correlate(None))


def stay_scope_conditions(model, user, permission='dormitory:list'):
    if resolve_effective_data_scope(user, permission) != 'related':
        return scoped_conditions(model, user, permission)
    # 替换通用的“任课/监护也可见”关联规则；软删除仍复用公共条件，完整范围由下方班主任关系约束。
    conditions = scoped_conditions(model, user)
    classes = stay_head_class_ids(user, permission)
    if model is EduClass:
        conditions.append(EduClass.id.in_(classes))
    else:
        today = local_now().date()
        students = (select(EduStudent.id).join(EduClassMember, EduClassMember.student_id == EduStudent.id)
            .join(EduClass, EduClass.id == EduClassMember.class_id)
            .where(EduStudent.deleted_at.is_(None), EduClassMember.org_id == EduStudent.org_id,
                EduClassMember.org_id == EduClass.org_id, EduClass.id.in_(classes),
                _open(EduClassMember, today)).correlate(None))
        column = model.id if model is EduStudent else model.student_id
        conditions.append(column.in_(students))
    return conditions


async def require_stay_student(session, student_id, user):
    conditions = stay_scope_conditions(EduStudent, user, 'dormitory:list')
    conditions += stay_scope_conditions(EduStudent, user, 'dormitory:stay:manage')
    if (await session.exec(select(EduStudent.id).where(EduStudent.id == student_id, *conditions))).first() is None:
        raise AppException('学生不存在或不在当前账号的留宿管理范围内', 404)


async def require(session, model, id, user, permission='dormitory:list', lock=False):
    stmt = select(model).where(model.id == id, *scoped_conditions(model, user, permission))
    row = (await session.exec(stmt.with_for_update().execution_options(populate_existing=True) if lock else stmt)).first()
    if row is None:
        raise AppException('记录不存在或无权访问', status_code=404)
    return row


async def operator(session, id):
    if not id:
        return ''
    row = await session.get(SysUser, id)
    return row.display_name if row else ''


async def student_info(session, student_id, user, permission='dormitory:list', day=None, lock=False):
    student = await require(session, EduStudent, student_id, user, permission, lock)
    person = await session.get(MdPerson, student.party_id)
    if person is None or person.deleted_at:
        raise AppException('学生人员档案不存在', status_code=409)
    day = day or local_now().date()
    klass = (await session.exec(select(EduClass).join(EduClassMember, EduClassMember.class_id == EduClass.id).where(EduClassMember.student_id == student.id, EduClassMember.valid_from <= day, or_(EduClassMember.valid_to.is_(None), EduClassMember.valid_to > day), EduClass.deleted_at.is_(None)).order_by(EduClassMember.valid_from.desc(), EduClass.id))).first()
    return student, {'student': str(student.id), 'student_id': str(student.id), 'student_no': student.student_no, 'student_name': person.full_name, 'gender': {'male':'男','female':'女'}.get(person.gender_code, ''), 'is_active': student.is_active, 'status_code': student.status_code, 'class_name': klass.class_name if klass else '', 'class_id': str(klass.id) if klass else '', 'homeroom': await teacher_name(session, klass.id, day) if klass else ''}


async def bed_room(session, id, user, permission='dormitory:list', lock=False):
    # 床位按固定 UUID 顺序加锁；关联房间必须通过数据范围。
    bed = (await session.exec(select(Bed).where(Bed.id == id).with_for_update() if lock else select(Bed).where(Bed.id == id))).first()
    if not bed:
        raise AppException('床位不存在', status_code=404)
    room = await require(session, Room, bed.room_id, user, permission, lock)
    return bed, room


def bed_text(room, bed):
    return f'{room.building} {room.room_no}-{bed.bed_no}'


async def assignment_item(session, row, user):
    _, info = await student_info(session, row.student_id, user)
    bed = await session.get(Bed, row.bed_id)
    room = await session.get(Room, bed.room_id)
    return dict(info, id=str(row.id), room_id=str(room.id), bed_id=str(bed.id), building=room.building, room_no=room.room_no, bed_no=bed.bed_no, check_in_date=format_display_datetime(row.check_in_at)[:10], status='已退宿' if row.checkout_at else '在住', checkout_at=format_display_datetime(row.checkout_at), checkout_reason=row.checkout_reason)


async def rooms(session, user):
    rows = (await session.exec(select(Room).where(*scoped_conditions(Room, user, 'dormitory:list')).order_by(Room.building, Room.room_no))).all()
    result = []
    for room in rows:
        beds = (await session.exec(select(Bed).where(Bed.room_id == room.id, Bed.is_active == True).order_by(Bed.bed_no))).all()
        assignments = (await session.exec(select(Assignment).where(Assignment.bed_id.in_([b.id for b in beds]), Assignment.checkout_at.is_(None)))).all() if beds else []
        allowed = set((await session.exec(select(EduStudent.id).where(EduStudent.id.in_([a.student_id for a in assignments]), *scoped_conditions(EduStudent, user, 'dormitory:list')))).all()) if assignments else set()
        infos = [(await student_info(session, a.student_id, user))[1] for a in assignments if a.student_id in allowed]
        occupied = len(assignments)
        bindings = await room_class_items(session, room.id)
        classes = _join_names([item['class_name'] for item in bindings], [i['class_name'] for i in infos])
        teachers = _join_names([item['head_teacher_name'] for item in bindings], [i['homeroom'] for i in infos if i['homeroom'] != '未设置班主任'])
        result.append({'room': dict(id=str(room.id), building=room.building, floor=room.floor, room_no=room.room_no, gender=room.gender, manager=room.manager, bed_count=len(beds), status='启用' if room.is_active else '停用', bindings=bindings), 'occupied':occupied, 'vacant':len(beds)-occupied, 'full':occupied >= len(beds), 'rate':round(occupied/len(beds)*100, 1) if beds else 0, 'classes': classes, 'homeroom_teachers': teachers, 'beds':[dict(id=str(b.id), bed_no=b.bed_no, available=b.id not in {a.bed_id for a in assignments}) for b in beds]})
    return result


async def lock_check_in_org(session, user):
    org_id = resolve_write_org_id(user, None, 'dormitory:checkin')
    from app.modules.organization.models import SysOrg
    await session.exec(select(SysOrg).where(SysOrg.id == org_id).with_for_update())
    return org_id


async def lock_room_org(session, user):
    from app.auth.scope_filters import resolve_effective_data_scope
    if resolve_effective_data_scope(user, 'dormitory:room:manage') == 'related':
        raise AppException('宿舍建档需要学校或组织数据范围', status_code=403)
    org_id = resolve_write_org_id(user, None, 'dormitory:room:manage')
    # 锁组织，串行化同组织宿舍建档。
    from app.modules.organization.models import SysOrg
    await session.exec(select(SysOrg).where(SysOrg.id == org_id).with_for_update())
    return org_id


async def room_import_keys(session, user):
    org_id = await lock_room_org(session, user)
    return set((await session.exec(select(Room.building, Room.room_no).where(Room.org_id == org_id))).all())


def extra_bed_numbers(existing: list[str], count: int) -> list[str]:
    """在已有床位号之后继续编号。纯数字床位按数值递增，避免和 01、02 重复。"""
    numbers = [int(no) for no in existing if str(no).isdigit()]
    start = max(numbers) if numbers else len(existing)
    return [f'{start + offset:02}' for offset in range(1, count + 1)]


def _join_names(*groups) -> list[str]:
    names = []
    for group in groups:
        for name in group:
            if name and name not in names:
                names.append(name)
    return names


async def room_class_items(session, room_id):
    """宿舍绑定的班级和班主任。未指定班主任时，用该班当前任职。"""
    rows = (await session.exec(select(RoomClass).where(RoomClass.room_id == room_id).order_by(RoomClass.created_at, RoomClass.id))).all()
    items = []
    for row in rows:
        klass = await session.get(EduClass, row.class_id)
        if klass is None or klass.deleted_at is not None:
            continue
        teacher_id = str(row.head_teacher_id) if row.head_teacher_id else ""
        teacher_name = ""
        if row.head_teacher_id:
            teacher = await session.get(EduTeacher, row.head_teacher_id)
            person = await session.get(MdPerson, teacher.party_id) if teacher is not None and teacher.deleted_at is None else None
            teacher_name = person.full_name if person is not None and person.deleted_at is None else ""
        else:
            teacher_id, teacher_name = await current_head_teacher(session, row.class_id)
        items.append({"class_id": str(row.class_id), "class_name": klass.class_name, "head_teacher_id": teacher_id, "head_teacher_name": teacher_name})
    return items


async def ensure_room_refs(session, body, user, org_id):
    family = await school_family_ids(session, org_id)
    seen = set()
    for item in body.bindings:
        if item.class_id in seen:
            raise AppException('同一宿舍不能重复绑定班级', status_code=409)
        seen.add(item.class_id)
        klass = await require(session, EduClass, item.class_id, user, 'dormitory:list')
        if klass.deleted_at is not None or not klass.is_active:
            raise AppException('班级不存在或已停用', status_code=409)
        if klass.org_id not in family:
            raise AppException('班级不属于当前学校', status_code=409)
        if item.head_teacher_id:
            teacher = await require(session, EduTeacher, item.head_teacher_id, user, 'dormitory:list')
            if teacher.deleted_at is not None or not teacher.is_active:
                raise AppException('班主任不存在或已停用', status_code=409)
            if teacher.org_id not in family:
                raise AppException('班主任不属于当前学校', status_code=409)


def apply_room_fields(room, body, user):
    room.building = body.building
    room.floor = body.floor
    room.room_no = body.room_no
    room.gender = body.gender
    room.manager = body.manager
    room.is_active = body.status == '启用'
    room.updated_by = user.user_id
    room.updated_at = utc_now()


async def replace_room_classes(session, room, bindings, user):
    existing = list((await session.exec(select(RoomClass).where(RoomClass.room_id == room.id))).all())
    for row in existing:
        await session.delete(row)
    await session.flush()
    session.add_all([
        RoomClass(org_id=room.org_id, room_id=room.id, class_id=item.class_id, head_teacher_id=item.head_teacher_id, created_by=user.user_id, updated_by=user.user_id)
        for item in bindings
    ])


async def resize_beds(session, room, bed_count, user):
    beds = list((await session.exec(select(Bed).where(Bed.room_id == room.id).order_by(Bed.bed_no, Bed.id))).all())
    if bed_count == len(beds):
        return
    if bed_count > len(beds):
        session.add_all([
            Bed(org_id=room.org_id, room_id=room.id, bed_no=bed_no, created_by=user.user_id)
            for bed_no in extra_bed_numbers([bed.bed_no for bed in beds], bed_count - len(beds))
        ])
        return
    assigned = {
        item[0] if isinstance(item, tuple) else item
        for item in (await session.exec(select(Assignment.bed_id).where(Assignment.bed_id.in_([bed.id for bed in beds])))).all()
    }
    removable = [bed for bed in reversed(beds) if bed.id not in assigned]
    remove_count = len(beds) - bed_count
    if len(removable) < remove_count:
        raise AppException('床位数不能少于已有入住记录的床位', status_code=409)
    for bed in removable[:remove_count]:
        await session.delete(bed)


async def room_create(session, body, user):
    org_id = await lock_room_org(session, user)
    if (await session.exec(select(Room).where(Room.org_id == org_id, Room.building == body.building, Room.room_no == body.room_no))).first():
        raise AppException('该楼栋房间已存在', status_code=409)
    await ensure_room_refs(session, body, user, org_id)
    room = Room(org_id=org_id, created_by=user.user_id)
    apply_room_fields(room, body, user)
    session.add(room)
    await session.flush()
    session.add_all([Bed(org_id=org_id, room_id=room.id, bed_no=f'{n:02}', created_by=user.user_id) for n in range(1, body.bed_count+1)])
    await replace_room_classes(session, room, body.bindings, user)
    await session.flush()
    return {'id':str(room.id)}


async def room_update(session, room_id, body, user):
    org_id = await lock_room_org(session, user)
    room = await require(session, Room, room_id, user, 'dormitory:room:manage', lock=True)
    if (await session.exec(select(Room.id).where(Room.org_id == org_id, Room.building == body.building, Room.room_no == body.room_no, Room.id != room.id))).first():
        raise AppException('该楼栋房间已存在', status_code=409)
    await ensure_room_refs(session, body, user, org_id)
    if body.gender != room.gender:
        occupied = (await session.exec(select(Assignment.student_id).join(Bed, Bed.id == Assignment.bed_id).where(Bed.room_id == room.id, Assignment.checkout_at.is_(None)))).all()
        for student_id in occupied:
            student = await session.get(EduStudent, student_id)
            person = await session.get(MdPerson, student.party_id) if student is not None else None
            gender = {'male': '男', 'female': '女'}.get(person.gender_code, '') if person is not None else ''
            if gender and gender != body.gender:
                raise AppException('宿舍内已有学生，不能改成另一性别', status_code=409)
    apply_room_fields(room, body, user)
    await resize_beds(session, room, body.bed_count, user)
    await replace_room_classes(session, room, body.bindings, user)
    session.add(room)
    await session.flush()
    return {'id': str(room.id)}


async def room_delete(session, room_id, user):
    await lock_room_org(session, user)
    room = await require(session, Room, room_id, user, 'dormitory:room:manage', lock=True)
    beds = list((await session.exec(select(Bed).where(Bed.room_id == room.id))).all())
    bed_ids = [bed.id for bed in beds]
    if bed_ids and (await session.exec(select(Assignment.id).where(Assignment.bed_id.in_(bed_ids)))).first():
        raise AppException('该宿舍已有入住记录，不能删除。可改为停用。', status_code=409)
    if (await session.exec(select(Check.id).where(Check.room_id == room.id))).first():
        raise AppException('该宿舍已有查寝记录，不能删除。可改为停用。', status_code=409)
    for row in (await session.exec(select(RoomClass).where(RoomClass.room_id == room.id))).all():
        await session.delete(row)
    for bed in beds:
        await session.delete(bed)
    await session.delete(room)
    return {'id': str(room.id)}


def lodging_rejection(student, info, bed, room, *, allowed_org_ids: set[UUID] | None = None):
    if not student.is_active or student.status_code != 'enrolled':
        return '只有启用的在校学生可办理入住'
    if not room.is_active or not bed.is_active:
        return '宿舍或床位已停用'
    # 宿舍可建在学校，班级/学生在校区；同校系（学校+校区）视为同一学校
    if allowed_org_ids is not None:
        if student.org_id not in allowed_org_ids or room.org_id not in allowed_org_ids:
            return '学生与宿舍必须属于同一学校'
    elif student.org_id != room.org_id:
        return '学生与宿舍必须属于同一学校'
    if info['gender'] != room.gender:
        return '学生性别未设置或与宿舍性别不一致'
    return None


def normalize_bed_no(value):
    text = str(value).strip()
    return text.zfill(2) if text.isdigit() and len(text) == 1 else text


async def find_import_bed(session, user, building, room_no, bed_no, permission='dormitory:checkin'):
    room = (await session.exec(select(Room).where(
        Room.building == building, Room.room_no == room_no, *scoped_conditions(Room, user, permission),
    ))).first()
    if room is None:
        return None, None
    bed = (await session.exec(select(Bed).where(Bed.room_id == room.id, Bed.bed_no == normalize_bed_no(bed_no)))).first()
    return bed, room


async def active_stay(session, *, student_id=None, bed_id=None):
    conditions = [Assignment.checkout_at.is_(None)]
    if student_id is not None:
        conditions.append(Assignment.student_id == student_id)
    if bed_id is not None:
        conditions.append(Assignment.bed_id == bed_id)
    return (await session.exec(select(Assignment.id).where(*conditions))).first()


async def check_in(session, body, user, check_in_at=None):
    """办理入住。不按班级限制，不同班级的学生可以住同一间宿舍。"""
    student, info = await student_info(session, body.student_id, user, 'dormitory:checkin', lock=True)
    bed, room = await bed_room(session, body.bed_id, user, 'dormitory:checkin', True)
    family = await school_family_ids(session, student.org_id)
    reason = lodging_rejection(student, info, bed, room, allowed_org_ids=family)
    if reason:
        raise AppException(reason, status_code=409)
    if await active_stay(session, student_id=student.id) or await active_stay(session, bed_id=bed.id):
        raise AppException('学生已有在住床位或目标床位已被占用', status_code=409)
    row = Assignment(org_id=student.org_id, student_id=student.id, bed_id=bed.id, check_in_at=check_in_at or utc_now(), created_by=user.user_id, updated_by=user.user_id)
    session.add(row)
    await session.flush()
    return {'id':str(row.id)}


_GENDER_LABEL = {"male": "男", "female": "女"}


async def allocate_bed_for_class(session, *, class_id: UUID, gender_code: str | None, org_id: UUID) -> UUID:
    bed, _ = await enrollment_bed(session, class_id=class_id, gender_code=gender_code, org_id=org_id, lock=True)
    return bed.id


async def enrollment_bed(session, *, class_id: UUID, gender_code: str | None, org_id: UUID,
                         reserved=(), lock: bool = False):
    """在已绑定该班的宿舍中按性别选取第一张启用空床；无线则失败。

    宿舍可挂在学校、班级在校区：按同校系（学校+校区）匹配，与宿舍绑定班级规则一致。
    """
    gender = _GENDER_LABEL.get(gender_code or "", "")
    if not gender:
        raise AppException("寄宿入学要求学生已设置性别，才能按班级自动分床", status_code=409)
    family = await school_family_ids(session, org_id)
    occupied = select(Assignment.bed_id).where(Assignment.checkout_at.is_(None))
    query = (
            select(Bed, Room)
            .join(Room, Room.id == Bed.room_id)
            .join(RoomClass, RoomClass.room_id == Room.id)
            .where(
                RoomClass.class_id == class_id,
                Room.org_id.in_(family),
                Room.is_active.is_(True),
                Room.gender == gender,
                Bed.is_active.is_(True),
                ~Bed.id.in_(occupied),
                Bed.id.not_in(reserved),
            )
            .order_by(Room.building, Room.room_no, Bed.bed_no, Bed.id)
            .limit(1)
    )
    result = (await session.exec(query.with_for_update(of=Bed) if lock else query)).first()
    if result is None:
        bound = (
            await session.exec(
                select(Room.id)
                .join(RoomClass, RoomClass.room_id == Room.id)
                .where(RoomClass.class_id == class_id, Room.org_id.in_(family), Room.is_active.is_(True))
            )
        ).first()
        if bound is None:
            raise AppException("该班尚未绑定宿舍，无法自动安排寄宿生床位", status_code=409)
        raise AppException(f"该班绑定宿舍中没有符合性别（{gender}）的空床，无法自动入住", status_code=409)
    return result


async def enroll_check_in(session, *, student: EduStudent, bed_id: UUID, user, check_in_at=None):
    """招生报到同事务入住：不走宿舍页面权限范围，仍校验性别/空床/在籍。"""
    person = await session.get(MdPerson, student.party_id)
    gender = _GENDER_LABEL.get(getattr(person, "gender_code", None) or "", "") if person else ""
    info = {"gender": gender}
    bed = await session.get(Bed, bed_id)
    if bed is None:
        raise AppException("床位不存在", status_code=409)
    room = await session.get(Room, bed.room_id)
    if room is None:
        raise AppException("宿舍不存在", status_code=409)
    family = await school_family_ids(session, student.org_id)
    reason = lodging_rejection(student, info, bed, room, allowed_org_ids=family)
    if reason:
        raise AppException(reason, status_code=409)
    if await active_stay(session, student_id=student.id) or await active_stay(session, bed_id=bed.id):
        raise AppException("学生已有在住床位或目标床位已被占用", status_code=409)
    row = Assignment(
        org_id=student.org_id,
        student_id=student.id,
        bed_id=bed.id,
        check_in_at=check_in_at or utc_now(),
        created_by=user.user_id,
        updated_by=user.user_id,
    )
    session.add(row)
    await session.flush()
    return {"id": str(row.id), "bed_id": str(bed.id)}


async def change(session, id, body, transfer, user, permission_override=None):
    permission = permission_override or ('dormitory:transfer' if transfer else 'dormitory:checkout')
    original = await require(session, Assignment, id, user, permission)
    # 同一学生先锁学生，再锁入住，再按固定顺序锁旧/新床位，避免跨房调宿死锁。
    student, info = await student_info(session, original.student_id, user, permission, lock=True)
    row = await require(session, Assignment, id, user, permission, True)
    if row.checkout_at:
        raise AppException('该入住记录已结束，请刷新页面', status_code=409)
    target_id = body.bed_id if transfer else row.bed_id
    await session.exec(select(Bed).where(Bed.id.in_(sorted({row.bed_id, target_id}))).order_by(Bed.id).with_for_update())
    room_ids = select(Bed.room_id).where(Bed.id.in_({row.bed_id, target_id}))
    await session.exec(select(Room).where(Room.id.in_(room_ids)).order_by(Room.id).with_for_update())
    oldbed, oldroom = await bed_room(session, row.bed_id, user, permission)
    target, room = await bed_room(session, target_id, user, permission)
    if transfer:
        if target.id == oldbed.id:
            raise AppException('目标床位与当前床位相同', status_code=409)
        family = await school_family_ids(session, student.org_id)
        if (
            not room.is_active
            or not target.is_active
            or student.org_id not in family
            or room.org_id not in family
            or info['gender'] != room.gender
        ):
            raise AppException('目标宿舍学校、性别或启用状态不符合入住条件', status_code=409)
        if (await session.exec(select(Assignment).where(Assignment.bed_id == target.id, Assignment.checkout_at.is_(None)))).first():
            raise AppException('目标床位已被占用', status_code=409)
    return await _finish_assignment(
        session, row, body.reason, user, bed_text(oldroom, oldbed),
        target=target if transfer else None, target_room=room if transfer else None,
    )


async def checkout_on_exit(session, student_id, org_id, user, reason: str = "离校"):
    """结束在住床位；无在住则跳过。调用方已锁定学生行。"""
    # 与入住、调宿及退宿保持相同加锁顺序。
    row = (await session.exec(select(Assignment).where(
        Assignment.student_id == student_id, Assignment.org_id == org_id,
        Assignment.checkout_at.is_(None),
    ).with_for_update())).one_or_none()
    if row is None:
        return
    bed = await session.get(Bed, row.bed_id, with_for_update=True)
    room = await session.get(Room, bed.room_id, with_for_update=True)
    await _finish_assignment(session, row, reason, user, bed_text(room, bed))


async def _finish_assignment(session, row, reason, user, before_bed, *, target=None, target_room=None):
    now = utc_now()
    row.checkout_at, row.checkout_reason, row.updated_at, row.updated_by = now, reason, now, user.user_id
    session.add(row)
    await session.flush()  # 先释放原唯一索引。
    next_row = None
    if target is not None:
        next_row = Assignment(org_id=row.org_id, student_id=row.student_id, bed_id=target.id, check_in_at=now, created_by=user.user_id, updated_by=user.user_id)
        session.add(next_row)
        await session.flush()
    session.add(Adjustment(org_id=row.org_id, assignment_id=row.id, student_id=row.student_id,
        next_assignment_id=next_row.id if next_row else None, type='调宿' if next_row else '退宿',
        before_bed=before_bed, after_bed=bed_text(target_room, target) if next_row else '-',
        reason=reason, created_by=user.user_id, updated_by=user.user_id))
    return {'id':str(next_row.id if next_row else row.id)}


async def roster(session, room_id, day, user, permission='dormitory:list'):
    room = await require(session, Room, room_id, user, permission)
    if day > local_now().date():
        raise AppException('不能登记未来日期的查寝', status_code=400)
    end = datetime.combine(day+timedelta(days=1), time.min, tzinfo=local_now().tzinfo)
    conditions = [Bed.room_id == room.id, Assignment.check_in_at < end,
                  or_(Assignment.checkout_at.is_(None), Assignment.checkout_at >= end),
                  # 周末只查已留宿学生；房间无人留宿时返回空名单。
                  *stay_student_filters(Assignment.student_id, day)]
    rows = (await session.exec(select(Assignment, Bed).join(Bed, Bed.id == Assignment.bed_id).where(*conditions).order_by(Bed.bed_no))).all()
    result = []
    for row, bed in rows:
        _, info = await student_info(session, row.student_id, user, permission, day)
        result.append(dict(info, assignment_id=str(row.id), bed_no=bed.bed_no, status='在寝'))
    return result


async def check_item(session, row, user):
    room = await require(session, Room, row.room_id, user)
    lines = (await session.exec(select(Line).where(Line.check_id == row.id).order_by(Line.bed_no))).all()
    items = []
    for line in lines:
        # 混住宿舍按学生范围拆开展示：每位班主任看到自己班的学生，不因同室其他班而整条不可见。
        if not await student_in_scope(session, line.student_id, user):
            continue
        items.append(dict(student=str(line.student_id), student_id=str(line.student_id), student_name=line.student_name, student_no=line.student_no, class_name=line.class_name, bed_no=line.bed_no, status=line.status, can_use_in_portrait=line.can_use_in_portrait))
    if not items:
        raise AppException('记录不存在或无权访问', status_code=404)
    issues = [i for i in items if i['status'] != '在寝']
    return dict(id=str(row.id), room_id=str(row.room_id), version=row.version, date=row.check_date, building=room.building, room=room.room_no, occupant_count=len(items), present_count=len(items)-len(issues), absent_count=len(issues), result=' '.join(f"{i['student_name']}·{i['status']}" for i in issues) or '全部在寝', remark=row.remark, photo=next(iter((await file_service.items_for_business(session, DORM_CHECK_BUSINESS, [row.id], scene_code=SCENE_CHECK_PHOTO))[row.id]), None), inspector=await operator(session, row.updated_by or row.created_by), source=row.source, checked_at=format_display_datetime(row.updated_at), occupants=items)


async def save_check(session, body, user):
    await require(session, Room, body.room_id, user, 'dormitory:check:manage', True)
    row = await require(session, Check, body.id, user, 'dormitory:check:manage', True) if body.id else None
    if row:
        if row.room_id != body.room_id or row.check_date != body.date:
            raise AppException('已登记的查寝不能修改房间和日期', status_code=409)
        if body.version != row.version:
            raise AppException('查寝已被其他人修改，请刷新后重试', status_code=409)
        lines = [line for line in (await session.exec(select(Line).where(Line.check_id == row.id))).all() if await student_in_scope(session, line.student_id, user)]
        if not lines:
            raise AppException('记录不存在或无权访问', status_code=404)
        expected = {l.student_id for l in lines}
    else:
        people = await roster(session, body.room_id, body.date, user, 'dormitory:check:manage')
        expected = {UUID(p['student_id']) for p in people}
        lines = []
    actual = [m.student_id for m in body.occupants]
    if len(actual) != len(set(actual)) or set(actual) != expected:
        raise AppException('入住名单已变化或提交名单不完整，请重新加载查寝名单', status_code=409)
    if not row:
        room = await require(session, Room, body.room_id, user, 'dormitory:check:manage')
        row = Check(org_id=room.org_id, room_id=room.id, check_date=body.date, remark=body.remark, created_by=user.user_id, updated_by=user.user_id)
        session.add(row)
        await session.flush()
        for p in people:
            line = Line(org_id=room.org_id, check_id=row.id, assignment_id=UUID(p['assignment_id']), student_id=UUID(p['student_id']), student_name=p['student_name'], student_no=p['student_no'], class_name=p['class_name'], bed_no=p['bed_no'], status='在寝', created_by=user.user_id)
            lines.append(line)
    else:
        row.version += 1
    marks = {m.student_id:m.status for m in body.occupants}
    for line in lines:
        inclusion = next(m.can_use_in_portrait for m in body.occupants if m.student_id == line.student_id)
        if inclusion is not None and line.can_use_in_portrait != inclusion:
            line.can_use_in_portrait = inclusion
            from .student_portrait_scope_service import invalidate_sources
            await invalidate_sources(session, [line.student_id], line.org_id, user.user_id)
        line.status = marks[line.student_id]
        line.updated_at, line.updated_by = utc_now(), user.user_id
        session.add(line)
    row.remark, row.updated_at, row.updated_by = body.remark, utc_now(), user.user_id
    await file_service.replace(session, [body.photo_id] if body.photo_id else [], user=user, org_id=row.org_id,
        scene_code=SCENE_CHECK_PHOTO, business_type_code=DORM_CHECK_BUSINESS, business_id=row.id)
    session.add(row)
    await session.flush()
    return await check_item(session, row, user)


async def save_stay(session, body, user):
    if body.weekend_friday.weekday() != 4:
        raise AppException('周末日期请选择周五', status_code=400)
    if len(set(body.student_ids)) != len(body.student_ids) or (body.id and len(body.student_ids) != 1):
        raise AppException('学生名单重复或编辑时选择了多个学生', status_code=400)
    result = []
    for student_id in sorted(body.student_ids):
        await require_stay_student(session, student_id, user)
        student, _ = await student_info(session, student_id, user, 'dormitory:stay:manage', lock=True)
        assignment = (await session.exec(select(Assignment).where(Assignment.student_id == student_id, Assignment.checkout_at.is_(None)))).first()
        if not assignment:
            raise AppException('只有当前在住学生可登记周末留宿', status_code=409)
        if body.weekend_friday+timedelta(days=2) < local_now().date():
            raise AppException('不能修改已经结束的周末留宿', status_code=409)
        row = await require(session, Stay, body.id, user, 'dormitory:stay:manage', True) if body.id else None
        if row and (row.student_id != student_id or row.cancelled_at):
            raise AppException('留宿学生不能修改或登记已取消', status_code=409)
        if row and row.weekend_friday+timedelta(days=2) < local_now().date():
            raise AppException('不能修改已经结束的周末留宿', status_code=409)
        existing = (await session.exec(select(Stay).where(Stay.student_id == student_id, Stay.weekend_friday == body.weekend_friday, Stay.cancelled_at.is_(None)))).first()
        if existing and (not row or existing.id != row.id):
            await require(session, Stay, existing.id, user, 'dormitory:stay:manage')
            result.append(str(existing.id))
            continue
        if row is None:
            row = Stay(org_id=student.org_id, student_id=student.id, assignment_id=assignment.id, weekend_friday=body.weekend_friday, created_by=user.user_id)
        stay_dates = [day.isoformat() for day in body.stay_dates] if body.stay_dates is not None else None
        row.weekend_friday, row.stay_dates, row.reason, row.updated_at, row.updated_by = (
            body.weekend_friday, stay_dates, body.reason, utc_now(), user.user_id,
        )
        session.add(row)
        await session.flush()
        result.append(str(row.id))
    return {'ids':result}


async def cancel_stay(session, id, user):
    row = await require(session, Stay, id, user, 'dormitory:stay:manage', True)
    await require_stay_student(session, row.student_id, user)
    await require(session, EduStudent, row.student_id, user, 'dormitory:stay:manage')
    if row.weekend_friday+timedelta(days=2) < local_now().date():
        raise AppException('已经结束的留宿记录不能删除', status_code=409)
    row.cancelled_at, row.updated_at, row.updated_by = utc_now(), utc_now(), user.user_id
    session.add(row)
    return {'id':str(row.id)}


async def students(session, keyword, for_checkin, user, *, for_stay=False):
    conditions = [*(stay_scope_conditions(EduStudent, user) if for_stay else scoped_conditions(EduStudent, user, 'dormitory:list')), MdPerson.deleted_at.is_(None)]
    if for_stay:
        if 'dormitory:stay:manage' in user.permissions:
            conditions += stay_scope_conditions(EduStudent, user, 'dormitory:stay:manage')
    if for_checkin:
        occupied = select(Assignment.student_id).where(Assignment.checkout_at.is_(None))
        conditions.extend([EduStudent.is_active.is_(True), EduStudent.status_code == 'enrolled', EduStudent.id.notin_(occupied)])
    stmt = select(EduStudent).join(MdPerson, MdPerson.party_id == EduStudent.party_id).where(*conditions)
    if keyword:
        stmt = stmt.where(or_(EduStudent.student_no.ilike('%'+keyword+'%'), MdPerson.full_name.ilike('%'+keyword+'%')))
    rows = (await session.exec(stmt.order_by(EduStudent.student_no).limit(200))).all()
    result = []
    for student in rows:
        _, info = await student_info(session, student.id, user)
        assignment = (await session.exec(select(Assignment).where(Assignment.student_id == student.id, Assignment.checkout_at.is_(None)))).first()
        result.append(dict(info, lodging='boarding' if assignment else 'day', **({k:v for k,v in (await assignment_item(session, assignment, user)).items() if k in ('building','room_no','bed_no')} if assignment else {})))
    return result


async def list_data(session, kind, q, user):
    if kind == 'rooms':
        items = await rooms(session, user)
        if q.status and q.status not in ('启用', '停用'):
            raise AppException('无效宿舍状态', status_code=400)
        items = [r for r in items if (not q.building or r['room']['building'] == q.building) and (not q.gender or r['room']['gender'] == q.gender) and (not q.full or r['full'] == (q.full == 'yes')) and (not q.status or r['room']['status'] == q.status)]
        start = (q.page-1)*q.page_size
        items = sort_list_records(
            items,
            getters={
                name: (lambda row, key=name: row['room'].get(key))
                for name in ('building', 'room_no', 'floor_no', 'capacity', 'status')
            },
        )
        return {'items':items[start:start+q.page_size], 'total':len(items), 'page':q.page, 'page_size':q.page_size}
    else:
        model = {'assignments':Assignment,'adjustments':Adjustment,'stays':Stay,'checks':Check,'absences':Line}[kind]
        conditions = stay_scope_conditions(model, user) if kind == 'stays' else scoped_conditions(model, user, 'dormitory:list')
        stmt = select(model).where(*conditions)
        # 避免因某个学生无权查看导致整个列表失败，也不返回其身份。
        if hasattr(model, 'student_id'):
            student_conditions = stay_scope_conditions(EduStudent, user) if kind == 'stays' else scoped_conditions(EduStudent, user, 'dormitory:list')
            stmt = stmt.where(model.student_id.in_(select(EduStudent.id).where(*student_conditions)))
        if kind == 'stays':
            stmt = stmt.where(Stay.cancelled_at.is_(None))
        if kind == 'checks':
            visible_students = select(EduStudent.id).where(*scoped_conditions(EduStudent, user, 'dormitory:list'))
            stmt = stmt.where(Check.id.in_(select(Line.check_id).where(Line.student_id.in_(visible_students))), Check.room_id.in_(select(Room.id).where(*scoped_conditions(Room, user, 'dormitory:list'))))
        if kind == 'absences':
            stmt = stmt.where(Line.status != '在寝')
            stmt = stmt.where(Line.check_id.in_(select(Check.id).where(Check.room_id.in_(select(Room.id).where(*scoped_conditions(Room, user, 'dormitory:list'))))))
            if q.check_id:
                stmt = stmt.where(Line.check_id == q.check_id)
        # 条件和分页在数据库执行，仅丰富当前页；不加载所有历史记录再切片。
        if q.building:
            target_rooms = select(Room.id).where(Room.building == q.building)
            target_beds = select(Bed.id).where(Bed.room_id.in_(target_rooms))
            if kind == 'assignments':
                stmt = stmt.where(Assignment.bed_id.in_(target_beds))
            elif kind == 'stays':
                stmt = stmt.where(Stay.assignment_id.in_(select(Assignment.id).where(Assignment.bed_id.in_(target_beds))))
            elif kind == 'checks':
                stmt = stmt.where(Check.room_id.in_(target_rooms))
            elif kind == 'absences':
                stmt = stmt.where(Line.check_id.in_(select(Check.id).where(Check.room_id.in_(target_rooms))))
        if q.date:
            if kind == 'checks':
                stmt = stmt.where(Check.check_date == q.date)
            elif kind == 'absences':
                stmt = stmt.where(Line.check_id.in_(select(Check.id).where(Check.check_date == q.date)))
        if q.weekend_friday and kind == 'stays':
            stmt = stmt.where(Stay.weekend_friday == q.weekend_friday)
        if q.status:
            if kind == 'assignments':
                if q.status not in ('在住', '已退宿'):
                    raise AppException('无效入住状态', status_code=400)
                stmt = stmt.where(Assignment.checkout_at.is_(None) if q.status == '在住' else Assignment.checkout_at.is_not(None))
            elif kind == 'absences':
                stmt = stmt.where(Line.status == q.status)
        current_classes = select(EduClassMember.student_id).join(EduClass, EduClass.id == EduClassMember.class_id).where(EduClassMember.valid_from <= local_now().date(), or_(EduClassMember.valid_to.is_(None), EduClassMember.valid_to > local_now().date()), EduClass.deleted_at.is_(None))
        if q.class_name:
            if kind in ('assignments', 'adjustments', 'stays'):
                stmt = stmt.where(model.student_id.in_(current_classes.where(EduClass.class_name == q.class_name)))
            elif kind == 'absences':
                stmt = stmt.where(Line.class_name == q.class_name)
            elif kind == 'checks':
                # 履职待办带入班级时，只列出含该班学生查寝明细的记录。
                stmt = stmt.where(Check.id.in_(select(Line.check_id).where(
                    Line.class_name == q.class_name, Line.org_id == Check.org_id)))
        if q.keyword:
            term = '%'+q.keyword+'%'
            if kind in ('assignments', 'adjustments', 'stays'):
                matched = select(EduStudent.id).join(MdPerson, MdPerson.party_id == EduStudent.party_id).where(or_(MdPerson.full_name.ilike(term), EduStudent.student_no.ilike(term), EduStudent.id.in_(current_classes.where(EduClass.class_name.ilike(term)))))
                conditions = [model.student_id.in_(matched)]
                if kind == 'assignments':
                    matched_beds = select(Bed.id).join(Room, Room.id == Bed.room_id).where(or_(Room.building.ilike(term), Room.room_no.ilike(term), Bed.bed_no.ilike(term)))
                    conditions.append(Assignment.bed_id.in_(matched_beds))
                else:
                    conditions.append(model.reason.ilike(term))
                if kind == 'adjustments':
                    conditions.extend([Adjustment.before_bed.ilike(term),Adjustment.after_bed.ilike(term),Adjustment.type.ilike(term)])
                stmt = stmt.where(or_(*conditions))
            elif kind == 'checks':
                matched_checks = select(Line.check_id).where(or_(Line.student_name.ilike(term),Line.student_no.ilike(term),Line.class_name.ilike(term)))
                stmt = stmt.where(or_(Check.id.in_(matched_checks),Check.remark.ilike(term)))
            else:
                stmt = stmt.where(or_(Line.student_name.ilike(term),Line.student_no.ilike(term),Line.class_name.ilike(term)))
        total = (await session.exec(select(func.count()).select_from(stmt.subquery()))).one()
        rows = (await session.exec(stmt.order_by(model.created_at.desc(), model.id).offset((q.page-1)*q.page_size).limit(q.page_size))).all()
        items = []
        for row in rows:
            if kind == 'assignments':
                item = await assignment_item(session, row, user)
            elif kind == 'adjustments':
                _, info = await student_info(session, row.student_id, user)
                item = dict(info, id=str(row.id), type=row.type, before_bed=row.before_bed, after_bed=row.after_bed, reason=row.reason, operated_at=format_display_datetime(row.created_at), operator=await operator(session, row.created_by))
            elif kind == 'stays':
                assignment = await session.get(Assignment, row.assignment_id)
                item = dict(await assignment_item(session, assignment, user), id=str(row.id), weekend_friday=row.weekend_friday, stay_dates=row.stay_dates, reason=row.reason, operator=await operator(session, row.updated_by or row.created_by), created_at=format_display_datetime(row.created_at))
            elif kind == 'checks':
                item = await check_item(session, row, user)
            else:
                check = await session.get(Check, row.check_id)
                room = await require(session, Room, check.room_id, user)
                item = dict(id=str(row.id), check_id=str(check.id), student=str(row.student_id), student_name=row.student_name, student_no=row.student_no, class_name=row.class_name, bed_no=row.bed_no, building=room.building, room=room.room_no, date=check.check_date, status=row.status, remark=check.remark, inspector=await operator(session, check.updated_by or check.created_by), checked_at=format_display_datetime(check.updated_at))
            items.append(item)
    return {'items':items, 'total':total, 'page':q.page, 'page_size':q.page_size}


async def current_head_teacher(session, class_id):
    day = local_now().date()
    row = (await session.exec(select(EduTeacher.id, MdPerson.full_name).join(MdPerson, MdPerson.party_id == EduTeacher.party_id).join(EduClassHeadTeacher, EduClassHeadTeacher.teacher_id == EduTeacher.id).where(EduClassHeadTeacher.class_id == class_id, EduClassHeadTeacher.valid_from <= day, or_(EduClassHeadTeacher.valid_to.is_(None), EduClassHeadTeacher.valid_to > day), EduTeacher.deleted_at.is_(None), EduTeacher.is_active.is_(True), MdPerson.deleted_at.is_(None)).order_by(MdPerson.full_name, EduTeacher.id))).first()
    if row is None:
        return '', ''
    teacher_id, name = row
    return str(teacher_id), name


async def class_options(session, user, *, for_stay=False):
    conditions = stay_scope_conditions(EduClass, user) if for_stay else scoped_conditions(EduClass, user, 'dormitory:list')
    if for_stay and 'dormitory:stay:manage' in user.permissions:
        conditions += stay_scope_conditions(EduClass, user, 'dormitory:stay:manage')
    rows = (await session.exec(select(EduClass).where(*conditions, EduClass.deleted_at.is_(None), EduClass.is_active.is_(True)).order_by(EduClass.class_name, EduClass.id))).all()
    options = []
    for row in rows:
        teacher_id, name = await current_head_teacher(session, row.id)
        options.append({'value': str(row.id), 'label': row.class_name, 'teacher': name or '未设置班主任', 'teacher_id': teacher_id})
    return options


async def teacher_options(session, user):
    rows = (await session.exec(select(EduTeacher, MdPerson.full_name).join(MdPerson, MdPerson.party_id == EduTeacher.party_id).where(*scoped_conditions(EduTeacher, user, 'dormitory:list'), EduTeacher.deleted_at.is_(None), EduTeacher.is_active.is_(True), MdPerson.deleted_at.is_(None)).order_by(MdPerson.full_name, EduTeacher.id))).all()
    return [{'value': str(teacher.id), 'label': name} for teacher, name in rows]


async def _can_read_dorm_check_files(session, user, check_id) -> bool:
    """查寝照片：有住宿查看权限且在数据范围内的人，或在移动端提交过该查寝的人。"""
    if VIEW_PERMISSION in user.permissions:
        try:
            await require(session, Check, check_id, user, VIEW_PERMISSION)
            return True
        except AppException:
            pass
    check = await session.get(Check, check_id)
    if check is not None and check.check_date == local_now().date():
        from .dormitory_duty_repository import active_rows, DutyAccess
        from .dormitory_mobile_repository import roster_rows
        for duty in await active_rows(session, user, local_now()):
            if check.org_id == duty.org_id and await roster_rows(session, user, check.check_date,
                    DutyAccess(duty.id, duty.org_id, duty.weekend_friday), room_id=check.room_id):
                return True
    return check is not None and str(user.user_id) in (check.flex_form or {}).get("mobile_submissions", {})


VIEW_PERMISSION = "dormitory:list"
register_file_access(DORM_CHECK_BUSINESS, _can_read_dorm_check_files)
