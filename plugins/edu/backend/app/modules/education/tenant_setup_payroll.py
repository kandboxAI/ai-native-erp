"""月度工资导入默认授权：财务管理，个人工资条按本人查询。"""
from app.modules.role_permission.service import service as role_permissions
from app.modules.role.service import ensure_business_role
from app.modules.role_menu.service import service as role_menus
from app.modules.miniapp_menu.service import ensure_catalog_entries
from app.modules.role_miniapp_menu.service import grant_for_permission
from app.modules.dictionary.service import ensure_builtin_definitions
from .payslip_excel import TYPES
MINE = 'education:payroll:mine'
VIEW = 'education:payroll:view'
DEFAULTS = {VIEW: {'finance', 'principal'}, 'education:payroll:calculate': {'finance'}, 'education:payroll:review': {'finance'}, MINE: {'teacher', 'homeroom_teacher', 'finance', 'principal', 'academic_office', 'logistics', 'student_affairs', 'admission'}}

async def setup_tenant(session, ctx):
    """可重复维护基础配置；不修改学校角色授权。"""
    actor = getattr(ctx, 'admin_user_id', None)
    await ensure_builtin_definitions(session, [
        ('hr_payroll_import_status', '工资表发布状态', [('draft', '待发布'), ('published', '已发布')]),
        ('hr_payroll_personnel_type', '工资人员类型', TYPES.items()),
        ('hr_payroll_match_status', '工资账号匹配状态', [('matched', '已匹配'), ('unmatched', '未匹配'), ('ambiguous', '同名待核对')]),
    ])
    from .mobile_catalog import MINIAPP_MENUS
    menu, = await ensure_catalog_entries(session, [next((d for d in MINIAPP_MENUS if d.menu_key == 'edu_my_payslips'))])


async def initialize_default_grants(session, ctx):
    """仅首次开通或显式恢复时初始化默认授权。"""
    actor = getattr(ctx, 'admin_user_id', None)
    await role_permissions.ensure_default_grants(session, DEFAULTS, actor_id=actor)
    await ensure_business_role(session, role_no='payroll_recipient', role_name='工资条接收人', permission_keys=[MINE], actor_id=actor)
    await role_menus.grant_for_permission(session, 'FinMyPayslips', MINE, actor_id=actor)
    for menu_key in ('FinSalaryCalc', 'FinTeacherWorkload'):
        await role_menus.grant_for_permission(session, menu_key, VIEW, actor_id=actor, role_nos=DEFAULTS[VIEW])
    from .mobile_catalog import MINIAPP_MENUS
    menu, = await ensure_catalog_entries(session, [next((d for d in MINIAPP_MENUS if d.menu_key == 'edu_my_payslips'))])
    await grant_for_permission(session, menu.id, MINE)
