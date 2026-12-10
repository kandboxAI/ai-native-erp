"""食材身份的新建关联规则；行业分类语义留在食堂模块。"""
from uuid import UUID

from app.auth.schemas import AuthenticatedUser
from app.modules.inventory.public import warehouse_category_item_options


async def ingredient_material_items(
    session, user: AuthenticatedUser, *, item_ids: set[UUID] | None = None,
    permission_key: str = "canteen_ingredient:create",
):
    return await warehouse_category_item_options(
        session, user, permission_key=permission_key,
        category_name="食堂食材", item_ids=item_ids, require_warehouse_relation=False,
    )
