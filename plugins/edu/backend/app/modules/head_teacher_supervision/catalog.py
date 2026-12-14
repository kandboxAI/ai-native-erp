"""班主任监督权限目录（字典 sys_module：student_affairs）。"""

from app.framework.catalog import PermissionDef


PERMISSIONS = [
    PermissionDef(
        "head_teacher_supervision:view",
        "查看班主任监督",
        "student_affairs",
    ),
    PermissionDef(
        "head_teacher_supervision:configure",
        "配置摄像头对接",
        "student_affairs",
    ),
]
