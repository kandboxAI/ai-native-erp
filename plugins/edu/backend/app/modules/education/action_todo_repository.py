"""教务待办的业务状态、对象归属和接收人投影。"""

from sqlalchemy import DateTime, Uuid, and_, false, func, inspect, literal, or_
from sqlmodel import select

from app.auth.models import AuthMembership, AuthTenant, AuthUser
from app.auth.scope_filters import org_column_scope_condition, scoped_conditions
from app.core.exceptions import AppException
from app.framework.db.tenant import get_tenant_schema
from app.modules.masterdata.models import MdPerson
from app.modules.notification_center.repository import repository as notifications
from app.modules.organization.models import SysOrg
from app.modules.permission.models import SysPermission
from app.modules.user_profile.models import SysUser

from .grade_models import EduExam, EduScoreSheet
from .exam_register_models import EduExamRegister,EduExamClassSheet
from .models import EduClassHeadTeacher
from .homework_models import EduHomeworkCorrection, EduHomeworkPolicy, EduHomeworkRecipient, EduHomeworkTask
from .lesson_evaluation_models import EduLessonEvaluationAssignment, EduLessonEvaluationTask
from .lesson_plan_models import EduLessonPlanAssignment, EduLessonPlanCheckTask, EduLessonPlanRequirement
from .models import EduClass, EduCourse, EduCourseOffering, EduRoom, EduScheduleEntry, EduStudent, EduTeacher, EduTimeSlot
from .schedule_change_models import EduScheduleChange
from .teacher_leave_models import EduTeacherLeave, EduTeacherLeaveItem
from .teaching_check_models import EduTeachingRectification


def column(value, name, type_=None):
    return (literal(None, type_=type_) if value is None else value).label(name)


def projection(model, *, record=None, assignee=None, title=None, course=None, klass=None, place=None,
               person=None, other_person=None, start=None, end=None, due=None, total=None, left=None,
               returned=None, clock=None, slot=None, submitted=None):
    return select(
        model.id.label("source_id"), model.org_id,
        column(model.id if record is None else record, "record_id"),
        column(assignee, "assignee_id", Uuid),
        column(title, "caption"), column(course, "course"), column(klass, "klass"),
        column(place, "place"), column(person, "person"), column(other_person, "other_person"),
        column(start, "starts"), column(end, "ends"), column(due, "deadline", DateTime(timezone=True)),
        column(total, "total"), column(left, "remaining"), column(returned, "returned"),
        column(clock, "clock"), column(slot, "slot"), column(submitted, "submitted", DateTime(timezone=True)),
    ).select_from(model)


def teacher_account(statement, teacher_id, org_id):
    return statement.join(EduTeacher, and_(
        EduTeacher.id == teacher_id, EduTeacher.org_id == org_id, EduTeacher.deleted_at.is_(None),
    )).join(MdPerson, and_(MdPerson.party_id == EduTeacher.party_id, MdPerson.deleted_at.is_(None)))


def teacher_name(teacher_id, org_id):
    return select(MdPerson.full_name).select_from(EduTeacher).join(
        MdPerson, and_(MdPerson.party_id == EduTeacher.party_id, MdPerson.deleted_at.is_(None)),
    ).where(EduTeacher.id == teacher_id, EduTeacher.org_id == org_id, EduTeacher.deleted_at.is_(None)
    ).correlate_except(EduTeacher, MdPerson).scalar_subquery()


def user_name(user_id):
    return select(SysUser.display_name).where(SysUser.id == user_id, SysUser.deleted_at.is_(None)).scalar_subquery()


def lesson_place(statement, org_id):
    return statement.outerjoin(EduTimeSlot, and_(EduTimeSlot.id == EduScheduleEntry.start_slot_id,
        EduTimeSlot.org_id == org_id, EduTimeSlot.deleted_at.is_(None))).outerjoin(EduRoom, and_(
        EduRoom.id == EduScheduleEntry.room_id, EduRoom.org_id == org_id, EduRoom.deleted_at.is_(None)))


