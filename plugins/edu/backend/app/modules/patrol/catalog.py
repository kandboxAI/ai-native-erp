from app.framework.catalog import PermissionDef
from app.modules.patrol.elevator_spec import PERM_BACKFILL, PERM_EXPORT
from app.modules.patrol.elevator_cycle_spec import (
    PERM_HAZARD_LIST, PERM_HAZARD_CREATE,
)

PERMISSIONS = [
    PermissionDef("patrol_point:list", "查询巡查配置", "facility"),
    PermissionDef("patrol_point:create", "添加巡查位置", "facility"),
    PermissionDef("patrol_point:update", "修改巡查配置", "facility"),
    PermissionDef("patrol_point:delete", "移除巡查配置", "facility"),
    PermissionDef("patrol_record:list", "查询巡查记录", "facility"),
    PermissionDef("patrol_record:detail", "查看巡查记录", "facility"),
    PermissionDef("patrol_record:create", "现场巡查打卡", "facility"),
    PermissionDef("patrol_record:mine", "查看本人巡查记录", "facility"),
    PermissionDef("patrol_record:delete", "删除巡查记录", "facility"),
]

PERMISSIONS += [
    PermissionDef(f"student_{item.key}", f"学生科 · {item.name}", "student_safety")
    for item in PERMISSIONS
]

MENUS: list = []

PERMISSIONS += [
    PermissionDef(PERM_EXPORT, "导出电梯安全检查记录本", "facility"),
    PermissionDef(PERM_BACKFILL, "补录电梯巡查记录", "facility"),
    PermissionDef(PERM_HAZARD_LIST, "查询电梯隐患台账", "facility"),
    PermissionDef(PERM_HAZARD_CREATE, "登记及关联电梯隐患", "facility"),
]

