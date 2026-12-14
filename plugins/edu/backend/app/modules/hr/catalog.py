"""人事配置：员工雇佣与有效岗位任职。"""

from app.framework.catalog import PermissionDef

PERMISSIONS = [
    PermissionDef("hr_employee:list", "查询员工与任职", "hr"),
    PermissionDef("hr_employee:create", "建立员工雇佣记录", "hr"),
    PermissionDef("hr_position_assignment:list", "查询岗位任职", "hr"),
    PermissionDef("hr_position_assignment:create", "分配岗位任职", "hr"),
    PermissionDef("hr_position_assignment:update", "结束岗位任职", "hr"),
]
RETIRED_MENU_KEYS = ["HrAssignments"]
