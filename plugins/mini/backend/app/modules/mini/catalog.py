from app.framework.catalog import MenuDef, MiniappMenuDef, PermissionDef

PERMISSIONS = [PermissionDef("mini:reimbursement:self", "员工提交本人报销", "mini"), PermissionDef("mini:access", "访问经营", "mini", previous_names=("访问快盒",)), PermissionDef("mini:history", "查看历史薪资与来源台账", "mini", previous_names=("查看快盒历史薪资与来源台账",))]
MENUS = [
    MenuDef(key="MiniSocial", name="社保", menu_type_code="directory", parent_key="MiniRoot", path="/mini/social", permission_key="mini:access", icon="ri:shield-check-line", sort_no=5),
    MenuDef(key="MiniWages", name="工资", menu_type_code="directory", parent_key="MiniRoot", path="/mini/wages", permission_key="mini:access", icon="ri:money-cny-circle-line", sort_no=6),
    MenuDef(key="MiniSocialBasis", name="缴费基数", menu_type_code="menu", parent_key="MiniSocial", path="/mini/social-bases", component="mini/social-bases", permission_key="mini:access", icon="ri:shield-user-line", sort_no=1, previous_parent_keys=("MiniRoot",)),
    MenuDef(key="MiniSocialBills", name="社保与工资支付", menu_type_code="menu", parent_key="MiniSocial", path="/mini/funds/social", component="mini/social-bills", permission_key="mini:access", icon="ri:shield-check-line", sort_no=3, previous_parent_keys=("MiniFunds",)),
    MenuDef(key="MiniRoot", name="经营", menu_type_code="directory", path="/mini", icon="ri:apps-2-line", permission_key="mini:access", sort_no=80, previous_names=("快盒",)),
    MenuDef(key="MiniAiConnect", name="连接 AI", menu_type_code="menu", parent_key="MiniRoot", path="/mini/ai", component="mini/ai-connect", permission_key="mini:access", icon="ri:robot-2-line", sort_no=0, default_permissions_any=("mini:reimbursement:self",)),
    MenuDef(key="MiniHome", name="工作台", menu_type_code="menu", parent_key="MiniRoot", path="/mini/home", component="mini/index", permission_key="mini:access", icon="ri:dashboard-line", sort_no=1),
    MenuDef(key="MiniEmployee", name="内部员工", previous_names=("员工",), menu_type_code="menu", parent_key="MiniRoot", path="/mini/employee", component="mini/employee", permission_key="mini:access", icon="ri:user-line", sort_no=2),
    MenuDef(key="MiniOutsourced", name="外包项目人员", menu_type_code="menu", parent_key="MiniRoot", path="/mini/outsourced", component="mini/outsourced", permission_key="mini:access", icon="ri:team-line", sort_no=3, previous_sort_nos=(2,)),
    MenuDef(key="MiniAttendance", name="考勤", menu_type_code="menu", parent_key="MiniWages", path="/mini/attendance", component="mini/attendance", permission_key="mini:access", icon="ri:calendar-check-line", sort_no=2, previous_parent_keys=("MiniRoot",)),
    MenuDef(key="MiniSalary", name="定薪", menu_type_code="menu", parent_key="MiniWages", path="/mini/salary", component="mini/salary", permission_key="mini:access", icon="ri:money-cny-circle-line", sort_no=1, previous_parent_keys=("MiniRoot",)),
    MenuDef(key="MiniPayroll", name="工资核算", menu_type_code="menu", parent_key="MiniWages", path="/mini/payroll", component="mini/payroll", permission_key="mini:access", icon="ri:file-list-3-line", sort_no=3, previous_parent_keys=("MiniRoot",), default_permissions_any=("mini:reimbursement:self",)),
    MenuDef(key="MiniProject", name="项目", menu_type_code="menu", parent_key="MiniRoot", path="/mini/project", component="mini/project", permission_key="mini:access", icon="ri:briefcase-line", sort_no=4, previous_sort_nos=(6,)),
    MenuDef(key="MiniFunds", name="资金", menu_type_code="directory", parent_key="MiniRoot", path="/mini/funds", permission_key="mini:access", icon="ri:bank-card-line", sort_no=7),
    MenuDef(key="MiniCash", name="收支流水", menu_type_code="menu", parent_key="MiniFunds", path="/mini/cash", component="mini/cash", permission_key="mini:access", icon="ri:exchange-funds-line", sort_no=1, previous_parent_keys=("MiniRoot",), previous_names=("资金",), previous_icons=("ri:bank-card-line",), previous_sort_nos=(7,)),
    MenuDef(key="MiniCashAccounts", name="资金账户", menu_type_code="menu", parent_key="MiniFunds", path="/mini/funds/accounts", component="mini/cash-accounts", permission_key="mini:access", icon="ri:bank-card-line", sort_no=2),
    MenuDef(key="MiniCashBalances", name="余额核对", menu_type_code="menu", parent_key="MiniFunds", path="/mini/funds/balances", component="mini/cash-balances", permission_key="mini:access", icon="ri:scales-3-line", sort_no=3),
    MenuDef(key="MiniCashDebts", name="借款与欠款", menu_type_code="menu", parent_key="MiniFunds", path="/mini/funds/debts", component="mini/cash-debts", permission_key="mini:access", icon="ri:hand-coin-line", sort_no=4),
    MenuDef(key="MiniCashClaims", name="费用报销", menu_type_code="menu", parent_key="MiniFunds", path="/mini/funds/claims", component="mini/cash-claims", permission_key="mini:access", icon="ri:receipt-line", sort_no=5, default_permissions_any=("mini:reimbursement:self",)),
    MenuDef(key="MiniCashCosts", name="固定成本", menu_type_code="menu", parent_key="MiniFunds", path="/mini/funds/costs", component="mini/cash-costs", permission_key="mini:access", icon="ri:calendar-check-line", sort_no=6),
    MenuDef(key="MiniSetting", name="社保与计薪参数", menu_type_code="menu", parent_key="MiniSocial", path="/mini/setting", component="mini/setting", permission_key="mini:access", icon="ri:settings-3-line", sort_no=2, previous_parent_keys=("MiniRoot",)),
    MenuDef(key="MiniSource", name="历史来源台账", menu_type_code="menu", parent_key="MiniRoot", path="/mini/source", component="mini/source", permission_key="mini:history", icon="ri:file-excel-2-line", sort_no=8),
]
MINIAPP_MENUS = [MiniappMenuDef(portal_code="standard", menu_key="mini_entry", menu_name="经营", path="/pages/mini/index", group_key="applications", group_name="业务应用")]
MINIAPP_MENU_PREVIOUS_NAMES = {"mini_entry": ("快盒",)}
