"""已授权入学动作中的监护人持久化；不提交事务。"""
from sqlalchemy import or_
from sqlmodel import select
from app.core.exceptions import AppException
from app.modules.masterdata.models import MdPerson, MdPersonContact
from app.modules.user_profile.models import SysUser
from app.auth.user_org_access import user_can_access_org_condition
from .models import EduGuardian, EduStudentGuardian


async def account_can_access_org(session, user_id, org_id):
    return (await session.exec(select(SysUser.id).where(SysUser.id == user_id,
        SysUser.deleted_at.is_(None), SysUser.is_active.is_(True),
        user_can_access_org_condition(org_id)))).first() is not None


async def persons_by_mobile(session, mobile):
    return (await session.exec(select(MdPerson).join(MdPersonContact,
        MdPersonContact.party_id == MdPerson.party_id).where(
        MdPerson.deleted_at.is_(None), MdPersonContact.deleted_at.is_(None),
        MdPersonContact.contact_type_code == "mobile", MdPersonContact.contact_value == mobile,
    ).distinct())).all()


async def person_by_user(session, user_id):
    rows = (await session.exec(select(MdPerson).where(MdPerson.user_id == user_id,
        MdPerson.deleted_at.is_(None)))).all()
    if len(rows) != 1:
        raise AppException("家长账号关联人员不明确，请先核对", 409)
    return rows[0]


async def guardian_by_party(session, party_id):
    return (await session.exec(select(EduGuardian).where(EduGuardian.party_id == party_id,
        EduGuardian.deleted_at.is_(None)))).one_or_none()


async def ensure_guardian_and_link(session, *, person, student, day, actor_id):
    guardian = await guardian_by_party(session, person.party_id)
    if guardian is not None and guardian.org_id != student.org_id:
        raise AppException("家长监护人身份属于其他组织，请先核对", 409)
    if guardian is None:
        guardian = EduGuardian(org_id=student.org_id, party_id=person.party_id,
            created_by=actor_id, updated_by=actor_id)
        session.add(guardian)
        await session.flush()
    future = (await session.exec(select(EduStudentGuardian).where(
        EduStudentGuardian.student_party_id == student.party_id, EduStudentGuardian.guardian_id == guardian.id,
        EduStudentGuardian.org_id == student.org_id,
        or_(EduStudentGuardian.valid_to.is_(None), EduStudentGuardian.valid_to > day),
    ))).all()
    if not future:
        primary = (await session.exec(select(EduStudentGuardian.id).where(
            EduStudentGuardian.org_id == student.org_id, EduStudentGuardian.student_party_id == student.party_id,
            EduStudentGuardian.is_primary.is_(True), EduStudentGuardian.valid_from <= day,
            or_(EduStudentGuardian.valid_to.is_(None), EduStudentGuardian.valid_to > day),
        ))).first()
        session.add(EduStudentGuardian(org_id=student.org_id, student_party_id=student.party_id,
            guardian_id=guardian.id, relation_code="other", is_primary=primary is None,
            can_pickup=False, valid_from=day, created_by=actor_id, updated_by=actor_id))
    elif len(future) != 1 or future[0].valid_from > day:
        raise AppException("学生已有未来或重复的家长关联，请先核对", 409)
    await session.flush()
    return guardian
