"""按食材分类/身份提供候选与领用限制，不限制库存存放的仓库编号。"""

from __future__ import annotations

from uuid import UUID

from app.core.exceptions import AppException
from app.modules.inventory.warehouse.deletion import register_warehouse_delete_validator

from app.modules.inventory.item_policy import (
    CANTEEN_WAREHOUSE_SCOPE,
    GENERAL_WAREHOUSE_SCOPE,
    register_candidate_item_provider,
    register_restricted_item_provider,
    register_unit_weight_provider,
)

from .purchase_units import PACKAGE_UNIT_CODES
from .repository import repository


async def _restricted_ingredient_ids(
    session,
    scope_code: str,
    item_ids: set[UUID] | None,
) -> set[UUID]:
    if scope_code != GENERAL_WAREHOUSE_SCOPE:
        return set()
    return await repository.active_ingredient_item_ids(session, item_ids)


async def _candidate_ingredient_ids(
    session,
    scope_code: str,
    item_ids: set[UUID] | None,
) -> set[UUID]:
    if scope_code != CANTEEN_WAREHOUSE_SCOPE:
        return set()
    return await repository.active_ingredient_item_ids(session, item_ids)


register_candidate_item_provider(_candidate_ingredient_ids)
register_restricted_item_provider(_restricted_ingredient_ids)


def _ingredient_weight_requirements(user):
    return {"食堂食材": PACKAGE_UNIT_CODES} if "edu" in user.enabled_plugin_keys else {}


register_unit_weight_provider(_ingredient_weight_requirements)


async def _validate_warehouse_delete(session, warehouse) -> None:
    if await repository.has_open_warehouse_plans(session, warehouse.id):
        raise AppException("仓库存在未完成的食堂采购计划，请先处理后再删除", status_code=409)


register_warehouse_delete_validator(_validate_warehouse_delete)


__all__: list[str] = []
