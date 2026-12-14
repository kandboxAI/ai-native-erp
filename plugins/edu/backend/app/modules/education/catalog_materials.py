"""教材档案权限；库存及申领统一使用 L2 inv 权限，旧动作标识保留历史引用。"""

from app.framework.catalog import PermissionDef

PERM_VIEW = "education:materials:view"
PERM_MANAGE = "education:materials:manage"
PERM_REQUEST = "education:materials:request"
PERM_APPROVE = "education:materials:approve"
PERM_ISSUE = "education:materials:issue"
PERM_EXPORT = "education:materials:export"

PERMISSIONS: list[PermissionDef] = [
    PermissionDef(PERM_VIEW, "查看教材档案", "education"),
    PermissionDef(PERM_MANAGE, "维护教材档案", "education"),
    PermissionDef(PERM_REQUEST, "旧教材申领权限（入口已统一）", "education"),
    PermissionDef(PERM_APPROVE, "旧教材审核权限（入口已统一）", "education"),
    PermissionDef(PERM_ISSUE, "旧教材发放权限（入口已统一）", "education"),
    PermissionDef(PERM_EXPORT, "导出教材档案", "education"),
]

MENUS: list = []

__all__ = [
    "PERMISSIONS",
    "MENUS",
    "PERM_VIEW",
    "PERM_MANAGE",
    "PERM_REQUEST",
    "PERM_APPROVE",
    "PERM_ISSUE",
    "PERM_EXPORT",
]
