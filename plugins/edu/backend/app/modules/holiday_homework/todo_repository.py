"""假期作业学生待办的来源、日期和账号范围；仅只读跨模块身份与待办投影。"""
from sqlalchemy import and_, or_
from sqlalchemy.dialects.postgresql import insert
from sqlmodel import select
from app.modules.education.models import EduClass, EduClassMember, EduStudent
from app.modules.masterdata.models import MdPerson
from app.modules.todo.models import SysTodo, SysTodoAssignee
from .models import HolidayBatch as Batch, HolidayBatchClass as Assignment, HolidaySubmission as Submission
from .todo_models import HolidayHomeworkTask as Task

TYPE = 'holiday_homework.student_daily'


def membership(student_id, org_id, batch_id, day, class_id=None):
    query = select(EduClassMember.id).join(EduClass, EduClass.id == EduClassMember.class_id).join(
        Assignment, Assignment.class_id == EduClass.id).where(
            Assignment.batch_id == batch_id, Assignment.org_id == org_id,
            EduClassMember.student_id == student_id, EduClassMember.org_id == org_id,
            EduClass.org_id == org_id, EduClass.is_active.is_(True), EduClass.deleted_at.is_(None),
            EduClassMember.valid_from <= day, or_(EduClassMember.valid_to.is_(None), EduClassMember.valid_to > day))
    if class_id is not None:
        query = query.where(EduClass.id == class_id)
    return query.correlate(EduStudent, Task, Batch, Submission).exists()


def submitted(student_id, org_id, batch_id, day, now):
    return select(Submission.id).where(Submission.student_id == student_id, Submission.org_id == org_id,
        Submission.batch_id == batch_id, Submission.date == day, Submission.submitted_at <= now,
        membership(student_id, org_id, batch_id, day, Submission.class_id)).correlate(Task, EduStudent, Batch).exists()


def pending(*, expected_user=False):
    query = select(SysTodo.id).where(SysTodo.todo_type_key == TYPE, SysTodo.source_id == Task.id,
        SysTodo.org_id == Task.org_id, SysTodo.status_code == 'pending')
    if expected_user:
        query = query.join(SysTodoAssignee, SysTodoAssignee.todo_id == SysTodo.id).where(
            SysTodoAssignee.user_id == MdPerson.user_id, SysTodoAssignee.org_id == Task.org_id,
            SysTodoAssignee.status_code == 'pending')
    return query.correlate(Task, MdPerson).exists()


def state_query(now):
    eligible = and_(EduStudent.is_active.is_(True), EduStudent.deleted_at.is_(None),
        MdPerson.party_id.is_not(None), MdPerson.deleted_at.is_(None),
        Task.homework_date >= Batch.start_date, Task.homework_date <= Batch.end_date,
        Task.homework_date <= now.date(), membership(Task.student_id, Task.org_id, Task.batch_id, Task.homework_date))
    complete = submitted(Task.student_id, Task.org_id, Task.batch_id, Task.homework_date, now)
    return select(Task, Batch, MdPerson.user_id, eligible.label('eligible'), complete.label('submitted')).join(
        Batch, (Batch.id == Task.batch_id) & (Batch.org_id == Task.org_id)).join(
        EduStudent, (EduStudent.id == Task.student_id) & (EduStudent.org_id == Task.org_id)).outerjoin(
        MdPerson, MdPerson.party_id == EduStudent.party_id), eligible, complete


async def lock_batch(session, batch_id):
    return (await session.exec(select(Batch).where(Batch.id == batch_id).with_for_update())).first()


async def ensure_today(session, batch, now, actor_id=None, user=None):
    day = now.date()
    if not batch.start_date <= day <= batch.end_date:
        return
    exists = select(Task.id).where(Task.batch_id == batch.id, Task.student_id == EduStudent.id,
        Task.homework_date == day).exists()
    query = select(EduStudent.id, MdPerson.user_id).join(MdPerson, MdPerson.party_id == EduStudent.party_id).where(
        EduStudent.org_id == batch.org_id, EduStudent.is_active.is_(True), EduStudent.deleted_at.is_(None),
        MdPerson.deleted_at.is_(None), MdPerson.user_id.is_not(None), ~exists,
        membership(EduStudent.id, batch.org_id, batch.id, day),
        ~submitted(EduStudent.id, batch.org_id, batch.id, day, now))
    if user is not None:
        query = query.where(MdPerson.user_id == user.user_id)
    rows = (await session.exec(query)).all()
    from app.modules.notification_center.repository import repository as accounts
    active = await accounts.active_user_ids(session, [row[1] for row in rows])
    values = [dict(org_id=batch.org_id, batch_id=batch.id, student_id=student_id,
        homework_date=day, created_by=actor_id, updated_by=actor_id) for student_id, user_id in rows if user_id in active]
    for start in range(0, len(values), 500):
        await session.exec(insert(Task).values(values[start:start+500]).on_conflict_do_nothing(
            index_elements=['batch_id', 'student_id', 'homework_date']))


async def for_sync(session, batch, now, *, force=False, user=None):
    query, eligible, complete = state_query(now)
    query = query.where(Task.batch_id == batch.id,
        or_(Task.homework_date == now.date(), pending()) if force else Task.homework_date == now.date())
    if not force:
        query = query.where(or_(and_(eligible, ~complete, ~pending(expected_user=True)),
            and_(pending(), or_(~eligible, complete))))
    if user is not None:
        query = query.where(MdPerson.user_id == user.user_id)
    return (await session.exec(query.order_by(Task.id).with_for_update(of=Task))).all()


def sources(user, now):
    query, eligible, complete = state_query(now)
    return query.with_only_columns(Task.id).where(MdPerson.user_id == user.user_id, eligible, ~complete)


async def read(session, task_id, user, now):
    query, eligible, complete = state_query(now)
    return (await session.exec(query.where(Task.id == task_id, MdPerson.user_id == user.user_id,
        eligible, ~complete))).first()


async def for_submission(session, batch_id, student_id, day):
    return (await session.exec(select(Task).where(Task.batch_id == batch_id,
        Task.student_id == student_id, Task.homework_date == day).with_for_update())).first()


async def batch_ids(session, now, user=None):
    if user is None:
        return (await session.exec(select(Batch.id).where(Batch.start_date <= now.date(), Batch.end_date >= now.date())
            .order_by(Batch.id))).all()
    own = select(EduStudent.id).join(MdPerson, MdPerson.party_id == EduStudent.party_id).where(
        MdPerson.user_id == user.user_id, MdPerson.deleted_at.is_(None), EduStudent.deleted_at.is_(None),
        EduStudent.is_active.is_(True), EduStudent.org_id == Batch.org_id,
        membership(EduStudent.id, Batch.org_id, Batch.id, now.date())).exists()
    return (await session.exec(select(Batch.id).where(Batch.start_date <= now.date(),
        Batch.end_date >= now.date(), own).order_by(Batch.id))).all()
