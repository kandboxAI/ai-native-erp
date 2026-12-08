"""就业与升学登记、回访与统计页面的菜单授权，依据真实权限同步。"""
from app.modules.role_menu.service import service as role_menus

PAGE_PERMISSIONS = {
    "EduEmploymentRegistration": ("education:employment:register", "education:employment:review"),
    "EduEmploymentFollowups": ("education:employment:manage", "education:employment:rectify"),
    "EduEmploymentStatistics": ("education:employment:manage",),
}


async def setup_tenant(session, ctx):
    """可重复维护基础配置；不修改学校角色授权。"""
    return None


async def initialize_default_grants(session, ctx):
    """仅首次开通或显式恢复时初始化默认授权。"""
    await role_menus.reconcile_permission_grants(session, PAGE_PERMISSIONS, actor_id=getattr(ctx, "admin_user_id", None))
