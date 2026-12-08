"""资产管理默认角色授权；只补缺失授权，不覆盖学校配置。"""

from sqlmodel import select

from app.modules.permission.models import SysPermission
from app.modules.role.models import SysRole
from app.modules.role_permission.models import SysRolePermission


DEFAULTS = {
    "asset_register:confirm": {"logistics"},
    "asset_register:void": {"logistics"},
    "asset_handover:list": {"logistics"},
    "asset_handover:create": {"logistics"},
    "asset_handover:manage": {"logistics"},
    "asset_handover:receive": {"logistics"},
}


async def setup_tenant(session, ctx) -> None:
    del ctx
    permissions = (
        await session.exec(
            select(SysPermission).where(
                SysPermission.permission_key.in_(DEFAULTS),
                SysPermission.deleted_at.is_(None),
            )
        )
    ).all()
    roles = (
        await session.exec(
            select(SysRole).where(SysRole.deleted_at.is_(None), SysRole.is_active.is_(True))
        )
    ).all()
    existing = set(
        (await session.exec(select(SysRolePermission.role_id, SysRolePermission.permission_id))).all()
    )
    for permission in permissions:
        for role in roles:
            key = (role.id, permission.id)
            if role.role_no in DEFAULTS[permission.permission_key] and key not in existing:
                session.add(SysRolePermission(role_id=role.id, permission_id=permission.id))
                existing.add(key)
    await session.flush()
