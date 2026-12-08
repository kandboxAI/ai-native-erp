"""仅为已经持有资源权限的角色补页面入口；不扩大普通角色的业务权限。"""
async def setup_tenant(session, ctx):
    """可重复维护基础配置；不修改学校角色授权。"""
    return None


async def initialize_default_grants(session, ctx):
    """仅首次开通或显式恢复时初始化默认授权。"""
    from app.modules.role_menu.service import service
    for permission in ('education:lab:reserve', 'education:lab:confirm'):
        await service.grant_for_permission(session, 'EduLessonResources', permission,
            actor_id=getattr(ctx, 'admin_user_id', None))
