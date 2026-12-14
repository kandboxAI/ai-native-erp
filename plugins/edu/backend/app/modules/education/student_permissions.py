"""学生事务的独立权限；学生基础档案继续使用 student:*。"""
from app.framework.catalog import PermissionDef
from app.auth.scope_filters import accessible_org_ids, has_all_organization_access, resolve_effective_data_scope

MANAGE_IDENTITY = "student:identity:manage"


def can_manage_student_identity(user, org_id):
    return (
        MANAGE_IDENTITY in user.permissions
        and resolve_effective_data_scope(user, MANAGE_IDENTITY) in {"all", "organization"}
        and (has_all_organization_access(user, MANAGE_IDENTITY) or org_id in accessible_org_ids(user))
    )

GROUPS = {
    "guardian": ("监护人资料", [("list", "查询"), ("detail", "查看"), ("create", "新增"), ("update", "修改"), ("delete", "删除"), ("import", "导入")]),
    "student_guardian": ("学生监护关联", [("list", "查询"), ("detail", "查看"), ("create", "建立"), ("update", "修改"), ("delete", "解除")]),
    "registration_change": ("学籍变更", [("list", "查询"), ("detail", "查看"), ("create", "发起"), ("update", "修改"), ("cancel", "撤回"), ("execute", "办理生效")]),
    "phone": ("手机收发", [("list", "查询批次和班级二维码"), ("detail", "查看批次详情"), ("submit", "本人上交及查看本人记录")]),
}
PERMISSIONS = [PermissionDef(f"{prefix}:{action}", f"{label}{name}", "student_affairs")
               for prefix, (name, actions) in GROUPS.items() for action, label in actions]
