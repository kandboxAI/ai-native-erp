"""只补齐招生老师权限与菜单绑定，不加载演示人员。"""
from .setup_repository import setup_catalog


async def setup_tenant(session, ctx):
    """可重复维护基础配置；仅补齐新增权限的默认授权，不覆盖客户配置。"""
    await setup_catalog(session)
    from app.modules.role_permission.service import service as role_permissions
    await role_permissions.ensure_default_grants(session, {
        "admission_settlement:manage_all": {"admissions_office"},
        "admission_settlement:register": {"admissions_office"},
    }, actor_id=getattr(ctx, "admin_user_id", None))
    from .catalog import MANAGE_TEACHERS, MANAGE_WORK_LOGS, MINIAPP_MENUS
    from app.modules.miniapp_menu.service import ensure_catalog_entries
    from app.modules.role_miniapp_menu.service import grant_for_permission
    from app.modules.role_permission.service import service as role_permissions
    from app.modules.dictionary.service import ensure_builtin_definitions
    await ensure_builtin_definitions(session, [
        ("edu_adm_residence_type", "招生意向住宿类型", [("boarding", "寄宿"), ("day", "走读")]),
        ("edu_adm_category", "招生类别", [("unified", "统招生"), ("independent", "单招生")]),
    ])
    await ensure_catalog_entries(session, MINIAPP_MENUS, previous_names={"admission_campaign": "招生简章"})


async def initialize_default_grants(session, ctx):
    """仅首次开通或显式恢复时初始化默认授权。"""
    from .setup_repository import initialize_default_grants as initialize_catalog_grants
    await initialize_catalog_grants(session)
    from .catalog import MANAGE_TEACHERS, MANAGE_WORK_LOGS, MINIAPP_MENUS
    from app.modules.miniapp_menu.service import ensure_catalog_entries
    from app.modules.role_miniapp_menu.service import grant_for_permission
    from app.modules.role_permission.service import service as role_permissions
    await role_permissions.ensure_default_grants(session, {
        MANAGE_TEACHERS: {"admissions_office"}, MANAGE_WORK_LOGS: {"admissions_office"},
    }, actor_id=getattr(ctx, "admin_user_id", None))
    for menu in await ensure_catalog_entries(session, MINIAPP_MENUS, previous_names={"admission_campaign": "招生简章"}):
        await grant_for_permission(session, menu.id, f"{menu.menu_key}:list")
