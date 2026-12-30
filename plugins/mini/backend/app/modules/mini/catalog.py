from app.framework.catalog import MenuDef, MiniappMenuDef, PermissionDef

PERMISSIONS = [PermissionDef("mini:reimbursement:self", "员工提交本人报销", "mini"), PermissionDef("mini:access", "访问经营", "mini", previous_names=("访问快盒",))]
PERMISSIONS.append(PermissionDef("mini:bank:archive", "核验及下载银行流水原件", "mini"))
MENUS = [
    MenuDef(key="MiniDailyReport", name="日报", menu_type_code="menu", parent_key="MiniProjectManagement", path="/mini/daily-report", component="mini/daily-report", permission_key="mini:access", icon="ri:file-text-line", sort_no=5, default_permissions_any=("mini:daily_report:self",), flex_form={"route": {"meta": {"permissions": ["mini:access", "mini:daily_report:self"]}}}),
    MenuDef(key="MiniSocial", name="社保", menu_type_code="directory", parent_key="MiniRoot", path="/mini/social", permission_key="mini:access", icon="ri:shield-check-line", sort_no=5),
    MenuDef(key="MiniWages", name="工资", menu_type_code="directory", parent_key="MiniRoot", path="/mini/wages", permission_key="mini:access", icon="ri:money-cny-circle-line", sort_no=6),
    MenuDef(key="MiniSocialBasis", name="缴费基数", menu_type_code="menu", parent_key="MiniSocial", path="/mini/social-bases", component="mini/social-bases", permission_key="mini:access", icon="ri:shield-user-line", sort_no=1, previous_parent_keys=("MiniRoot",)),
    MenuDef(key="MiniRoot", name="经营", menu_type_code="directory", path="/mini", icon="ri:apps-2-line", permission_key="mini:access", sort_no=80, previous_names=("快盒",)),
    MenuDef(key="MiniHome", name="工作台", menu_type_code="menu", parent_key="MiniRoot", path="/mini/home", component="mini/index", permission_key="mini:access", icon="ri:dashboard-line", sort_no=1),
    MenuDef(key="MiniEmployee", name="内部员工", previous_names=("员工",), menu_type_code="menu", parent_key="MiniRoot", path="/mini/employee", component="mini/employee", permission_key="mini:access", icon="ri:user-line", sort_no=2),
    MenuDef(key="MiniOutsourced", name="外包项目人员", menu_type_code="menu", parent_key="MiniRoot", path="/mini/outsourced", component="mini/outsourced", permission_key="mini:access", icon="ri:team-line", sort_no=3, previous_sort_nos=(2,)),
    MenuDef(key="MiniAttendance", name="考勤", menu_type_code="menu", parent_key="MiniWages", path="/mini/attendance", component="mini/attendance", permission_key="mini:access", icon="ri:calendar-check-line", sort_no=2, previous_parent_keys=("MiniRoot",)),
    MenuDef(key="MiniSalary", name="定薪", menu_type_code="menu", parent_key="MiniWages", path="/mini/salary", component="mini/salary", permission_key="mini:access", icon="ri:money-cny-circle-line", sort_no=1, previous_parent_keys=("MiniRoot",)),
    MenuDef(key="MiniPayroll", name="工资核算", menu_type_code="menu", parent_key="MiniWages", path="/mini/payroll", component="mini/payroll", permission_key="mini:access", icon="ri:file-list-3-line", sort_no=3, previous_parent_keys=("MiniRoot",), default_permissions_any=("mini:reimbursement:self",)),
    MenuDef(key="MiniProjectManagement", name="项目管理", menu_type_code="directory", path="/mini/project-management", permission_key="mini:access", icon="ri:briefcase-line", sort_no=81, default_permissions_any=("mini:daily_report:self", "mini:task:self"), flex_form={"route": {"meta": {"permissions": ["mini:access", "mini:daily_report:self", "mini:task:self"]}}}),
    MenuDef(key="MiniProject", name="项目中心", previous_names=("项目",), menu_type_code="menu", parent_key="MiniProjectManagement", path="/mini/project", component="mini/project", permission_key="mini:access", icon="ri:briefcase-line", sort_no=1, previous_parent_keys=("MiniRoot", None), previous_sort_nos=(4, 6, 81), display_parent_from_catalog=True, default_permissions_any=("mini:task:self",), flex_form={"route": {"meta": {"permissions": ["mini:access", "mini:task:self"]}}}),
    MenuDef(key="MiniProjectSpace", name="项目空间", menu_type_code="menu", parent_key="MiniProjectManagement",
            path="/mini/project/:project_id/space", component="mini/task", permission_key="mini:access",
            is_visible=False, sort_no=6, default_permissions_any=("mini:task:self",), flex_form={"route": {"meta": {"activePath": "/mini/project", "permissions": ["mini:access", "mini:task:self"]}}}),
    MenuDef(key="MiniTask", name="我的任务", previous_names=("任务",), menu_type_code="menu", parent_key="MiniProjectManagement", path="/mini/task", component="mini/task", permission_key="mini:access", icon="ri:task-line", sort_no=2, default_permissions_any=("mini:task:self",), flex_form={"route": {"meta": {"permissions": ["mini:access", "mini:task:self"]}}}),
    MenuDef(key="MiniTaskCreate", name="新建任务", menu_type_code="menu", parent_key="MiniProjectManagement", path="/mini/task/create", component="mini/task-form", permission_key="mini:access", is_visible=False, sort_no=3, flex_form={"route": {"meta": {"activePath": "/mini/task", "permissions": ["mini:access"]}}}),
    MenuDef(key="MiniTaskEdit", name="编辑任务", menu_type_code="menu", parent_key="MiniProjectManagement", path="/mini/task/:project_id/:task_id/edit", component="mini/task-form", permission_key="mini:access", is_visible=False, sort_no=4, flex_form={"route": {"meta": {"activePath": "/mini/task", "permissions": ["mini:access"]}}}),
    MenuDef(key="MiniFunds", name="资金", menu_type_code="directory", parent_key="MiniRoot", path="/mini/funds", permission_key="mini:access", icon="ri:bank-card-line", sort_no=7),
    MenuDef(key="MiniCash", name="收支流水", menu_type_code="menu", parent_key="MiniFunds", path="/mini/cash", component="mini/cash", permission_key="mini:access", icon="ri:exchange-funds-line", sort_no=1, previous_parent_keys=("MiniRoot",), previous_names=("资金",), previous_icons=("ri:bank-card-line",), previous_sort_nos=(7,)),
    MenuDef(key="MiniCashAccounts", name="资金账户", menu_type_code="menu", parent_key="MiniFunds", path="/mini/funds/accounts", component="mini/cash-accounts", permission_key="mini:access", icon="ri:bank-card-line", sort_no=2),
    MenuDef(key="MiniCashBalances", name="余额核对", menu_type_code="menu", parent_key="MiniFunds", path="/mini/funds/balances", component="mini/cash-balances", permission_key="mini:access", icon="ri:scales-3-line", sort_no=3),
    MenuDef(key="MiniCashDebts", name="借款与欠款", menu_type_code="menu", parent_key="MiniFunds", path="/mini/funds/debts", component="mini/cash-debts", permission_key="mini:access", icon="ri:hand-coin-line", sort_no=4),
    MenuDef(key="MiniCashClaims", name="费用报销", menu_type_code="menu", parent_key="MiniFunds", path="/mini/funds/claims", component="mini/cash-claims", permission_key="mini:access", icon="ri:receipt-line", sort_no=5, default_permissions_any=("mini:reimbursement:self",)),
    MenuDef(key="MiniCashCosts", name="固定成本", menu_type_code="menu", parent_key="MiniFunds", path="/mini/funds/costs", component="mini/cash-costs", permission_key="mini:access", icon="ri:calendar-check-line", sort_no=6),
    MenuDef(key="MiniSetting", name="社保与计薪参数", menu_type_code="menu", parent_key="MiniSocial", path="/mini/setting", component="mini/setting", permission_key="mini:access", icon="ri:settings-3-line", sort_no=2, previous_parent_keys=("MiniRoot",)),
]
MINIAPP_MENUS = [MiniappMenuDef(portal_code="standard", menu_key="mini_entry", menu_name="经营", path="/pages/mini/index", group_key="applications", group_name="业务应用")]
PERMISSIONS.append(PermissionDef("mini:daily_report:self", "员工汇报本人日报", "mini"))
PERMISSIONS.append(PermissionDef("mini:task:self", "员工查看本人参与项目的任务", "mini"))
PERMISSIONS.append(PermissionDef("mini:project:finance:view", "查看项目费用与成本", "mini"))
MINIAPP_MENU_PREVIOUS_NAMES = {"mini_entry": ("快盒",)}
