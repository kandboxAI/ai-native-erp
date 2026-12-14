from collections import defaultdict

from sqlalchemy import func
from sqlmodel import select

from app.auth.scope_filters import alive_condition, org_column_scope_condition, scoped_conditions
from app.framework.datetime_local import local_now
from app.modules.masterdata.models import MdPerson
from app.modules.organization.models import SysOrg

from .insurance_policy_models import EduInsurancePurchaseNotice as Notice, EduInsurancePurchaseNoticeStudent as Target
from .models import EduClass, EduClassMember, EduGuardian, EduStudent, EduStudentGuardian
from .scope import _open


async def classes(session, user, permission, *, class_ids=None):
    query = (
        select(EduClass.id, EduClass.org_id, EduClass.class_name, SysOrg.org_name)
        .join(SysOrg, SysOrg.id == EduClass.org_id)
        .where(EduClass.is_active.is_(True), SysOrg.is_active.is_(True), alive_condition(SysOrg),
               *scoped_conditions(EduClass, user, permission))
        .order_by(SysOrg.org_name, EduClass.class_name, EduClass.id)
    )
    if class_ids is not None:
        query = query.where(EduClass.id.in_(class_ids))
    return (await session.exec(query)).all()


async def class_students(session, class_ids):
    rows = (await session.exec(
        select(EduClassMember.class_id, EduStudent.id)
        .select_from(EduClassMember)
        .join(EduClass, (EduClass.id == EduClassMember.class_id) & (EduClass.org_id == EduClassMember.org_id))
        .join(EduStudent, (EduStudent.id == EduClassMember.student_id) & (EduStudent.org_id == EduClassMember.org_id))
        .where(EduClassMember.class_id.in_(class_ids), EduStudent.is_active.is_(True),
               alive_condition(EduStudent), _open(EduClassMember, local_now().date()))
        .distinct()
    )).all()
    students = defaultdict(list)
    for class_id, student_id in rows:
        students[class_id].append(student_id)
    return students


async def published_class_ids(session, class_ids, insurance_year, insurance_type_code):
    return set((await session.exec(
        select(Notice.class_id).where(Notice.class_id.in_(class_ids), Notice.insurance_year == insurance_year,
                                      Notice.insurance_type_code == insurance_type_code)
    )).all())


async def insert_notice(session, notice, student_ids, actor):
    session.add(notice)
    await session.flush()
    for student_id in student_ids:
        session.add(Target(notice_id=notice.id, student_id=student_id, org_id=notice.org_id, created_by=actor))


def scoped_notices(user, permission):
    return select(Notice, EduClass.class_name).join(
        EduClass, (EduClass.id == Notice.class_id) & (EduClass.org_id == Notice.org_id),
    ).where(*scoped_conditions(EduClass, user, permission))


async def list_notices(session, user, permission, page, page_size):
    query = scoped_notices(user, permission)
    total = (await session.exec(select(func.count()).select_from(query.subquery()))).one()
    rows = (await session.exec(query.order_by(Notice.created_at.desc(), Notice.id.desc())
        .offset((page - 1) * page_size).limit(page_size))).all()
    return rows, total


async def notice_detail(session, notice_id, user, permission):
    return (await session.exec(scoped_notices(user, permission).where(Notice.id == notice_id))).one_or_none()


async def notice_students(session, notice, *, page, page_size):
    query = (
        select(Target, EduStudent.student_no, MdPerson.full_name)
        .join(EduStudent, EduStudent.id == Target.student_id)
        .outerjoin(MdPerson, (MdPerson.party_id == EduStudent.party_id) & alive_condition(MdPerson))
        .where(Target.notice_id == notice.id, Target.org_id == notice.org_id,
               EduStudent.org_id == notice.org_id, alive_condition(EduStudent), Target.confirmed_at.is_not(None))
    )
    total = (await session.exec(select(func.count()).select_from(query.subquery()))).one()
    rows = (await session.exec(query.order_by(MdPerson.full_name, EduStudent.student_no, Target.id)
        .offset((page - 1) * page_size).limit(page_size))).all()
    return rows, total


def family_targets(user, permission):
    guardian = (
        select(EduGuardian.id, EduGuardian.party_id)
        .join(EduStudentGuardian, EduStudentGuardian.guardian_id == EduGuardian.id)
        .where(EduGuardian.party_id == user.party_id, EduGuardian.org_id == Target.org_id,
               EduStudentGuardian.org_id == Target.org_id, EduStudentGuardian.student_party_id == EduStudent.party_id,
               alive_condition(EduGuardian), _open(EduStudentGuardian, local_now().date()))
        .correlate(Target, EduStudent)
    )
    guardian_id = guardian.with_only_columns(EduGuardian.id).limit(1).scalar_subquery()
    query = (select(Target, Notice, EduClass.class_name, MdPerson.full_name, guardian_id.label("guardian_id"))
        .select_from(Target)
        .join(Notice, (Notice.id == Target.notice_id) & (Notice.org_id == Target.org_id))
        .join(EduClass, (EduClass.id == Notice.class_id) & (EduClass.org_id == Notice.org_id))
        .join(EduStudent, (EduStudent.id == Target.student_id) & (EduStudent.org_id == Target.org_id))
        .join(MdPerson, (MdPerson.party_id == EduStudent.party_id) & alive_condition(MdPerson))
        .where(alive_condition(EduStudent), alive_condition(EduClass)))
    if user.party_id is None:
        return query.where(False)
    scope = org_column_scope_condition(Target.org_id, user, permission)
    if scope is not None:
        query = query.where(scope)
    return query.where(guardian.exists())


async def list_family_targets(session, user, permission, notice_id):
    return (await session.exec(
        family_targets(user, permission).where(Notice.id == notice_id).order_by(MdPerson.full_name, Target.id)
    )).all()


async def target_for_confirmation(session, user, permission, target_id):
    return (await session.exec(family_targets(user, permission).where(Target.id == target_id)
        .with_for_update(of=Target))).one_or_none()


async def guardian_name(session, party_id):
    return (await session.exec(select(MdPerson.full_name).where(
        MdPerson.party_id == party_id, alive_condition(MdPerson),
    ))).one_or_none()


async def record_waiver(session, target, *, guardian_id, name, statement, now, actor):
    target.guardian_id = guardian_id
    target.guardian_name_snapshot = name
    target.statement_snapshot = statement
    target.confirmed_at = now
    target.updated_by = actor
    session.add(target)