def schedule_query(counterpart):
    row = EduScheduleChange
    statement = projection(
        row, assignee=MdPerson.user_id if counterpart else None,
        title=row.change_type_code, start=row.original_date, end=row.target_date,
        course=EduCourse.course_name, klass=EduClass.class_name, clock=EduTimeSlot.start_time,
        slot=EduTimeSlot.slot_name, place=EduRoom.room_name, person=teacher_name(row.applicant_teacher_id, row.org_id),
        other_person=teacher_name(row.counterpart_teacher_id, row.org_id),
    ).outerjoin(EduScheduleEntry, and_(EduScheduleEntry.id == row.original_entry_id, EduScheduleEntry.org_id == row.org_id))
    statement = lesson_place(statement, row.org_id)
    statement = offering_context(statement, EduScheduleEntry.offering_id, row.org_id)
    if counterpart:
        statement = teacher_account(statement, row.counterpart_teacher_id, row.org_id).where(EduTeacher.is_active.is_(True))
    return statement.where(row.status_code == ("pending_counterpart" if counterpart else "pending_approval"))


def leave_query():
    row, detail = EduTeacherLeave, EduTeacherLeaveItem
    counts = select(func.count(detail.id)).where(detail.leave_id == row.id, detail.org_id == row.org_id)
    return projection(row, person=teacher_name(row.teacher_id, row.org_id), place=SysOrg.org_name,
        start=row.from_at, end=row.to_at,
        due=row.from_at, total=counts.scalar_subquery(),
        left=counts.where(detail.arrange_code == "pending", detail.is_required.is_(True)).scalar_subquery(),
    ).outerjoin(SysOrg, and_(SysOrg.id == row.org_id, SysOrg.deleted_at.is_(None))).where(
        row.status_code == "submitted", row.deleted_at.is_(None))


def plan_query():
    row, task, detail = EduLessonPlanAssignment, EduLessonPlanCheckTask, EduLessonPlanRequirement
    counts = select(func.count(detail.id)).where(detail.assignment_id == row.id, detail.org_id == row.org_id)
    submitted = counts.where(detail.status_code == "submitted").scalar_subquery()
    return teacher_account(projection(row, record=task.id, assignee=MdPerson.user_id, title=task.title,
        due=task.deadline_at, total=row.expected_count, left=row.expected_count - submitted,
        returned=counts.where(detail.status_code == "rejected").scalar_subquery(),
    ).join(task, and_(task.id == row.task_id, task.org_id == row.org_id)), row.teacher_id, row.org_id).where(
        task.deleted_at.is_(None), task.status_code == "published", row.expected_count > submitted,
    )


def rectification_query(review):
    row = EduTeachingRectification
    return projection(row, assignee=row.reviewer_user_id if review else row.owner_user_id,
        title=row.title_snapshot, end=row.due_date, person=user_name(row.owner_user_id),
    ).where(row.status_code.in_(("submitted",) if review else ("open", "returned")))


def offering_context(statement, offering_id, org_id):
    return statement.outerjoin(EduCourseOffering, and_(
        EduCourseOffering.id == offering_id, EduCourseOffering.org_id == org_id,
    )).outerjoin(EduClass, and_(EduClass.id == EduCourseOffering.class_id, EduClass.org_id == org_id,
        EduClass.deleted_at.is_(None),
    )).outerjoin(EduCourse, and_(EduCourse.id == EduCourseOffering.course_id, EduCourse.org_id == org_id,
        EduCourse.deleted_at.is_(None),
    ))


def evaluation_query(review):
    row, task = EduLessonEvaluationAssignment, EduLessonEvaluationTask
    statement = projection(row, record=task.id, assignee=None if review else row.evaluator_user_id,
        start=task.scheduled_date, due=task.deadline_at, title=EduCourse.course_name,
        klass=EduClass.class_name, place=EduRoom.room_name, slot=EduTimeSlot.slot_name,
        person=teacher_name(task.teacher_id, row.org_id), other_person=user_name(row.evaluator_user_id),
    ).join(task, and_(task.id == row.task_id, task.org_id == row.org_id)).outerjoin(
        EduScheduleEntry, and_(EduScheduleEntry.id == task.schedule_entry_id, EduScheduleEntry.org_id == row.org_id),
    )
    return offering_context(lesson_place(statement, row.org_id), EduScheduleEntry.offering_id, row.org_id).where(
        task.published_at.is_not(None), task.status_code.not_in(("draft", "voided")),
        row.status_code.in_(("pending_review",) if review else ("pending_evaluation", "evaluating", "returned")),
    )


