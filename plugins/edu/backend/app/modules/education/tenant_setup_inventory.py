"""仓库维护的默认授权；只补缺失授权，接口按权限和数据范围鉴权。"""

from app.modules.role_permission.service import service as role_permission_service


DEFAULTS = {
    key: {"admin", "logistics"}
    for key in (
        "inventory_warehouse:list",
        "inventory_warehouse:detail",
        "inventory_warehouse:create",
        "inventory_warehouse:update",
    )
}
DEFAULTS["inventory_warehouse:delete"] = {"admin"}
DEFAULTS["inventory_warehouse:authorize"] = {"admin"}
DEFAULTS["inventory_product:manage_shared"] = {"admin"}


async def setup_tenant(session, ctx):
    """可重复维护基础配置；不修改学校角色授权。"""
    return None


async def initialize_default_grants(session, ctx):
    """仅首次开通或显式恢复时初始化默认授权。"""
    await role_permission_service.ensure_default_grants(
        session, DEFAULTS, actor_id=ctx.admin_user_id,
    )
