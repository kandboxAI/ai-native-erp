from collections import defaultdict

from sqlalchemy import func, tuple_
from sqlalchemy.dialects.postgresql import insert
from sqlmodel import select

from app.auth.scope_filters import alive_condition, scoped_conditions
from app.core.exceptions import AppException
from app.framework.datetime_local import format_display_datetime, local_date_end, local_date_start, local_now
from app.framework.db.models import utc_now
from app.modules.masterdata.identity import ID_CARD
from app.modules.masterdata.models import MdPerson, MdPersonPii
from app.modules.organization.models import SysOrg

from .insurance_policy_models import (
    EduInsurancePolicy as Policy, EduInsurancePolicyEnrollment as Enrollment,
    EduInsurancePolicyType as PolicyType,
    EduInsurancePurchaseNotice as Notice, EduInsurancePurchaseNoticeStudent as NoticeStudent,
)
from .models import EduClass, EduClassMember, EduStudent
from .organization_rules import ORG_TYPE_CAMPUS, SCHOOL_LEVEL_TYPES
from .scope import _open
from .student_models import EduStudentInsurance


async def organizations(session, user, permission, org_id=None):
    statement = select(SysOrg.id, SysOrg.org_name).where(
        SysOrg.is_active.is_(True), SysOrg.org_type_code.in_([*SCHOOL_LEVEL_TYPES, ORG_TYPE_CAMPUS]),
        *scoped_conditions(SysOrg, user, permission),
    )
    if org_id is not None:
        statement = statement.where(SysOrg.id == org_id)
    return (await session.exec(statement.order_by(SysOrg.org_name))).all()


async def get_policy(session, policy_id, user, permission, *, lock=False):
    statement = select(Policy).where(Policy.id == policy_id, *scoped_conditions(Policy, user, permission))
    if lock:
        statement = statement.with_for_update()
    return (await session.exec(statement)).one_or_none()


async def list_policies(session, user, permission, *, page, page_size, keyword, type_code, effective_from, effective_to):
    conditions = scoped_conditions(Policy, user, permission)
    if keyword:
        conditions.append(Policy.insurer_name.icontains(keyword, autoescape=True) |
                          Policy.policy_no.icontains(keyword, autoescape=True))
    if type_code:
        conditions.append(Policy.id.in_(
            select(PolicyType.policy_id).where(PolicyType.insurance_type_code == type_code)))
    if effective_from:
        conditions.append(Policy.effective_at >= local_date_start(effective_from))
    if effective_to:
        conditions.append(Policy.effective_at <= local_date_end(effective_to))
    total = (await session.exec(select(func.count()).select_from(Policy).where(*conditions))).one()
    rows = (await session.exec(select(Policy, SysOrg.org_name).join(SysOrg, SysOrg.id == Policy.org_id)
        .where(*conditions).order_by(Policy.effective_at.desc(), Policy.id.desc())
        .offset((page - 1) * page_size).limit(page_size))).all()
    return rows, total


async def policy_types(session, policy_ids):
    return (await session.exec(select(PolicyType).where(PolicyType.policy_id.in_(policy_ids))
        .order_by(PolicyType.insurance_type_code))).all()


def _policy_enrollments(policy_ids, user, permission):
    # 人数和名单使用同一份关联与数据范围条件。
    return (
        select(PolicyType.policy_id, EduStudent.id.label("student_id"), EduStudent.student_no,
               EduStudent.party_id, EduStudent.org_id, EduStudentInsurance.insurance_year,
               PolicyType.insurance_type_code)
        .select_from(PolicyType)
        .join(Policy, (Policy.id == PolicyType.policy_id) & (Policy.org_id == PolicyType.org_id))
        .join(Enrollment, Enrollment.policy_type_id == PolicyType.id)
        .join(EduStudentInsurance, EduStudentInsurance.id == Enrollment.insurance_id)
        .join(EduStudent, EduStudent.id == EduStudentInsurance.student_id)
        .where(PolicyType.policy_id.in_(policy_ids),
               Enrollment.org_id == PolicyType.org_id, EduStudentInsurance.org_id == PolicyType.org_id,
               EduStudent.org_id == PolicyType.org_id, alive_condition(EduStudentInsurance),
               *scoped_conditions(EduStudent, user, permission))
        .subquery()
    )


async def enrollment_counts(session, policy_ids, user, permission):
    links = _policy_enrollments(policy_ids, user, permission)
    statement = select(links.c.policy_id, func.count(func.distinct(links.c.student_id))).group_by(links.c.policy_id)
    return dict((await session.exec(statement)).all())


def _current_class_name(student_id, org_id):
    return (
        select(EduClass.class_name)
        .join(EduClassMember, EduClassMember.class_id == EduClass.id)
        .where(EduClassMember.student_id == student_id, EduClassMember.org_id == org_id,
               EduClass.org_id == org_id, alive_condition(EduClass), _open(EduClassMember, local_now().date()))
        .order_by(EduClassMember.valid_from.desc(), EduClassMember.id.desc()).limit(1)
        .scalar_subquery()
        .label("class_name")
    )


