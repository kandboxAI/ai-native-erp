"""月度教案检查默认角色授权；只补缺失授权，不覆盖学校已有设置。

教案检查的闭环是「教务科发布任务 → 任课教师提交本人的应交教案 → 教务科审核 / 下载附件」：

- ``lesson_plan:list`` 已由 ``demo_seed`` 的只读动作白名单覆盖到教师，菜单可见性也靠它；
- ``lesson_plan:submit`` 是**教师本人提交**——服务层 ``LessonPlanService.submit`` 用
  ``user.user_id`` 反查「属于当前教师的应交教案」，教师没有这个键就提交不了；
- ``lesson_plan:download`` 决定能否下载教案附件（``_can_read_lesson_plan_file`` 的前置闸门）。

之前 ``submit`` / ``download`` 只授给教务科与管理员，导致**任课教师无法提交教案**，本文件补上。

⚠️ ``lesson_plan:manage`` / ``lesson_plan:review`` 是**管理动作**，绝不能给教师：
``LessonPlanService._management_view()`` 用它切换「管理视角」（看全校任务与全员提交记录），
教师视角是靠 ``list`` + ``user.user_id`` 收窄到本人的。
"""

from sqlmodel import select

from app.modules.permission.models import SysPermission
from app.modules.role.models import SysRole
from app.modules.role_permission.models import SysRolePermission

# 提交与下载：任课教师、班主任（班主任本身也任课）。
_TEACHER_ROLES = {"teacher", "homeroom_teacher"}

DEFAULTS = {
    "lesson_plan:submit": _TEACHER_ROLES,
    "lesson_plan:download": _TEACHER_ROLES,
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
                session.add(SysRolePermission(role_id=role.id, permission_id=permission.id))
                existing.add(relation)
    await session.flush()
