from app.framework.catalog import PermissionDef
PERMISSIONS = [PermissionDef("holiday_homework:" + action, label + "假期作业", "student_affairs") for action, label in (
    ("list", "查询"), ("detail", "查看上传记录及照片"), ("create", "布置"), ("update", "修改"), ("submit", "代上传"))]
