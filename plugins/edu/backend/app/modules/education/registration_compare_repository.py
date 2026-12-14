"""在校名单与最近一次学籍对比的仓储。"""

from sqlalchemy import delete
from sqlmodel import select

from app.auth.scope_filters import scoped_conditions
from app.framework.db.models import utc_now
from app.modules.masterdata.identity import active_id_cards
from app.modules.masterdata.models import MdPerson
from app.modules.organization.models import SysOrg
from app.modules.user_profile.models import SysUser

from .models import EduClass, EduClassMember, EduRegistration, EduStudent
from .organization_rules import ORG_TYPE_CAMPUS, SCHOOL_LEVEL_TYPES
from .registration_compare_models import EduStuRegistrationComparison as Comparison, EduStuRegistrationDifference as Difference
from .repository import open_condition

PERMISSION = "student:registration:compare"


async def organizations(session, user):
    statement = select(SysOrg.id, SysOrg.org_name).where(
        *scoped_conditions(SysOrg, user, "student:list"),
        *scoped_conditions(SysOrg, user, PERMISSION),
        SysOrg.is_active.is_(True),
        SysOrg.org_type_code.in_({*SCHOOL_LEVEL_TYPES, ORG_TYPE_CAMPUS}),
    ).order_by(SysOrg.org_name, SysOrg.id)
    return [{"value": org_id, "label": name} for org_id, name in (await session.exec(statement)).all()]


async def current_roster(session, user, org_id):
    class_name = select(EduClass.class_name).join(
        EduClassMember, EduClassMember.class_id == EduClass.id
    ).where(
        EduClassMember.student_id == EduStudent.id,
        EduClassMember.org_id == org_id, EduClass.org_id == org_id,
        EduClass.deleted_at.is_(None), open_condition(EduClassMember),
    ).order_by(EduClassMember.valid_from.desc(), EduClassMember.id.desc()).limit(1).scalar_subquery()
    registration_no = select(EduRegistration.registration_no).where(
        EduRegistration.student_id == EduStudent.id,
        EduRegistration.org_id == org_id,
        EduRegistration.deleted_at.is_(None), open_condition(EduRegistration),
    ).order_by(EduRegistration.valid_from.desc(), EduRegistration.id.desc()).limit(1).scalar_subquery()
    statement = select(
        EduStudent.party_id, MdPerson.full_name, EduStudent.student_no, registration_no, class_name,
    ).join(MdPerson, MdPerson.party_id == EduStudent.party_id).where(
        *scoped_conditions(EduStudent, user, "student:list"),
        EduStudent.org_id == org_id, EduStudent.status_code == "enrolled", MdPerson.deleted_at.is_(None),
    ).order_by(EduStudent.student_no, EduStudent.id)
    roster = (await session.exec(statement)).all()
    cards = await active_id_cards(session, [row[0] for row in roster]) if roster else []
    return roster, cards


async def latest(session, org_id):
    rows = (await session.exec(
        select(Comparison, Difference, SysUser.display_name)
        .outerjoin(Difference, Difference.comparison_id == Comparison.id)
        .outerjoin(SysUser, SysUser.id == Comparison.updated_by)
        .where(Comparison.org_id == org_id)
        .order_by(Difference.id)
    )).all()
    if not rows:
        return None
    result, _, operator_name = rows[0]
    return {
        "file_name": result.file_name,
        "compared_at": result.updated_at,
        "operator_name": operator_name,
        "system_count": result.system_count,
        "excel_count": result.excel_count,
        "matched_count": result.matched_count,
        "differences": [
            {
                "side_key": row.side_key,
                "result_key": row.result_key,
                "full_name": row.full_name_snapshot,
                "student_no": row.student_no_snapshot,
                "registration_no": row.registration_no_snapshot,
                "class_name": row.class_name_snapshot,
                "excel_row_no": row.excel_row_no,
                "reason": row.reason,
            }
            for _, row, _ in rows if row is not None
        ],
    }


async def replace_latest(session, org_id, actor, file_name, system_count, excel_count, matched_count, differences):
    # 同校共享一份结果，串行替换明细，提交失败时原结果仍可读取。
    await session.exec(select(SysOrg.id).where(SysOrg.id == org_id).with_for_update())
    result = (await session.exec(select(Comparison).where(Comparison.org_id == org_id))).one_or_none()
    if result is None:
        result = Comparison(org_id=org_id, created_by=actor)
    else:
        await session.execute(delete(Difference).where(Difference.comparison_id == result.id))
    result.file_name = file_name
    result.system_count = system_count
    result.excel_count = excel_count
    result.matched_count = matched_count
    result.updated_at = utc_now()
    result.updated_by = actor
    session.add(result)
    await session.flush()
    session.add_all([
        Difference(org_id=org_id, comparison_id=result.id, created_by=actor, updated_by=actor, **row)
        for row in differences
    ])
    await session.flush()
    output = await latest(session, org_id)
    await session.commit()
    return output
