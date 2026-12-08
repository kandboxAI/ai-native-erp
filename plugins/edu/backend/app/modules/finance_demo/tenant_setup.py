"""补齐既有财务角色的默认授权，保留客户已有范围配置。"""
from app.modules.role_permission.service import service
from .catalog import PERMISSIONS

async def setup_tenant(session, ctx):
    """可重复维护基础配置；不修改学校角色授权。"""
    from app.modules.workflow.tenant_setup import setup_tenant as setup_workflow
    await setup_workflow(session, ctx, only={'finance_demo'})
    from app.modules.miniapp_menu.service import ensure_catalog_entries
    from .catalog import MINIAPP_MENUS
    await ensure_catalog_entries(session, MINIAPP_MENUS)


async def initialize_default_grants(session, ctx):
    """仅首次开通或显式恢复时初始化默认授权。"""
    await service.ensure_default_grants(session,
        {p.key:{'finance'} for p in PERMISSIONS if p.key.startswith('finance_demo:')}, actor_id=ctx.admin_user_id)
    staff = {'teacher', 'homeroom_teacher', 'academic_office', 'student_affairs', 'finance', 'logistics',
             'admissions_office', 'admissions_teacher', 'league_committee', 'gate_guard', 'principal'}
    defaults = {
        'finance_reimbursement:list': staff | {'finance_leader', 'related_leader'},
        'finance_reimbursement:create': staff,
        'finance_reimbursement:view_all': {'finance', 'finance_leader'},
        'finance_reimbursement:review': {'finance'},
        'finance_reimbursement:pay': {'finance'},
        'finance_reimbursement:final_review': {'finance_leader'},
        'finance_reimbursement:leader_review': {'related_leader'},
        'workflow_task:list': {'finance', 'finance_leader', 'related_leader'},
        'workflow_task:detail': {'finance', 'finance_leader', 'related_leader'},
        'workflow_task:complete': {'finance', 'finance_leader', 'related_leader'},
    }
    await service.ensure_default_grants(session, defaults, actor_id=ctx.admin_user_id)
    from app.modules.role_menu.service import service as menus
    await menus.grant_for_permission(session, 'FinExpenseClaim', 'finance_reimbursement:list')
    await menus.reconcile_permission_grants(session, {'FinExpenseClaim': ('finance_reimbursement:list',)}, actor_id=ctx.admin_user_id)
    from app.modules.miniapp_menu.service import ensure_catalog_entries
    from app.modules.role_miniapp_menu.service import grant_for_permission
    from .catalog import MINIAPP_MENUS
    for menu in await ensure_catalog_entries(session, MINIAPP_MENUS):
        await grant_for_permission(session, menu.id, 'finance_reimbursement:list')
