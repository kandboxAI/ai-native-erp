"""招生核算候选只读契约：限定已授权老师及学校范围内的有效申请。

付款结清与核算归月由Service读取独立台账，不依赖旧AR回写字段。
"""
from sqlmodel import select
from app.modules.admission.models import AdmApplication
from app.modules.masterdata.models import MdPerson

ACTIVE_APPLICATION = ("submitted", "reviewing", "approved")


async def recruitment_sources(session, teacher):
    from app.modules.education.organization_rules import school_family_ids
    org_ids = await school_family_ids(session, teacher.org_id)
    rows = (await session.exec(select(AdmApplication, MdPerson.full_name).join(
        MdPerson, MdPerson.party_id == AdmApplication.party_id
    ).where(AdmApplication.teacher_id == teacher.id, AdmApplication.org_id.in_(org_ids),
            MdPerson.deleted_at.is_(None), AdmApplication.status_code.in_(ACTIVE_APPLICATION))
        .order_by(AdmApplication.application_no))).all()
    return rows
