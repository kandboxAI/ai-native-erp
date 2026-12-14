"""作业收集与抽查默认角色授权；只补缺失授权，不覆盖学校已有设置。

作业闭环是「任课教师发布作业 → 学生/家长提交 → 任课教师批阅与抽查」：

- ``homework_collection:manage`` 是**发布作业**——服务层 ``HomeworkService.create_task``
  要求当前账号已关联教师档案，且只能选本人任教的班级；
- ``homework_collection:review`` 是**批阅与抽查**；
- ``homework_collection:download`` 决定能否下载作业附件（``_can_read_homework_file`` 的前置闸门）；
- ``homework_collection:list`` 已由 ``demo_seed`` 的只读动作白名单覆盖到教师，菜单可见性也靠它。

之前 ``manage`` / ``review`` / ``download`` 只授给教务科与管理员，导致**任课教师既发不了作业
也批阅不了**，本文件补上。

``HomeworkService._teacher_view()`` = ``manage`` 或 ``review``，列表/详情靠它切「教师视角」
（``task.teacher_user_id == user.user_id``），所以这两个键给教师是必要且不会越权的。
"""

from sqlmodel import select

from app.modules.permission.models import SysPermission
from app.modules.role.models import SysRole
from app.modules.role_permission.models import SysRolePermission

# 发布 / 批阅：任课教师、班主任（班主任本身也任课）。
_TEACHER_ROLES = {"teacher", "homeroom_teacher"}
# 提交：学生本人与家长（家长通过 `md_party` 关联到学生，见
# `homework_repository._student_condition`）。小程序端「学生 / 家长提交作业」靠这两个角色闭环。
_SUBMIT_ROLES = {"student", "parent"}

DEFAULTS = {
    'teaching_log:view':_TEACHER_ROLES | {'academic_office'},
    'teaching_log:write':_TEACHER_ROLES,
    "homework_collection:manage": _TEACHER_ROLES,
    "homework_collection:review": _TEACHER_ROLES,
    "homework_collection:download": _TEACHER_ROLES | _SUBMIT_ROLES,
    "homework_collection:submit": _SUBMIT_ROLES,
}


async def setup_tenant(session, ctx):
    """可重复维护基础配置；不修改学校角色授权。"""
    return None


async def initialize_default_grants(session, ctx):
    """仅首次开通或显式恢复时初始化默认授权。"""
    del ctx
    permissions = (
        await session.exec(
            select(SysPermission).where(
                SysPermission.permission_key.in_(DEFAULTS),
                SysPermission.deleted_at.is_(None),
            )
        )
    ).all()
    roles = (
        await session.exec(
            select(SysRole).where(SysRole.deleted_at.is_(None), SysRole.is_active.is_(True))
        )
    ).all()
    existing = set(
        (await session.exec(select(SysRolePermission.role_id, SysRolePermission.permission_id))).all()
    )
    for permission in permissions:
        for role in roles:
            relation = (role.id, permission.id)
            if role.role_no in DEFAULTS[permission.permission_key] and relation not in existing:
                session.add(SysRolePermission(role_id=role.id, permission_id=permission.id,
                    data_scope_code='related' if permission.permission_key.startswith('teaching_log:') and role.role_no in _TEACHER_ROLES else None))
                existing.add(relation)
    await session.flush()