def grade_query(review):
    from app.framework.datetime_local import local_now
    head,sheet=EduExamRegister,EduExamClassSheet
    if review:
        pending=select(sheet.id).where(sheet.exam_id==head.id,sheet.org_id==head.org_id,sheet.deleted_at.is_(None))
        unfinished=pending.where(sheet.status_code!='pending_review')
        return projection(head,title=head.exam_name,start=head.start_date,end=head.end_date).where(
            head.is_confirmed.is_(True),head.status_code!='published',head.deleted_at.is_(None),pending.exists(),~unfinished.exists())
    today=local_now().date()
    statement=projection(sheet,record=head.id,assignee=MdPerson.user_id,title=head.exam_name,klass=sheet.class_name_snapshot,
        start=head.start_date,end=head.end_date).join(head,(head.id==sheet.exam_id)&(head.org_id==sheet.org_id)).join(
        EduClassHeadTeacher,(EduClassHeadTeacher.class_id==sheet.class_id)&(EduClassHeadTeacher.org_id==sheet.org_id))
    statement=teacher_account(statement,EduClassHeadTeacher.teacher_id,sheet.org_id)
    return statement.where(sheet.status_code.in_(('draft','returned')),sheet.deleted_at.is_(None),head.deleted_at.is_(None),
        head.is_confirmed.is_(True),head.status_code!='published',EduClassHeadTeacher.valid_from<=today,
        or_(EduClassHeadTeacher.valid_to.is_(None),EduClassHeadTeacher.valid_to>today))


def homework_query(correction):
    row, task, change = EduHomeworkRecipient, EduHomeworkTask, EduHomeworkCorrection
    assignee = MdPerson.user_id
    statement = projection(row, record=task.id, assignee=assignee, title=task.title,
        course=task.course_name_snapshot, klass=task.class_name_snapshot,
        person=teacher_name(task.teacher_id, row.org_id),
        due=change.deadline_at if correction else task.deadline_at,
    ).join(task, and_(task.id == row.task_id, task.org_id == row.org_id)).join(
        EduStudent, and_(EduStudent.id == row.student_id, EduStudent.org_id == row.org_id,
            EduStudent.deleted_at.is_(None), EduStudent.is_active.is_(True)),
    ).outerjoin(MdPerson, and_(MdPerson.party_id == EduStudent.party_id, MdPerson.deleted_at.is_(None)))
    if correction:
        statement = statement.join(change, and_(
            change.recipient_id == row.id, change.org_id == row.org_id, change.resubmission_id.is_(None),
        ))
    else:
        policy = select(EduHomeworkPolicy.id).where(EduHomeworkPolicy.task_id == task.id,
            EduHomeworkPolicy.org_id == task.org_id).exists()
        statement = statement.where(row.status_code == "pending", or_(policy, task.deadline_at > func.now()))
    return statement.where(task.deleted_at.is_(None), task.status_code == "published")


def visible_query(stage, user):
    statement = stage.query()
    if stage.permission not in user.permissions or stage.read_permission not in user.permissions:
        return statement.where(false())
    try:
        if stage.direct:
            for permission in {stage.permission, stage.read_permission}:
                org = org_column_scope_condition(stage.scope_model.org_id, user, permission)
                if org is not None:
                    statement = statement.where(org)
            row = statement.subquery()
            return select(row).where(row.c.assignee_id == user.user_id)
        return statement.where(*scoped_conditions(stage.scope_model, user, stage.permission),
            *scoped_conditions(stage.scope_model, user, stage.read_permission))
    except AppException as error:
        if error.status_code != 403:
            raise
        return statement.where(false())


def empty_sources():
    return select(literal(None, type_=Uuid)).where(false())


async def source_tables_available(session, *required_tables):
    cache_key = ("edu_todo_tables", get_tenant_schema())
    if cache_key not in session.info:
        def names(sync):
            connection = sync.connection()
            schema = get_tenant_schema() if connection.dialect.name == "postgresql" else None
            return set(inspect(connection).get_table_names(schema=schema))
        session.info[cache_key] = await session.run_sync(names)
    return set(required_tables) <= session.info[cache_key]


