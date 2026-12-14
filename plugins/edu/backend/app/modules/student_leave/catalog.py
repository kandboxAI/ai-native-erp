"""学生请假的权限与菜单（字典 sys_module：student_affairs）。

菜单“学生请假”为静态路由（web/src/router/modules/students.ts），不在此下发。
发起规则：家长为自己的孩子、班主任为本班学生发起请假；学生不能自行请假（学生角色只授 list / detail）。
数据范围建议：班主任、家长、学生的角色对 student_leave:* 配置 related（本班学生 / 自己的孩子 / 本人），
学生科可按 organization 查看和审批请假，但发起代请假仍须具有本班班主任关系。
保留 proxy_create 权限键以兼容已有授权，它不扩大可选学生范围或申请资格。
"""

from app.framework.catalog import PermissionDef

PERMISSIONS = [
    PermissionDef("student_leave:list", "查询学生请假", "student_affairs"),
    PermissionDef("student_leave:detail", "查看学生请假", "student_affairs"),
    PermissionDef("student_leave:create", "发起学生请假", "student_affairs"),
    PermissionDef("student_leave:update", "修改学生请假", "student_affairs"),
    PermissionDef("student_leave:cancel", "撤销学生请假", "student_affairs"),
    PermissionDef("student_leave:proxy_create", "代学生请假（仅本人所带班级）", "student_affairs"),
    PermissionDef("student_leave:return", "学生请假销假", "student_affairs"),
    PermissionDef("student_leave:gate_verify", "核验学生外出通行码", "student_affairs"),
    PermissionDef("leave:approve", "审批学生请假（学生科）", "student_affairs"),
]
