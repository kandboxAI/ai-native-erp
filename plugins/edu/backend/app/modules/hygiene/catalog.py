from app.framework.catalog import PermissionDef

PERMISSIONS = [PermissionDef(f"hygiene:{action}", label, "student_affairs") for action, label in (
    ("list", "查询公共区卫生"), ("detail", "查看公共区卫生"), ("create", "补录公共区卫生"),
    ("update", "修改公共区卫生"), ("delete", "删除公共区卫生"), ("assignment", "配置班级卫生责任区域"),
)]
