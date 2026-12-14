"""维修租户配置：升级默认小程序入口，并为默认后勤角色补齐处理授权。"""

from sqlmodel import select

from app.modules.miniapp_menu.models import SysMiniappMenu
from app.modules.miniapp_menu.service import ensure_catalog_entries
from app.modules.permission.models import SysPermission
from app.modules.role.models import SysRole
from app.modules.role_miniapp_menu.service import grant_for_permission
from app.modules.role_permission.models import SysRolePermission

from .catalog import MINIAPP_MENUS


HANDLER_PERMISSION_KEYS = {
    "repair_order:list",
    "repair_order:detail",
    "repair_order:handle",
}
DEFAULT_ROLE_NOS = {"logistics"}
HANDLER_MENU_KEY = "repair_order_handle"


async def setup_tenant(session, ctx):
    """可重复维护基础配置；不修改学校角色授权。"""
    await ensure_catalog_entries(
        session, MINIAPP_MENUS,
        previous_names={"edu_repair": "设备报修", "repair_order_handle": "维修工单"},
    )


async def initialize_default_grants(session, ctx):
    """仅首次开通或显式恢复时初始化默认授权。"""
    del ctx
    permissions = (
        await session.exec(
            select(SysPermission).where(
                SysPermission.permission_key.in_(HANDLER_PERMISSION_KEYS),
                SysPermission.is_active.is_(True),
                SysPermission.deleted_at.is_(None),
            )
        )
    ).all()
    roles = (
        await session.exec(
            select(SysRole).where(
                SysRole.role_no.in_(DEFAULT_ROLE_NOS),
                SysRole.is_active.is_(True),
                SysRole.deleted_at.is_(None),
            )
        )
    ).all()
    role_ids = [role.id for role in roles]
    permission_ids = [permission.id for permission in permissions]
    existing = (
        set(
            (
                await session.exec(
                    select(
                        SysRolePermission.role_id,
                        SysRolePermission.permission_id,
                    ).where(
                        SysRolePermission.role_id.in_(role_ids),
                        SysRolePermission.permission_id.in_(permission_ids),
                    )
                )
            ).all()
        )
        if role_ids and permission_ids
        else set()
    )
    for role in roles:
        for permission in permissions:
            key = (role.id, permission.id)
            if key not in existing:
                session.add(
                    SysRolePermission(
                        role_id=role.id,
                        permission_id=permission.id,
                    )
                )
                existing.add(key)
    await session.flush()
    menu = (
        await session.exec(
            select(SysMiniappMenu).where(
                SysMiniappMenu.portal_code == "standard",
                SysMiniappMenu.menu_key == HANDLER_MENU_KEY,
                SysMiniappMenu.is_active.is_(True),
                SysMiniappMenu.deleted_at.is_(None),
            )
        )
    ).first()
    if menu is not None:
        await grant_for_permission(
            session,
            menu.id,
            "repair_order:handle",
        )


__all__ = ["setup_tenant"]
