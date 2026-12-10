"""本地岗位初始化的审计账号候选，不创建账号或补授权限。"""
from sqlalchemy import select

from app.modules.role.models import SysRole
from app.modules.user_role.models import SysUserRole
from app.modules.user_profile.models import SysUser


async def import_actors(session):
    # 内置角色只用于挑选维护动作人；实际权限仍由认证服务从数据库加载。
    rows = (await session.execute(select(SysUser).join(
        SysUserRole, SysUserRole.user_id == SysUser.id,
    ).join(SysRole, SysRole.id == SysUserRole.role_id).where(
        SysRole.is_builtin.is_(True), SysRole.is_active.is_(True), SysRole.deleted_at.is_(None),
        SysUser.is_active.is_(True), SysUser.deleted_at.is_(None), SysUser.auth_user_id.is_not(None),
    ).order_by(SysUser.created_at, SysUser.id))).scalars().unique().all()
    return rows
