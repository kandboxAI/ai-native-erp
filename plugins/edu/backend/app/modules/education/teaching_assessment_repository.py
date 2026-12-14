"""按已授权教师及组织读写教学常规考核。"""

from sqlalchemy import update, func
from sqlalchemy.dialects.postgresql import insert
from sqlmodel import select

from app.framework.db.models import utc_now

from .teaching_assessment_models import EduTeachingAssessment as Assessment


async def list_records(session, user, query, month):
    from .portrait_overview_repository import teacher_statement, EduTeacher, MdPerson
    conditions = [Assessment.evaluation_month == month]
    for permission in ('education:portrait:view', 'education:portrait:summary', 'education:portrait:teaching-assessment'):
        visible = teacher_statement(user, permission=permission).with_only_columns(EduTeacher.id).order_by(None)
        conditions.append(Assessment.teacher_id.in_(visible))
    if query.teacher_id:
        conditions.append(Assessment.teacher_id == query.teacher_id)
    if query.min_score is not None:
        conditions.append(Assessment.total_score >= query.min_score)
    if query.max_score is not None:
        conditions.append(Assessment.total_score <= query.max_score)
    statement = select(Assessment, MdPerson.full_name).join(
        EduTeacher, (EduTeacher.id == Assessment.teacher_id) & (EduTeacher.org_id == Assessment.org_id),
    ).join(MdPerson, MdPerson.party_id == EduTeacher.party_id).where(*conditions)
    total = (await session.exec(select(func.count()).select_from(statement.subquery()))).one()
    rows = (await session.exec(statement.order_by(EduTeacher.teacher_no, Assessment.id).offset(
        (query.page - 1) * query.page_size).limit(query.page_size))).all()
    return rows, total


def _teacher_scope(teacher):
    return Assessment.org_id == teacher.org_id, Assessment.teacher_id == teacher.id


async def get_record(session, teacher, month):
    return (await session.exec(select(Assessment).where(
        *_teacher_scope(teacher), Assessment.evaluation_month == month,
    ))).one_or_none()


async def history(session, teacher):
    return (await session.exec(select(
        Assessment.evaluation_month, Assessment.total_score, Assessment.updated_at,
    ).where(*_teacher_scope(teacher)).order_by(Assessment.evaluation_month.desc()))).all()


async def save_record(session, teacher, month, version_no, actor_id, values):
    if version_no == 0:
        statement = insert(Assessment).values(
            org_id=teacher.org_id, teacher_id=teacher.id, evaluation_month=month,
            created_by=actor_id, updated_by=actor_id, version_no=1, **values,
        ).on_conflict_do_nothing(constraint="uk_edu_eval_teaching_assessment_teacher_month")
    else:
        statement = update(Assessment).where(
            *_teacher_scope(teacher), Assessment.evaluation_month == month, Assessment.version_no == version_no,
        ).values(updated_by=actor_id, updated_at=utc_now(), version_no=version_no + 1, **values)
    return (await session.execute(statement.returning(Assessment))).scalar_one_or_none()
