"""EDU 组合的仓储导航；inv 独立部署仍使用自己的默认目录。"""

from app.framework.catalog import MenuPlacementDef


WAREHOUSE_PAGES = (
    "InventoryProducts", "InventoryProductCategories", "InventoryWarehouses",
    "InventorySuppliers", "InventorySupplierCategories",
    "InventoryStockSummary", "InventoryStockBalances", "InventoryStockMovements",
    "InventoryInbound", "InventoryOutbound", "InventoryTransfer",
    "InventoryBorrow", "InventoryDamage", "LogisticsWarehouseRequisitionApply",
    "LogisticsWarehouseRequisitions", "InventoryStockSettings", "LogisticsWarehouseStockAlerts",
)

WAREHOUSE_PLACEMENTS = [
    MenuPlacementDef(key, "LogisticsWarehouse", index * 10)
    for index, key in enumerate(WAREHOUSE_PAGES, 1)
    if key.startswith("Inventory")
] + [
    MenuPlacementDef("InventoryInboundForm", "LogisticsWarehouse", 101),
    MenuPlacementDef("InventoryOutboundForm", "LogisticsWarehouse", 111),
]

# 保留旧地址、菜单标识和授权。主入口也已授权时折叠重复导航；
# 仅获旧入口授权的用户仍可在仓储分组内访问，不自动扩大菜单或接口授权。
LEGACY_WAREHOUSE_PAGES = {
    "LogisticsWarehouseMaterials": "InventoryProducts",
    "LogisticsMaterialCategories": "InventoryProductCategories",
    "LogisticsWarehouses": "InventoryWarehouses",
    "LogisticsSuppliers": "InventorySuppliers",
    "LogisticsSupplierCategories": "InventorySupplierCategories",
    "LogisticsWarehouseLedger": "InventoryStockSummary",
    "LogisticsStockBalances": "InventoryStockBalances",
    "LogisticsStockTransactions": "InventoryStockMovements",
    "LogisticsWarehouseInbound": "InventoryInbound",
    "LogisticsWarehouseTransfer": "InventoryTransfer",
    "LogisticsWarehouseStockSettings": "InventoryStockSettings",
    "AssetConsumableRequisitions": "LogisticsWarehouseRequisitions",
}

WAREHOUSE_SORTS = {key: index * 10 for index, key in enumerate(WAREHOUSE_PAGES, 1)}
WAREHOUSE_SORTS.update({key: WAREHOUSE_SORTS[owner] + 1 for key, owner in LEGACY_WAREHOUSE_PAGES.items()})
