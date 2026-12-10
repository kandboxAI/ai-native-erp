from app.framework.catalog import PermissionDef

PERMISSIONS = [PermissionDef(f"anonymous_report:{action}", f"{label}匿名上报", "student_affairs") for action, label in (
    ("list", "查询"), ("detail", "查看"), ("process", "处理"), ("identity", "查看上报人身份："),
)]

PERMISSIONS.append(PermissionDef('anonymous_report:submit', '提交本人匿名上报', 'student_affairs'))
