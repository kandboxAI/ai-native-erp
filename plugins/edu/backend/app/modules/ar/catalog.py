"""应收与计费（L2 ``ar``）的权限目录。

说明：
- ``module_code`` 用字典 ``sys_module`` 的 ``('ar', '应收计费')``；代码只按权限键判断，不看角色。
- 后台页面为前端静态路由（``web/src/router/modules/finance.ts``），按 ``meta.permissions`` 控制可见，
  这里不再声明菜单（与 ``education/catalog_evaluation.py`` 的约定一致）。
- 权限粒度：每个资源分 ``list``（查询/看板）与 ``manage``（新增/修改/作废等写操作）。
  金额变动一律走 ``manage``；只读统计走 ``list``。
"""

from app.framework.catalog import PermissionDef, crud_permissions

PERMISSIONS: list[PermissionDef] = [
    *crud_permissions("ar_account", "收费账户", "ar", actions=("list", "manage")),
    *crud_permissions("ar_fee_item", "收费项目", "ar", actions=("list", "manage")),
    *crud_permissions("ar_fee_standard", "收费标准", "ar", actions=("list", "manage")),
    *crud_permissions("ar_charge", "计费明细", "ar", actions=("list", "manage")),
    *crud_permissions("ar_bill", "账单", "ar", actions=("list", "manage")),
    *crud_permissions("ar_payment", "收款", "ar", actions=("list", "manage")),
    *crud_permissions("ar_refund", "退费", "ar", actions=("list", "manage")),
    *crud_permissions("ar_adjustment", "账单调整", "ar", actions=("list", "manage")),
    # 对外报表与统计
    PermissionDef("ar_report:view", "查看应收统计报表", "ar"),
    PermissionDef("ar_report:export", "导出应收统计报表", "ar"),
]

MENUS: list = []
MINIAPP_MENUS: list = []
