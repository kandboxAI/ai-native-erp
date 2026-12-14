"""教材物品领用（需求 11 / 批次 P2-4）的租户开通数据。

三件事：
1. **教材物资分类**：`md_item_category` 是物料分类的唯一来源（不另建字典，避免两处口径）。
   教务页面的「教材 / 教辅 / 教学用品 / 其他」四个分类在这里补齐，已存在则不重复插入。
2. **仓库**：统一在 inv 仓储配置中创建及授权，不再自动建立固定教材仓。
3. **默认角色授权**：教务科与后勤科管台账，教师可发起领用，只补缺失授权，不覆盖学校已有设置。
"""

from sqlmodel import select

from app.modules.inventory.models import MdItemCategory
from app.modules.permission.models import SysPermission
from app.modules.role.models import SysRole
from app.modules.role_permission.models import SysRolePermission

from .catalog_materials import (
    PERM_EXPORT,
    PERM_MANAGE,
    PERM_VIEW,
)

# 教务科教材管理的四个固定分类（与前端页面下拉一致）
TEXTBOOK_CATEGORIES = ("教材", "教辅", "教学用品", "其他")

_READ_ROLES = {"principal", "academic_office", "teacher", "homeroom_teacher", "logistics"}
_MANAGE_ROLES = {"academic_office", "logistics"}
_EXPORT_ROLES = {"academic_office", "logistics"}

DEFAULTS = {
    PERM_VIEW: _READ_ROLES,
    PERM_MANAGE: _MANAGE_ROLES,
    PERM_EXPORT: _EXPORT_ROLES,
}


async def setup_tenant(session, ctx):
    """可重复维护基础配置；不修改学校角色授权。"""
    existing_categories = set(
        (
            await session.exec(
                select(MdItemCategory.category_name).where(MdItemCategory.deleted_at.is_(None))
            )
        ).all()
    )
    for category_name in TEXTBOOK_CATEGORIES:
        if category_name in existing_categories:
            continue
        session.add(
            MdItemCategory(
                category_name=category_name,
                description="教务科教材物品管理内置分类",
                created_by=ctx.admin_user_id,
                updated_by=ctx.admin_user_id,
            )
        )
    await session.flush()


async def initialize_default_grants(session, ctx):
    """仅首次开通或显式恢复时初始化默认授权。"""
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
        granted_roles = DEFAULTS[permission.permission_key]
        for role in roles:
            relation = (role.id, permission.id)
            if role.role_no in granted_roles and relation not in existing:
                session.add(SysRolePermission(role_id=role.id, permission_id=permission.id))
                existing.add(relation)
    await session.flush()
