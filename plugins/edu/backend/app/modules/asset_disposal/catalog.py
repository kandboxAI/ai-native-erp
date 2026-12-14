from app.framework.catalog import PermissionDef

PERMISSIONS = [
    PermissionDef("asset_disposal:list", "查询设备报废处置台账", "facility"),
    PermissionDef("asset_disposal:detail", "查看设备报废处置详情", "facility"),
    PermissionDef("asset_disposal:create", "登记设备报废处置", "facility"),
    PermissionDef("asset_disposal:update", "修改待处置设备", "facility"),
    PermissionDef("asset_disposal:complete", "完成设备报废处置", "facility"),
    PermissionDef("asset_disposal:void", "作废设备报废处置", "facility"),
]
