"""学费（L3）默认角色授权。

- ``principal``：查看 + 导出（全校）
- ``academic_office``：查看 + 维护收费计划 + 导出
- ``finance``：查看 + 维护收费计划 + 导出（另在 ``ar/tenant_setup.py`` 拿到 ``ar_payment:manage`` 才能登记缴费）
- ``homeroom_teacher``：仅查看（数据范围 ``related`` 收窄到本班，需求 88「只看本班欠费」）
- ``student`` / ``parent``：仅查看（数据范围 ``self``，只看本人/子女）
- 任课教师（``teacher``）不在本表：其 ``education:fee:view`` 由内置角色的模块级只读授予，同样受数据范围限制；
  收费总额/进度等汇总接口另需 ``ar_report:view``，教师未授予。
"""

from sqlmodel import select

from app.modules.permission.models import SysPermission
from app.modules.role.models import SysRole
from app.modules.role_permission.models import SysRolePermission

DEFAULTS = {
    "education:collection:view": {"homeroom_teacher", "finance"},
    "education:collection:manage": {"homeroom_teacher"},
    "education:collection:review": {"finance"},
    "education:fee:view": {"principal", "academic_office", "finance", "homeroom_teacher", "student", "parent"},
    "education:fee:plan": {"academic_office", "finance"},
}


async def setup_tenant(session, ctx):
    """可重复维护基础配置；不修改学校角色授权。"""
    return None


async def initialize_default_grants(session, ctx):
    """仅首次开通或显式恢复时初始化默认授权。"""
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
    existing = set((await session.exec(select(SysRolePermission.role_id, SysRolePermission.permission_id))).all())
    for permission in permissions:
        for role in roles:
            key = (role.id, permission.id)
            if role.role_no in DEFAULTS[permission.permission_key] and key not in existing:
                session.add(SysRolePermission(role_id=role.id, permission_id=permission.id))
                existing.add(key)
    await session.flush()
    from app.modules.role_menu.service import service as role_menus
    await role_menus.grant_for_permission(session, "EduFeeCollections", "education:collection:view")
