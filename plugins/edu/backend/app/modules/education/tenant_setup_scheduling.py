"""自动排课、排考与上课提醒（需求 3 / B-3）的模块级默认授权。

授权口径（与 ``tenant_setup_payroll`` / ``tenant_setup_teacher_leave`` 同一范式：
只补缺失、不覆盖学校手工调整）：

- ``academic_office``（教务科）→ 排课求解 + 排考全权限 + 上课提醒派发：
  排课表与排考本来就是教务科的活；
- ``principal``（校长）→ 排课/排考只读：看得见全局安排，不该动求解与排考；
- ``teacher``（教师）→ 只给 ``education:schedule:view``（含「我的课表」入口）
  与 ``education:exam-schedule:view``：教师要看自己被排到哪天考试。

⚠️ ``teacher`` 刻意**不**授予 ``education:schedule:remind`` ——
上课提醒是教务科/班主任的活，教师只收通知不派通知。
"""

from __future__ import annotations

from sqlmodel import select

from app.modules.permission.models import SysPermission
from app.modules.role.models import SysRole
from app.modules.role_permission.models import SysRolePermission

_SCHEDULE_VIEW_ROLES = {"principal", "teacher", "homeroom_teacher", "academic_office"}
_SCHEDULE_WRITE_ROLES = {"academic_office"}
_EXAM_VIEW_ROLES = {"principal", "academic_office", "teacher"}

DEFAULTS: dict[str, set[str]] = {
    # 我的课表：校长看全局、教师看个人，都走同一个权限键
    "education:schedule:view": _SCHEDULE_VIEW_ROLES,
    # 自动排课求解 / 排考维护 / 上课提醒派发都归教务科
    "education:schedule:solve": _SCHEDULE_WRITE_ROLES,
    "education:schedule:remind": _SCHEDULE_WRITE_ROLES,
    "education:exam-schedule:view": _EXAM_VIEW_ROLES,
    "education:exam-schedule:manage": _SCHEDULE_WRITE_ROLES,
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
                SysPermission.permission_key.in_(tuple(DEFAULTS)),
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


__all__ = ["DEFAULTS", "setup_tenant"]