async def linked_students(session, policy_id, user, permission, *, keyword, page, page_size):
    links = _policy_enrollments([policy_id], user, permission)
    students = (
        select(links.c.student_id, links.c.student_no, links.c.org_id, MdPerson.full_name.label("student_name"))
        .select_from(links)
        .outerjoin(MdPerson, (MdPerson.party_id == links.c.party_id) & alive_condition(MdPerson))
        .distinct()
    )
    if keyword:
        students = students.where(MdPerson.full_name.icontains(keyword, autoescape=True) |
                                  links.c.student_no.icontains(keyword, autoescape=True))
    eligible = students.subquery()
    total = (await session.exec(select(func.count()).select_from(eligible))).one()
    rows = (await session.exec(
        select(eligible.c.student_id, eligible.c.student_no, eligible.c.student_name,
               _current_class_name(eligible.c.student_id, eligible.c.org_id))
        .order_by(eligible.c.student_name, eligible.c.student_no, eligible.c.student_id)
        .offset((page - 1) * page_size).limit(page_size)
    )).all()
    if not rows:
        return [], total
    coverage = defaultdict(lambda: defaultdict(list))
    for student_id, year, code in (await session.exec(
        select(links.c.student_id, links.c.insurance_year, links.c.insurance_type_code)
        .where(links.c.student_id.in_([row.student_id for row in rows]))
        .order_by(links.c.insurance_year.desc(), links.c.insurance_type_code)
    )).all():
        coverage[student_id][year].append(code)
    return [
        {"student_id": student_id, "student_no": student_no, "student_name": student_name, "class_name": class_name,
         "coverage": [{"insurance_year": year, "type_codes": codes} for year, codes in coverage[student_id].items()]}
        for student_id, student_no, student_name, class_name in rows
    ], total


async def enrolled_type_ids(session, type_ids):
    return set((await session.exec(select(Enrollment.policy_type_id).distinct()
        .where(Enrollment.policy_type_id.in_(type_ids)))).all())


async def save_policy(session, policy, fields, actor):
    for key, value in fields.items():
        setattr(policy, key, value)
    policy.updated_by = actor
    session.add(policy)
    await session.flush()


async def update_policy_types(session, policy, removed, added, actor):
    for row in removed:
        await session.delete(row)
    for code in sorted(added):
        session.add(PolicyType(policy_id=policy.id, org_id=policy.org_id,
                               insurance_type_code=code, created_by=actor))


async def has_enrollment(session, insurance_id):
    return (await session.exec(select(Enrollment.id).where(Enrollment.insurance_id == insurance_id)
        .limit(1))).first() is not None


async def roster_matches(session, org_id, year, student_nos, identity_nos, user, permission):
    conditions = [EduStudent.org_id == org_id, *scoped_conditions(EduStudent, user, permission)]
    by_no, by_identity = defaultdict(set), defaultdict(set)
    if student_nos:
        rows = (await session.exec(select(EduStudent.student_no, EduStudent.id)
            .where(EduStudent.student_no.in_(student_nos), *conditions))).all()
        for key, student_id in rows:
            by_no[key].add(student_id)
    if identity_nos:
        rows = (await session.exec(select(MdPersonPii.identity_no, EduStudent.id)
            .join(EduStudent, EduStudent.party_id == MdPersonPii.party_id)
            .where(MdPersonPii.identity_type_code == ID_CARD, MdPersonPii.deleted_at.is_(None),
                   MdPersonPii.identity_no.in_(identity_nos), *conditions))).all()
        for key, student_id in rows:
            by_identity[key].add(student_id)
    matched_ids = {student_id for ids in (*by_no.values(), *by_identity.values()) for student_id in ids}
    other_org = (await session.exec(select(EduStudentInsurance.student_id)
        .where(EduStudentInsurance.student_id.in_(matched_ids), EduStudentInsurance.insurance_year == year,
               EduStudentInsurance.org_id != org_id, EduStudentInsurance.deleted_at.is_(None)))).all()
    return by_no, by_identity, set(other_org)


async def roster_student_details(session, student_ids, org_id, user, permission):
    if not student_ids:
        return {}
    statement = (
        select(EduStudent.id, EduStudent.student_no, MdPerson.full_name,
               _current_class_name(EduStudent.id, EduStudent.org_id))
        .outerjoin(MdPerson, (MdPerson.party_id == EduStudent.party_id) & alive_condition(MdPerson))
        .where(EduStudent.id.in_(student_ids), EduStudent.org_id == org_id,
               *scoped_conditions(EduStudent, user, permission))
    )
    return {
        student_id: {"student_no": student_no, "student_name": student_name, "class_name": class_name}
        for student_id, student_no, student_name, class_name in (await session.exec(statement)).all()
    }


