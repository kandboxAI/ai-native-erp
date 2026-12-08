"""学生科小程序填报、后勤科管理端查阅导出；运行时按真实权限校验。"""
from app.modules.miniapp_menu.service import ensure_catalog_entries
from app.modules.role_miniapp_menu.service import grant_for_permission
from app.modules.role_permission.service import service as role_permissions
from .catalog import MINIAPP_MENUS, PERM_CREATE, PERM_LIST, PERM_VIEW_ALL, PERM_EXPORT, PERM_DELETE

DEFAULTS = {
    PERM_CREATE: {"student_affairs"},
    PERM_LIST: {"student_affairs", "logistics"},
    PERM_VIEW_ALL: {"student_affairs", "logistics"},
    PERM_EXPORT: {"logistics"},
}
REMOVALS = {PERM_CREATE: {"logistics"}, PERM_DELETE: {"logistics"}}


async def setup_tenant(session, ctx):
    """可重复维护基础配置；不修改学校角色授权。"""
    await ensure_catalog_entries(session, MINIAPP_MENUS)


async def initialize_default_grants(session, ctx):
    """仅首次开通或显式恢复时初始化默认授权。"""
    await role_permissions.remove_grants(session, REMOVALS)
    await role_permissions.ensure_default_grants(session, DEFAULTS, actor_id=getattr(ctx, "admin_user_id", None))
    for menu in await ensure_catalog_entries(session, MINIAPP_MENUS):
        await grant_for_permission(session, menu.id, PERM_CREATE, remove_unmatched=True)
