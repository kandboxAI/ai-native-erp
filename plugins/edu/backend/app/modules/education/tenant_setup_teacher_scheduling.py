"""内置教师角色补齐本人排课设置权限；不授予通用教务写权限。"""
from app.modules.role_permission.service import service
from .teacher_scheduling_permissions import MANAGE

DEFAULT_ROLES = {"teacher", "homeroom_teacher"}


async def setup_tenant(session, ctx):
    """可重复维护基础配置；不修改学校角色授权。"""
    return None


async def initialize_default_grants(session, ctx):
    """仅首次开通或显式恢复时初始化默认授权。"""
    await service.ensure_default_grants(session, {MANAGE: DEFAULT_ROLES},
        actor_id=getattr(ctx, "admin_user_id", None))
