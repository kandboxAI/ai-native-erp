"""资源保障查询。入口先校验父课次或组织管理权限；占用查询只向 Service 提供组织内标量。

跨课次读取用于计算冲突和容量，不向教师返回其他班级、教师或预约明细。
"""
from uuid import UUID
from sqlalchemy import func, inspect
from sqlmodel import select

from app.auth.scope_filters import scoped_conditions
from .models import (EduScheduleEntry, EduSchedulePlan, EduCourseOffering, EduTerm, EduTimeSlot,
                     EduRoom, EduResLab, EduResLabDevice, EduResLabUsage, EduResLabFault, EduTeacher)
from .lesson_resource_models import (EduResLessonBooking as Booking, EduResLessonRequirement as Requirement,
    EduResLessonCheck as Check, EduResLessonCheckItem as CheckItem, EduResLessonFault as FaultLink)

MODELS = (Booking, Requirement, Check, CheckItem, FaultLink)


async def ready(session):
    from app.framework.db.tenant import get_tenant_schema
    connection = await session.connection()
    def check(conn):
        inspector = inspect(conn)
        schema = get_tenant_schema() if conn.dialect.name == 'postgresql' else None
        return all(inspector.has_table(model.__tablename__, schema=schema) and
                   set(model.__table__.columns.keys()) <= {c['name'] for c in inspector.get_columns(model.__tablename__, schema=schema)}
                   for model in MODELS)
    return await connection.run_sync(check)


async def lock(session, org_id):
    await session.exec(select(func.pg_advisory_xact_lock(func.hashtext(
        func.concat(func.current_schema(), ':edu_lesson_resource:', str(org_id))))))


async def entry(session, entry_id, user, permission):
    # 开课计划不含软删除字段，沿用课表上下文的“未停用”生命周期契约。
    statement = select(EduScheduleEntry, EduSchedulePlan, EduCourseOffering, EduTerm).join(
        EduSchedulePlan, EduSchedulePlan.id == EduScheduleEntry.plan_id).join(
        EduCourseOffering, EduCourseOffering.id == EduScheduleEntry.offering_id).join(
        EduTerm, EduTerm.id == EduSchedulePlan.term_id).where(
        EduScheduleEntry.id == entry_id, EduScheduleEntry.org_id == EduSchedulePlan.org_id,
        EduCourseOffering.org_id == EduScheduleEntry.org_id, EduTerm.org_id == EduScheduleEntry.org_id,
        EduSchedulePlan.deleted_at.is_(None), EduCourseOffering.status_code != 'disabled', EduTerm.deleted_at.is_(None),
        *scoped_conditions(EduScheduleEntry, user, permission))
    return (await session.exec(statement)).first()


async def inventory(session, org_id):
    rooms = (await session.exec(select(EduRoom).where(EduRoom.org_id == org_id, EduRoom.deleted_at.is_(None)))).all()
    labs = (await session.exec(select(EduResLab).where(EduResLab.org_id == org_id, EduResLab.deleted_at.is_(None)))).all()
    devices = (await session.exec(select(EduResLabDevice).where(
        EduResLabDevice.org_id == org_id, EduResLabDevice.deleted_at.is_(None)))).all()
    return rooms, labs, devices


async def bookings(session, org_id):
    rows = list((await session.exec(select(Booking).where(Booking.org_id == org_id))).all())
    ids = [r.id for r in rows]
    items = list((await session.exec(select(Requirement).where(
        Requirement.org_id == org_id, Requirement.booking_id.in_(ids)))).all()) if ids else []
    return rows, items


async def get_booking(session, org_id, entry_id, key='weekly', *, for_update=False):
    statement = select(Booking).where(Booking.org_id == org_id, Booking.entry_id == entry_id, Booking.occurrence_key == key)
    if for_update:
        statement = statement.with_for_update()
    return (await session.exec(statement)).first()


async def replace_requirements(session, booking, values, user_id):
    from sqlalchemy import delete
    # 确认明细外键 SET NULL，原数量与设备快照保留，不覆盖确认历史。
    await session.exec(delete(Requirement).where(Requirement.booking_id == booking.id, Requirement.org_id == booking.org_id))
    rows = [Requirement(booking_id=booking.id, org_id=booking.org_id, **value,
                        created_by=user_id, updated_by=user_id) for value in values]
    session.add_all(rows)
    await session.flush()
    return rows


async def draft_rows(session, org_id):
    return (await session.exec(select(EduScheduleEntry, EduSchedulePlan, EduCourseOffering, EduTerm).join(
        EduSchedulePlan, EduSchedulePlan.id == EduScheduleEntry.plan_id).join(
        EduCourseOffering, EduCourseOffering.id == EduScheduleEntry.offering_id).join(
        EduTerm, EduTerm.id == EduSchedulePlan.term_id).where(
        EduScheduleEntry.org_id == org_id, EduSchedulePlan.org_id == org_id, EduCourseOffering.org_id == org_id,
        EduTerm.org_id == org_id, EduSchedulePlan.status_code.in_(['draft', 'validated']),
        EduSchedulePlan.deleted_at.is_(None), EduCourseOffering.status_code != 'disabled', EduTerm.deleted_at.is_(None)))).all()


