"""设备报修权限与管理端/小程序菜单。"""

from app.framework.catalog import MiniappMenuDef, PermissionDef

RETIRED_MENU_KEYS = ("RepairOrderTodoDetail",)

PERMISSIONS = [
    PermissionDef("repair_order:create", "提交并查看本人设备报修", "ticket"),
    PermissionDef("repair_order:accept", "验收本人设备报修", "ticket"),
    PermissionDef("repair_order:list", "查询维修工单台账", "ticket"),
    PermissionDef("repair_order:detail", "查看维修工单详情", "ticket"),
    PermissionDef("repair_order:handle", "处理维修工单", "ticket"),
    PermissionDef("repair_order:export", "导出维修工单台账", "ticket"),
]

MINIAPP_MENUS = [
    MiniappMenuDef(
        "standard",
        "edu_repair",
        "我的报修",
        path="/pages/repair/index",
        group_key="public_service",
        group_name="公共服务",
        previous_groups=(("logistics", "后勤管理"), ("logistics", "后勤科"), ("logistics", "后勤服务")),
        sort_no=10,
        permission_key="repair_order:create",
    ),
    MiniappMenuDef(
        "standard",
        "repair_order_handle",
        "报修处理",
        path="/pages/repair-handle/index",
        group_key="logistics",
        group_name="后勤管理",
        previous_groups=(("logistics", "后勤科"), ("logistics", "后勤服务")),
        sort_no=11,
        permission_key="repair_order:handle",
    ),
]
