from app.framework.catalog import MenuDef, PermissionDef

PERMISSIONS = [
    PermissionDef("pur:statement:profile", "对账抬头及银行资料查看与导出（机密）", "pur"),
    PermissionDef("pur:order:list", "查看采购、供应商对账和交期跟踪", "pur"),
    PermissionDef("pur:order:manage", "下料、采购下单、收货和供应商对账管理", "pur"),
    PermissionDef("pur:order:inspect", "采购来料检验与处置", "pur"),
]
MENUS = [
    MenuDef("PurRoot", "采购管理", "directory", path="/pur", icon="ri:shopping-cart-2-line", sort_no=4),
    MenuDef("PurStatement", "供应商对账", "menu", "PurRoot", "/pur/statements", "pur/statement/index", "ri:bill-line", "pur:order:list", 5),
    MenuDef("PurBuyer", "对账抬头管理", "menu", "PurRoot", "/pur/buyers", "pur/statement/Buyer", "ri:building-2-line", "pur:statement:profile", 7),
    MenuDef("PurTracking", "交期跟踪", "menu", "PurRoot", "/pur/tracking", "pur/tracking/index", "ri:calendar-check-line", "pur:order:list", 6),
    MenuDef("PurCutting", "材料下料", "menu", "PurRoot", "/pur/cutting", "pur/index", "ri:scissors-cut-line", "pur:order:list", 1),
    MenuDef("PurOrders", "采购订单", "menu", "PurRoot", "/pur/orders", "pur/order/index", "ri:file-list-3-line", "pur:order:list", 2),
]
MINIAPP_MENUS = []