async def plan_terms(session, org_id, plan_ids):
    """仅为已授权课次涉及的方案补齐学期元数据，不读取额外业务明细。"""
    if not plan_ids:return {}
    return dict((await session.exec(select(EduSchedulePlan.id,EduSchedulePlan.term_id).where(
        EduSchedulePlan.org_id==org_id,EduSchedulePlan.id.in_(plan_ids),EduSchedulePlan.deleted_at.is_(None)))).all())


async def usages(session, org_id):
    return (await session.exec(select(EduResLabUsage).where(EduResLabUsage.org_id == org_id,
        EduResLabUsage.deleted_at.is_(None), EduResLabUsage.status_code.in_(['planned', 'active'])))).all()


async def slots(session, org_id):
    return (await session.exec(select(EduTimeSlot).where(EduTimeSlot.org_id == org_id,
        EduTimeSlot.deleted_at.is_(None), EduTimeSlot.is_active.is_(True)))).all()


async def checks(session, org_id, occurrence_keys):
    if not occurrence_keys:
        return []
    return (await session.exec(select(Check).where(Check.org_id == org_id,
        Check.occurrence_key.in_(occurrence_keys)).order_by(Check.created_at.desc()))).all()


async def fault_links(session, org_id, keys):
    if not keys:
        return []
    return (await session.exec(select(FaultLink, EduResLabFault).join(EduResLabFault,
        EduResLabFault.id == FaultLink.fault_id).where(FaultLink.org_id == org_id,
        FaultLink.occurrence_key.in_(keys), EduResLabFault.org_id == org_id,
        EduResLabFault.deleted_at.is_(None)))).all()


async def active_faults(session, org_id, room_ids):
    """已授权课程场地内的影响摘要；不返回上报人、描述、电话、文件或其他工单字段。"""
    from .lab_repository import OPEN_FAULT_STATUS
    if not room_ids:
        return []
    return (await session.exec(select(EduResLabFault.id, EduResLabFault.fault_no, EduResLabFault.status_code,
        EduResLabFault.room_id, EduResLabFault.device_id, EduResLabDevice.device_type_code).outerjoin(
        EduResLabDevice, EduResLabDevice.id == EduResLabFault.device_id).where(EduResLabFault.org_id == org_id,
        EduResLabFault.room_id.in_(room_ids), EduResLabFault.deleted_at.is_(None),
        EduResLabFault.status_code.in_(OPEN_FAULT_STATUS),
        (EduResLabDevice.org_id == org_id) | EduResLabFault.device_id.is_(None)))).all()


async def pending_changes(session, org_id):
    from .schedule_lifecycle_models import EduScheduleOccurrenceChange as Change, EduScheduleReviewRequest as Request, EduScheduleChangeSlot
    rows = (await session.exec(select(Booking, Change, Request).join(Request, Request.id == Booking.change_request_id).join(
        Change, Change.request_id == Request.id).where(Booking.org_id == org_id, Booking.status_code == 'proposed',
        Request.org_id == org_id, Request.status_code == 'pending', Change.org_id == org_id,
        Change.entry_id == Booking.entry_id))).all()
    ids = [change.id for _, change, _ in rows]
    slots_rows = (await session.exec(select(EduScheduleChangeSlot).where(EduScheduleChangeSlot.change_id.in_(ids),
        EduScheduleChangeSlot.org_id == org_id))).all() if ids else []
    return rows, slots_rows


async def teacher_users(session, org_id, teacher_ids):
    from app.modules.masterdata.models import MdPerson
    from app.modules.user_profile.models import SysUser
    return (await session.exec(select(SysUser.id).join(MdPerson, MdPerson.user_id == SysUser.id).join(
        EduTeacher, EduTeacher.party_id == MdPerson.party_id).where(EduTeacher.id.in_(teacher_ids),
        EduTeacher.org_id == org_id, EduTeacher.deleted_at.is_(None), EduTeacher.is_active.is_(True),
        MdPerson.deleted_at.is_(None), SysUser.deleted_at.is_(None), SysUser.is_active.is_(True)))).all() if teacher_ids else []


async def source_org(session, request_id):
    from .schedule_lifecycle_models import EduScheduleReviewRequest
    return (await session.exec(select(EduScheduleReviewRequest.org_id).where(EduScheduleReviewRequest.id == request_id))).one()


async def lab_for_lesson(session, org_id, room_id):
    return (await session.exec(select(EduResLab).where(EduResLab.org_id == org_id,
        EduResLab.room_id == room_id, EduResLab.deleted_at.is_(None)).with_for_update())).first()


