from sqlalchemy import delete, func, or_
from sqlmodel import select

from app.auth.scope_filters import org_column_scope_condition, scoped_conditions
from app.modules.masterdata.models import MdPerson

from .league_record_models import EduStuLeagueRecord as Record, EduStuLeagueRecordStudent as Participant
from .models import EduStudent

VIEW = "student_league_record:view"
MANAGE = "student_league_record:manage"


async def record(session, record_id, user, *, write=False, lock=True):
    conditions = scoped_conditions(Record, user, VIEW)
    if write:
        conditions += scoped_conditions(Record, user, MANAGE)
    statement = select(Record).where(Record.id == record_id, *conditions)
    if write and lock:
        statement = statement.with_for_update()
    return (await session.exec(statement)).one_or_none()


async def records(session, query, user):
    conditions = scoped_conditions(Record, user, VIEW)
    if query.keyword.strip():
        term = query.keyword.strip()
        conditions.append(or_(Record.title.contains(term, autoescape=True),
                              Record.recorder_name_snapshot.contains(term, autoescape=True)))
    if query.record_type_code:
        conditions.append(Record.record_type_code == query.record_type_code)
    if query.date_from:
        conditions.append(Record.record_date >= query.date_from)
    if query.date_to:
        conditions.append(Record.record_date <= query.date_to)
    total = (await session.exec(select(func.count()).select_from(Record).where(*conditions))).one()
    rows = (await session.exec(select(Record).where(*conditions)
        .order_by(Record.record_date.desc(), Record.created_at.desc(), Record.id.desc())
        .offset((query.page - 1) * query.page_size).limit(query.page_size))).all()
    editable = set()
    if rows and MANAGE in user.permissions:
        editable = set((await session.exec(select(Record.id).where(
            Record.id.in_([row.id for row in rows]), *scoped_conditions(Record, user, MANAGE),
        ))).all())
    counts = dict((await session.exec(select(Participant.record_id, func.count())
        .join(Record, Record.id == Participant.record_id)
        .where(Record.id.in_([row.id for row in rows]), Participant.org_id == Record.org_id)
        .group_by(Participant.record_id))).all()) if rows else {}
    return rows, total, editable, counts


async def participants(session, row):
    return (await session.exec(select(Participant).where(
        Participant.record_id == row.id, Participant.org_id == row.org_id,
    ).order_by(Participant.created_at, Participant.id))).all()


async def available_students(session, user, org_id, keyword="", ids=None):
    # 记录维护权限允许选择同组织在籍学生，仅读取编号与姓名，不能读取学生完整档案。
    conditions = [EduStudent.org_id == org_id, EduStudent.deleted_at.is_(None),
        EduStudent.is_active.is_(True), EduStudent.status_code == "enrolled", MdPerson.deleted_at.is_(None)]
    scope = org_column_scope_condition(EduStudent.org_id, user, MANAGE)
    if scope is not None:
        conditions.append(scope)
    if ids is not None:
        conditions.append(EduStudent.id.in_(ids))
    if keyword.strip():
        conditions.append(or_(MdPerson.full_name.contains(keyword.strip(), autoescape=True),
            EduStudent.student_no.contains(keyword.strip(), autoescape=True)))
    statement = (select(EduStudent.id, EduStudent.student_no, MdPerson.full_name)
        .join(MdPerson, MdPerson.party_id == EduStudent.party_id).where(*conditions)
        .order_by(EduStudent.student_no, EduStudent.id))
    return (await session.exec(statement if ids is not None else statement.limit(50))).all()


async def save(session, row):
    session.add(row)
    await session.flush()


async def sync_participants(session, row, wanted, new_students, user):
    await session.exec(delete(Participant).where(Participant.record_id == row.id,
        Participant.org_id == row.org_id, Participant.student_id.not_in(wanted)))
    for student_id, _, name in new_students:
        session.add(Participant(org_id=row.org_id, record_id=row.id, student_id=student_id,
            student_name_snapshot=name, created_by=user.user_id, updated_by=user.user_id))
    await session.flush()
