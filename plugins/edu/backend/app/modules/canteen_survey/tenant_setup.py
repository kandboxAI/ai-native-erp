"""菜品调研开通配置：为内置学生角色补齐本人填写权限与移动入口。"""

from sqlmodel import select

from app.modules.miniapp_menu.models import SysMiniappMenu
from app.modules.permission.models import SysPermission
from app.modules.role.models import SysRole
from app.modules.role_miniapp_menu.service import grant_for_permission
from app.modules.role_permission.models import SysRolePermission


RESPOND_PERMISSION = "canteen:survey:respond"
DEFAULT_ROLE_NOS = {"student"}


async def setup_tenant(session, ctx):
    """可重复维护基础配置；不修改学校角色授权。"""
    return None


async def initialize_default_grants(session, ctx):
    """仅首次开通或显式恢复时初始化默认授权。"""
    del ctx
    permission = (
        await session.exec(
            select(SysPermission).where(
                SysPermission.permission_key == RESPOND_PERMISSION,
                SysPermission.is_active.is_(True),
                SysPermission.deleted_at.is_(None),
            )
        )
    ).first()
    if permission is None:
        return
    roles = (
        await session.exec(
            select(SysRole).where(
                SysRole.role_no.in_(DEFAULT_ROLE_NOS),
                SysRole.is_active.is_(True),
                SysRole.deleted_at.is_(None),
            )
        )
    ).all()
    existing_role_ids = set(
        (
            await session.exec(
                select(SysRolePermission.role_id).where(
                    SysRolePermission.permission_id == permission.id,
                    SysRolePermission.role_id.in_([role.id for role in roles]),
                )
            )
        ).all()
    ) if roles else set()
    for role in roles:
        if role.id not in existing_role_ids:
            session.add(
                SysRolePermission(
                    role_id=role.id,
                    permission_id=permission.id,
                    data_scope_code="self",
                )
            )
    await session.flush()
    menu = (
        await session.exec(
            select(SysMiniappMenu).where(
                SysMiniappMenu.portal_code == "standard",
                SysMiniappMenu.menu_key == "edu_taste",
                SysMiniappMenu.is_active.is_(True),
                SysMiniappMenu.deleted_at.is_(None),
            )
        )
    ).first()
    if menu is not None:
        await grant_for_permission(session, menu.id, RESPOND_PERMISSION)


__all__ = ["setup_tenant"]
