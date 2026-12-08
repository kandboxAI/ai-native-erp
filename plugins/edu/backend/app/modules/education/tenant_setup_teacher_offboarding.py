"""为现有教师岗位补齐本人离职申请入口，管理权限沿用现有配置。"""

from app.modules.miniapp_menu.service import retire_catalog_entry
from app.modules.role_menu.service import service as role_menus
from app.modules.role_permission.service import service as role_permissions

PERM_APPLY = "education:offboarding:apply"
PAGE_PERMISSIONS = ("education:offboarding:view", PERM_APPLY)


async def setup_tenant(session, ctx):
    """可重复维护基础配置；不修改学校角色授权。"""
    actor_id = getattr(ctx, "admin_user_id", None)
    await retire_catalog_entry(session, "standard", "edu_offboarding_application", "/pages/offboarding-application/index", actor_id=actor_id)


async def initialize_default_grants(session, ctx):
    """仅首次开通或显式恢复时初始化默认授权。"""
    actor_id = getattr(ctx, "admin_user_id", None)
    await role_permissions.ensure_default_grants(session, {PERM_APPLY: {"teacher", "homeroom_teacher"}}, actor_id=actor_id)
    await role_menus.reconcile_permission_grants(session, {
        "EduTeacherOffboarding": PAGE_PERMISSIONS,
        "EduTeacherOffboardingProcess": PAGE_PERMISSIONS,
    }, actor_id=actor_id)