async def update_enrollment(session, student_ids, org_id, year, type_ids, flags, user):
    record = EduStudentInsurance
    values = [dict(student_id=student_id, org_id=org_id, insurance_year=year,
                   created_by=user.user_id, updated_by=user.user_id, **flags) for student_id in sorted(student_ids)]
    statement = insert(record).values(values).on_conflict_do_nothing(
        index_elements=[record.student_id, record.insurance_year],
        index_where=record.deleted_at.is_(None),
    ).returning(record.id, record.student_id)
    by_student = {student_id: insurance_id for insurance_id, student_id in (await session.exec(statement)).all()}
    changes = {student_id: dict.fromkeys(flags, None) for student_id in by_student}
    remaining = set(student_ids) - by_student.keys()
    if remaining:
        # 锁定已有登记后再读取旧值。重复导入不覆盖登记的最后修改人和时间。
        existing = (await session.exec(select(record).where(
            record.student_id.in_(remaining), record.org_id == org_id,
            record.insurance_year == year, alive_condition(record),
        ).order_by(record.student_id).with_for_update())).all()
        if len(existing) != len(remaining):
            raise AppException("学生已有其他所属组织的同年度保险登记，请核对后重试", status_code=409)
        for row in existing:
            by_student[row.student_id] = row.id
            before = {key: getattr(row, key) for key, value in flags.items() if getattr(row, key) != value}
            if before:
                changes[row.student_id] = before
                for key in before:
                    setattr(row, key, flags[key])
                row.updated_by, row.updated_at = user.user_id, utc_now()
    statement = insert(Enrollment).values([
        dict(org_id=org_id, insurance_id=insurance_id, policy_type_id=type_id, created_by=user.user_id)
        for insurance_id in by_student.values() for type_id in type_ids
    ]).on_conflict_do_nothing(index_elements=[Enrollment.insurance_id, Enrollment.policy_type_id]
    ).returning(Enrollment.insurance_id, Enrollment.policy_type_id)
    student_by_insurance = {insurance_id: student_id for student_id, insurance_id in by_student.items()}
    return changes, [
        (student_by_insurance[insurance_id], type_id)
        for insurance_id, type_id in (await session.exec(statement)).all()
    ]


async def insurance_waivers(session, students, *, year=None):
    if not students:
        return []
    query = select(
        NoticeStudent.id, NoticeStudent.student_id, Notice.insurance_year, Notice.insurance_type_code,
        NoticeStudent.guardian_name_snapshot, NoticeStudent.statement_snapshot, NoticeStudent.confirmed_at,
    ).join(Notice, (Notice.id == NoticeStudent.notice_id) & (Notice.org_id == NoticeStudent.org_id)).where(
        tuple_(NoticeStudent.student_id, NoticeStudent.org_id).in_(
            [(student.id, student.org_id) for student in students]
        ),
        NoticeStudent.confirmed_at.is_not(None),
    )
    if year is not None:
        query = query.where(Notice.insurance_year == year)
    return (await session.exec(query.order_by(
        Notice.insurance_year.desc(), Notice.insurance_type_code, NoticeStudent.confirmed_at.desc(),
    ))).all()


async def mobile_insurance_records(session, students, year):
    if not students:
        return {}, {}
    records = (await session.exec(select(EduStudentInsurance).where(
        tuple_(EduStudentInsurance.student_id, EduStudentInsurance.org_id).in_(
            [(student.id, student.org_id) for student in students]
        ),
        EduStudentInsurance.insurance_year == year,
        EduStudentInsurance.deleted_at.is_(None),
    ))).all()
    by_org = defaultdict(list)
    for record in records:
        by_org[record.org_id].append(record.id)
    policies = {}
    for org_id, record_ids in by_org.items():
        policies.update(await student_policies(session, record_ids, org_id))
    return {record.student_id: record for record in records}, policies


async def student_policies(session, insurance_ids, org_id):
    rows = (await session.exec(select(Enrollment.insurance_id, PolicyType.insurance_type_code, Policy)
        .select_from(Enrollment)
        .join(PolicyType, PolicyType.id == Enrollment.policy_type_id)
        .join(Policy, Policy.id == PolicyType.policy_id)
        .where(Enrollment.insurance_id.in_(insurance_ids), Enrollment.org_id == org_id,
               PolicyType.org_id == org_id, Policy.org_id == org_id, Policy.deleted_at.is_(None))
        .order_by(Policy.effective_at.desc(), Policy.id, PolicyType.insurance_type_code))).all()
    result = defaultdict(list)
    for insurance_id, type_code, policy in rows:
        result[insurance_id].append({
            "id": policy.id, "insurance_type_code": type_code, "insurer_name": policy.insurer_name,
            "policy_no": policy.policy_no,
            "effective_at": format_display_datetime(policy.effective_at),
            "expiry_at": format_display_datetime(policy.expiry_at),
        })
    return result
