"""教师请假（需求 4 / B-4）的模块级默认授权。

落点说明（与项目既有约定一致）：

- **权限键三处同串**：服务层常量 / 路由 ``require_permissions`` / ``catalog_core.PERMISSIONS``；
- 本文件只做「按角色编号**补缺失**授权」，**不覆盖**学校的手工调整；
- 之所以放这里而不是只靠 ``demo_seed.ROLE_SPECS``：``teacher`` / ``homeroom_teacher``
  在 ``ROLE_SPECS`` 里是按 ``actions=READ_ACTIONS`` 授权的，而 ``apply`` / ``approve``
  不在 ``READ_ACTIONS`` 内 ⇒ 内置角色永远拿不到这两个动作。

授权口径
--------
- ``teacher`` / ``homeroom_teacher`` → ``apply``（自己的假）+ ``view``（看自己的假）；
- ``academic_office``（教务科）→ 全部三个（单级审批人）；
- ``principal`` → 只读（校长看得见但不该批）。
"""

from __future__ import annotations

from app.modules.role_permission.service import service as role_permissions
from app.modules.miniapp_menu.service import ensure_catalog_entries
from app.modules.role_miniapp_menu.service import grant_for_permission

_APPLY_ROLES = {"teacher", "homeroom_teacher"}
_APPROVE_ROLES = {"academic_office"}
_VIEW_ROLES = {"teacher", "homeroom_teacher", "academic_office", "principal"}

DEFAULTS: dict[str, set[str]] = {
    "education:teacher-leave-summary:view": {"admin"},
    "education:teacher-leave-summary:export": {"admin"},
    "education:teacher-leave:view": _VIEW_ROLES,
    "education:teacher-leave:apply": _APPLY_ROLES,
    "education:teacher-leave:approve": _APPROVE_ROLES,
}


async def setup_tenant(session, ctx):
    """可重复维护基础配置；不修改学校角色授权。"""
    from .mobile_catalog import MINIAPP_MENUS
    definition = next(item for item in MINIAPP_MENUS if item.menu_key == "edu_teacher_leave")
    menu, = await ensure_catalog_entries(session, [definition])


async def initialize_default_grants(session, ctx):
    """仅首次开通或显式恢复时初始化默认授权。"""
    await role_permissions.ensure_default_grants(session, DEFAULTS, actor_id=getattr(ctx, "admin_user_id", None))
    from app.modules.role_menu.service import service as role_menus
    await role_menus.grant_for_permission(session, "EduTeacherLeaveSummary", "education:teacher-leave-summary:view",
        actor_id=getattr(ctx, "admin_user_id", None))
    from .mobile_catalog import MINIAPP_MENUS
    definition = next(item for item in MINIAPP_MENUS if item.menu_key == "edu_teacher_leave")
    menu, = await ensure_catalog_entries(session, [definition])
    await grant_for_permission(session, menu.id, "education:teacher-leave:apply")
    await grant_for_permission(session, menu.id, "education:teacher-leave:approve")


__all__ = ["DEFAULTS", "setup_tenant"]
