"""独立台账权限与菜单默认授权。"""
from app.modules.role_permission.service import service as permissions
from app.modules.role_menu.service import service as menus
from .fee_ledger_service import VIEW, MANAGE

async def setup_tenant(session, ctx):
    """可重复维护基础配置；不修改学校角色授权。"""
    from app.modules.dictionary.service import ensure_builtin_definitions
    await ensure_builtin_definitions(session,[("edu_fee_ledger_record_status","独立学费台账单据状态",[("active","有效"),("voided","已撤回")])])
    actor = getattr(ctx, 'admin_user_id', None)
    from app.modules.menu.public import hide_legacy_entry
    from app.framework.catalog import collect_catalog
    for menu in collect_catalog().menus:
        if menu.parent_key == 'EducationFee' and not menu.is_visible and menu.path:
            await hide_legacy_entry(session,menu_key=menu.key,expected_path=menu.path,user_id=actor)
    from app.modules.menu.public import restore_declared_entry
    from .navigation_catalog import FEE_SCHEME_MENU_KEYS
    for menu in collect_catalog().menus:
        if menu.key in FEE_SCHEME_MENU_KEYS:
            await restore_declared_entry(session,menu_key=menu.key,expected_path=menu.path,user_id=actor)


async def initialize_default_grants(session, ctx):
    """仅首次开通或显式恢复时初始化默认授权。"""
    actor = getattr(ctx, 'admin_user_id', None)
    await permissions.ensure_default_grants(session, {VIEW: {'finance'}, MANAGE: {'finance'}}, actor_id=actor)
    for key in ('EduFeeLedgerBills', 'EduFeeLedgerReceipts', 'EduFeeLedgerOverview', 'EduFeeLedgerStatistics'):
        await menus.grant_for_permission(session, key, VIEW, actor_id=actor)

    from app.framework.catalog import collect_catalog
    from .navigation_catalog import FEE_SCHEME_MENU_KEYS
    for menu in collect_catalog().menus:
        if menu.key in FEE_SCHEME_MENU_KEYS and menu.permission_key:
            await menus.grant_for_permission(session,menu.key,menu.permission_key,actor_id=actor)
