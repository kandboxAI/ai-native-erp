"""学生登录账号：手机号即登录名。建档时开通，休学停用、复学恢复，离校办结后停用。"""

from uuid import UUID

from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

from app.auth.login_email import normalize_login_mobile
from app.auth.schemas import AuthenticatedUser
from app.core.exceptions import AppException
from app.framework.db.models import utc_now
from app.modules.masterdata.models import MdPerson
from app.modules.role.models import SysRole
from app.modules.user_profile.models import SysUser, SysUserOrg
from app.modules.user_profile.person_login_service import generate_initial_password
from app.modules.user_profile.provisioning import assign_roles, ensure_auth_user, ensure_membership
from app.modules.user_profile.repository import repository as user_repository

STUDENT_ROLE_NO = "student"


async def provision_student_account(
    session: AsyncSession,
    *,
    person: MdPerson,
    mobile: str | None,
    display_name: str,
    org_id: UUID,
    current_user: AuthenticatedUser,
) -> None:
    """为尚未绑定账号的学生以手机号开通登录。"""
    try:
        mobile = normalize_login_mobile(mobile)
    except ValueError as exc:
        raise AppException("请填写有效的学生手机号，用于开通登录账号") from exc
    if person.user_id is not None:
        return
    auth_user = await ensure_auth_user(
        session, email=None, mobile=mobile, password=generate_initial_password(), is_password_change_required=True,
        require_new=True,
    )
    await ensure_membership(session, auth_user.id, current_user.tenant_id)
    role = (await session.exec(select(SysRole).where(SysRole.role_no == STUDENT_ROLE_NO, SysRole.deleted_at.is_(None)))).first()
    if role is None:
        raise AppException("未找到学生角色，不能开通学生账号", status_code=409)
    user = SysUser(
        org_id=org_id,
        auth_user_id=auth_user.id,
        display_name=display_name,
        org_access_mode_code="primary_only",
        created_by=current_user.user_id,
        updated_by=current_user.user_id,
    )
    session.add(user)
    await session.flush()
    session.add(SysUserOrg(
        org_id=org_id, user_id=user.id, access_type_code="primary", is_primary=True,
        created_by=current_user.user_id, updated_by=current_user.user_id,
    ))
    await assign_roles(session, user.id, [STUDENT_ROLE_NO], created_by=current_user.user_id)
    person.user_id = user.id
    person.updated_by = current_user.user_id
    person.updated_at = utc_now()
    session.add(person)


async def set_student_account_active(session: AsyncSession, party_id: UUID, active: bool, current_user: AuthenticatedUser) -> None:
    """按人员停用或恢复学生进入本租户。没有账号时不处理。"""
    person = await session.get(MdPerson, party_id)
    if person is None or person.user_id is None:
        return
    user = await session.get(SysUser, person.user_id)
    if user is None or user.deleted_at is not None:
        return
    user.is_active = active
    user.updated_by = current_user.user_id
    user.updated_at = utc_now()
    session.add(user)
    await user_repository.set_membership_active(session, user.auth_user_id, current_user.tenant_id, active, current_user.auth_user_id)
