from app.framework.catalog import MenuDef, MiniappMenuDef, PermissionDef, crud_permissions

MODULE = "canteen"

PERMISSIONS = [
    PermissionDef("canteen_plate_count:list", "查看食堂点盘与就餐人次", MODULE),
    PermissionDef("canteen_plate_count:update", "填报和修改当日食堂盘子总数", MODULE),
    PermissionDef("canteen_plate_count:export", "导出每日食堂点盘数量", MODULE),
    *crud_permissions("canteen_ingredient", "食材营养档案", MODULE, actions=("list", "create", "update", "delete", "export")),
    *crud_permissions("canteen_recipe", "菜谱配方", MODULE),
    *crud_permissions("canteen_plan", "菜谱采购计划", MODULE, actions=("list", "detail", "create", "update", "delete", "export", "import")),
    PermissionDef("canteen_plan:confirm", "确认或撤回菜谱采购计划", MODULE),
    PermissionDef("canteen_plan:cancel", "取消执行中的菜谱采购计划", MODULE),
    PermissionDef("canteen_plan:create_inbound", "由菜谱采购计划生成入库单", MODULE),
    *crud_permissions("canteen_ledger", "食堂电子台账", MODULE, actions=("list", "update", "export")),
]

MENUS = [
    MenuDef(
        key="CanteenPlateCountReport", name="食堂点盘统计", menu_type_code="menu",
        parent_key="LogisticsCanteen", path="/logistics/canteen/plate-count",
        component="logistics/canteen/plate-count", icon="ri:restaurant-line",
        permission_key="canteen_plate_count:list", sort_no=65,
        flex_form={"route": {"meta": {"permissions": ["canteen_plate_count:list"]}}},
    ),
]

MINIAPP_MENUS = [
    MiniappMenuDef(
        portal_code="standard", menu_key="canteen_plate_count", menu_name="食堂点盘",
        path="/pages/canteen-plate-count/index", group_key="logistics", group_name="后勤管理",
        permission_key="canteen_plate_count:list", sort_no=26,
    ),
]
