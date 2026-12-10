from app.framework.catalog import PermissionDef

PERMISSIONS = [PermissionDef(f"class_log:{action}", f"{name}班务日志", "student_affairs") for action, name in (
    ("list", "查询"), ("detail", "查看"), ("create", "新增"), ("update", "修改"),
    ("delete", "删除"), ("publish", "发布或撤回家长可见"))]

PERMISSIONS.append(PermissionDef('class_log:parent', '查看关联子女家校动态', 'student_affairs'))
PERMISSIONS.append(PermissionDef("class_log:league_interview", "查看和办理团委谈心谈话", "student_affairs"))