async def names(session, org_id):
    from .models import EduClass, EduCourse
    classes = (await session.exec(select(EduClass.id, EduClass.class_name).where(
        EduClass.org_id == org_id, EduClass.deleted_at.is_(None)))).all()
    courses = (await session.exec(select(EduCourse.id, EduCourse.course_name).where(
        EduCourse.org_id == org_id, EduCourse.deleted_at.is_(None)))).all()
    return dict(classes), dict(courses)


async def frozen_slots(session, org_id, snapshot_id):
    from .schedule_snapshot_models import EduScheduleSlotSnapshot
    return (await session.exec(select(EduScheduleSlotSnapshot).where(EduScheduleSlotSnapshot.org_id == org_id,
        EduScheduleSlotSnapshot.snapshot_id == snapshot_id))).all()


async def source_request(session, org_id, request_id):
    from .schedule_lifecycle_models import EduScheduleReviewRequest
    return (await session.exec(select(EduScheduleReviewRequest).where(EduScheduleReviewRequest.id == request_id,
        EduScheduleReviewRequest.org_id == org_id))).one()


async def proposal_bookings(session, org_id, request_id):
    return (await session.exec(select(Booking).where(Booking.org_id == org_id,
        Booking.change_request_id == request_id, Booking.status_code == 'proposed').with_for_update())).all()


async def changes_for_request(session, org_id, request_id):
    from .schedule_lifecycle_models import EduScheduleOccurrenceChange
    return (await session.exec(select(EduScheduleOccurrenceChange).where(EduScheduleOccurrenceChange.org_id == org_id,
        EduScheduleOccurrenceChange.request_id == request_id))).all()


async def last_term_day(session, org_id, day):
    value = (await session.exec(select(func.max(EduTerm.end_date)).where(EduTerm.org_id == org_id,
        EduTerm.deleted_at.is_(None), EduTerm.start_date <= day, EduTerm.end_date >= day))).one()
    return value or day


async def booking_by_id(session, org_id, booking_id):
    return (await session.exec(select(Booking).where(Booking.id == booking_id, Booking.org_id == org_id))).first()


async def require_unfrozen(session, plan_id):
    from .schedule_write_guard_repository import _protect
    connection = await session.connection()
    await connection.run_sync(lambda c: _protect(c, {plan_id}))


async def fault(session, org_id, fault_id):
    return (await session.exec(select(EduResLabFault).where(EduResLabFault.id == fault_id,
        EduResLabFault.org_id == org_id, EduResLabFault.deleted_at.is_(None)))).first()


async def linked_to_lesson(session, fault_id, ref):
    return (await session.exec(select(FaultLink.id).where(FaultLink.org_id == ref.org_id,
        FaultLink.fault_id == fault_id, FaultLink.occurrence_key == ref.occurrence_key,
        FaultLink.execution_date == ref.day))).first() is not None


async def own_course_fault_ids(session, org_id, user_id):
    return set((await session.exec(select(EduResLabFault.id).join(FaultLink, FaultLink.fault_id == EduResLabFault.id).where(
        EduResLabFault.org_id == org_id, FaultLink.org_id == org_id, EduResLabFault.reporter_user_id == user_id,
        EduResLabFault.deleted_at.is_(None)))).all())


async def fault_for_order(session, org_id, order_id):
    return (await session.exec(select(EduResLabFault).where(EduResLabFault.org_id == org_id,
        EduResLabFault.repair_order_id == order_id, EduResLabFault.deleted_at.is_(None)))).first()


async def own_fault_page(session, org_id, user_id, *, page, page_size, pending_only=False, order_id=None):
    """仅原报障人的课程关联记录；保留历史课次，不依赖当前课表或场地关系。"""
    conditions = [FaultLink.org_id == org_id, EduResLabFault.org_id == org_id,
                  EduResLabFault.reporter_user_id == user_id, EduResLabFault.deleted_at.is_(None),
                  EduResLabFault.repair_order_id.is_not(None)]
    if order_id is not None:
        conditions.append(EduResLabFault.repair_order_id == order_id)
    base = select(FaultLink, EduResLabFault).join(EduResLabFault, EduResLabFault.id == FaultLink.fault_id).where(*conditions)
    pending_count = (await session.exec(select(func.count()).select_from(
        base.where(EduResLabFault.status_code == 'pending_acceptance').subquery()))).one()
    if pending_only:
        base = base.where(EduResLabFault.status_code == 'pending_acceptance')
    total = (await session.exec(select(func.count()).select_from(base.subquery()))).one()
    rows = (await session.exec(base.order_by(EduResLabFault.reported_at.desc(), FaultLink.id.desc())
                               .offset((page - 1) * page_size).limit(page_size))).all()
    return rows, total, pending_count