async def source_ids(session, stage, user):
    if (stage.permission not in user.permissions or stage.read_permission not in user.permissions
            or not await source_tables_available(session, stage.model.__tablename__, *stage.extra_tables)):
        return empty_sources()
    source = visible_query(stage, user).subquery()
    return select(source.c.source_id)


async def detail(session, stage, todo, user):
    if (stage.permission not in user.permissions or stage.read_permission not in user.permissions
            or not await source_tables_available(session, stage.model.__tablename__, *stage.extra_tables)):
        return None
    source = visible_query(stage, user).subquery()
    result = await session.execute(select(source).where(
        source.c.source_id == todo.source_id, source.c.org_id == todo.org_id,
    ))
    return result.mappings().first()


async def pending_page(session, stage, cursor, size):
    source = stage.query().subquery()
    stmt = select(source).order_by(source.c.source_id).limit(size)
    if cursor is not None:
        stmt = stmt.where(source.c.source_id > cursor)
    return (await session.execute(stmt)).mappings().all()


async def cancelled_sources(session, stage, ids):
    model = stage.model
    statement = select(model.id).where(model.id.in_(ids))
    if model in (EduScheduleChange, EduTeacherLeave):
        condition = model.status_code.in_(("withdrawn", "cancelled"))
        if model is EduTeacherLeave:
            condition = or_(condition, model.deleted_at.is_not(None))
    elif model is EduLessonPlanAssignment:
        task = EduLessonPlanCheckTask
        statement = statement.join(task, and_(task.id == model.task_id, task.org_id == model.org_id))
        condition = or_(task.deleted_at.is_not(None), task.status_code != "published")
    elif model is EduLessonEvaluationAssignment:
        task = EduLessonEvaluationTask
        statement = statement.join(task, and_(task.id == model.task_id, task.org_id == model.org_id))
        condition = or_(model.status_code == "voided", task.status_code == "voided")
    elif model is EduHomeworkRecipient:
        task = EduHomeworkTask
        statement = statement.join(task, and_(task.id == model.task_id, task.org_id == model.org_id))
        condition = or_(task.deleted_at.is_not(None), task.status_code != "published")
        if stage.key == "homework_submit":
            policy = select(EduHomeworkPolicy.id).where(EduHomeworkPolicy.task_id == task.id,
                EduHomeworkPolicy.org_id == task.org_id).exists()
            condition = or_(condition, and_(model.status_code == "pending", task.deadline_at <= func.now(), ~policy))
    else:
        return set()
    return set((await session.exec(statement.where(condition))).all())


async def approval_users(session, permission):
    permission_id = (await session.exec(select(SysPermission.id).where(
        SysPermission.permission_key == permission, SysPermission.is_active.is_(True), SysPermission.deleted_at.is_(None),
    ))).first()
    return await notifications.user_ids_by_permission(session, permission_id) if permission_id else set()


async def login_users(session, user_ids):
    if not user_ids:
        return {}
    rows = await session.exec(select(SysUser).join(AuthUser, AuthUser.id == SysUser.auth_user_id).join(
        AuthMembership, AuthMembership.auth_user_id == SysUser.auth_user_id,
    ).join(AuthTenant, AuthTenant.id == AuthMembership.tenant_id).where(
        AuthTenant.schema_name == get_tenant_schema(), AuthMembership.is_active.is_(True),
        AuthUser.is_active.is_(True), SysUser.is_active.is_(True), SysUser.deleted_at.is_(None),
        SysUser.id.in_(user_ids),
    ))
    return {row.id: row for row in rows}


async def ready_and_lock(session, type_key, required_tables, *, wait=False):
    if not await source_tables_available(session, "sys_todo", "sys_todo_assignee", *required_tables):
        return False
    lock = func.pg_advisory_xact_lock if wait else func.pg_try_advisory_xact_lock
    statement = select(lock(
        func.hashtext(get_tenant_schema()), func.hashtext(type_key),
    ))
    result = (await session.exec(statement)).one()
    return True if wait else bool(result)
