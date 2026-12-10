from app.framework.catalog import PermissionDef

PERMISSIONS = [PermissionDef(f"safety_incident:{action}", f"{label}安全事件", "student_affairs") for action, label in (
    ("list", "查询"), ("detail", "查看"), ("create", "登记"),
    ("process", "处理"), ("accept", "验收"),
)]

PERMISSIONS += [
    PermissionDef(item.key.replace("safety_incident:", "student_hazard:"), item.name.replace("安全事件", "隐患上报"), "student_safety")
    for item in PERMISSIONS
]
