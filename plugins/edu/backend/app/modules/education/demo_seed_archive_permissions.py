"""新增档案权限的默认角色授权；只补缺失授权，不覆盖学校设置。"""
from sqlmodel import select
from app.modules.permission.models import SysPermission
from app.modules.role.models import SysRole
from app.modules.role_permission.models import SysRolePermission

DEFAULTS = {
    "student:fees:view": {"principal", "student_affairs", "homeroom_teacher"},
    "student:exit:complete": {"student_affairs"},
    "student:exit:confirm:education": {"academic_office"},
    "student:exit:confirm:finance": set(),
    "student:exit:confirm:logistics": set(),
    "student:exit:confirm:assets": set(),
    "student:exit:asset_check:view": {"principal", "student_affairs", "logistics"},
    "student:exit:asset_check:inspect": {"logistics"},
}
# 管理员由租户权限目录统一授予全部权限；复用已有后勤角色，不创建新的资产角色。

async def setup_tenant(session, ctx):
    permissions = (await session.exec(select(SysPermission).where(SysPermission.permission_key.in_(DEFAULTS), SysPermission.deleted_at.is_(None)))).all()
    roles = (await session.exec(select(SysRole).where(SysRole.deleted_at.is_(None), SysRole.is_active.is_(True)))).all()
    existing = set((await session.exec(select(SysRolePermission.role_id, SysRolePermission.permission_id))).all())
    for permission in permissions:
        for role in roles:
            if role.role_no in DEFAULTS[permission.permission_key] and (role.id, permission.id) not in existing:
                session.add(SysRolePermission(role_id=role.id, permission_id=permission.id))
    await session.flush()
