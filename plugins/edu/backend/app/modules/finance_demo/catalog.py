"""独立财务演示台账权限；菜单仍归 EDU 导航目录。"""
from app.framework.catalog import PermissionDef, MiniappMenuDef
from .specs import SPECS

PERMISSIONS = [PermissionDef(f"finance_demo:{key}", f"财务演示台账{label}", "education")
    for key,label in [("list","查询"),("detail","详情"),("create","新增"),("update","修改"),("delete","删除"),("export","导出")]]

PERMISSIONS += [PermissionDef(f'finance_reimbursement:{key}', label, 'education') for key, label in [
    ('list', '查看本人报销及授权报销'), ('create', '填报报销申请'), ('view_all', '查看范围内报销'),
    ('review', '报销财务初审'), ('final_review', '报销财务领导复审'), ('leader_review', '报销相关领导审批'), ('pay', '报销付款登记'),
]]

MINIAPP_MENUS = [MiniappMenuDef('standard', 'finance_reimbursement', '费用报销',
    path='/pages/reimbursement/index', group_key='finance', group_name='财务管理', sort_no=10,
    permission_key='finance_reimbursement:list')]
