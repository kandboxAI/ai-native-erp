"""EDU 以既有授权页面承接库存和维修待办，不反向写入公共模块。"""
from app.modules.todo.targets import TodoWebTarget

TODO_WEB_TARGETS = [
    TodoWebTarget("inventory_requisition.approval", key,
        ("inventory_requisition:approve", "inventory_requisition:list"))
    for key in ("LogisticsWarehouseRequisitions", "AssetConsumableRequisitions")
] + [
    TodoWebTarget("inventory_requisition.review", "LogisticsWarehouseRequisitions", ("inventory_requisition:review",)),
    TodoWebTarget("education.lesson_resource_confirm", "EduLessonResources",
        ("education:lab:confirm", "education:schedule:view")),
    TodoWebTarget("inventory_requisition.receipt", "LogisticsWarehouseRequisitionApply", ("inventory_requisition:create",)),
    TodoWebTarget("repair_order.handling", "RepairOrderManagement",
        ("repair_order:handle", "repair_order:list", "repair_order:detail")),
    TodoWebTarget("repair_order.acceptance", "RepairOrderManagement",
        ("repair_order:accept", "repair_order:list", "repair_order:detail")),
    TodoWebTarget("repair_order.acceptance", "EduLabRepairOrders",
        ("repair_order:accept", "education:lab:view"), query_param="order_id"),
]
