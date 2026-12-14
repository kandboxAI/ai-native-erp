"""检查能力默认授权；幂等只补缺失，业务处理按实时权限及范围。"""
from app.modules.role_permission.service import service

async def setup_tenant(session, ctx):
    """可重复维护基础配置；不修改学校角色授权。"""
    return None


async def initialize_default_grants(session, ctx):
    """仅首次开通或显式恢复时初始化默认授权。"""
    await service.ensure_default_grants(session, {
        'education:teaching-check:view': {'academic_office', 'teacher', 'homeroom_teacher'},
        'education:teaching-check:stats': {'academic_office'},
        'education:teaching-check:manage': {'academic_office'},
        'education:teaching-check:submit': {'academic_office', 'teacher', 'homeroom_teacher'},
        'education:teaching-check:review': {'academic_office'},
    }, actor_id=getattr(ctx, 'admin_user_id', None))
