"""食堂电子台账数据访问层；只读聚合统一库存，附件写入由文件服务负责。"""

from __future__ import annotations

from datetime import date
from typing import Any
from uuid import UUID

from sqlalchemy import func, or_
from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

from app.auth.schemas import AuthenticatedUser
from app.auth.scope_filters import table_scope_condition
from app.modules.inventory.constants import ORDER_CONFIRMED, STOCK_AVAILABLE
from app.modules.inventory.models import (
    InvLot,
    InvStockBalance,
    InvStockOrder,
    InvStockOrderLine,
    InvStockOrderType,
    InvStockTransaction,
    InvWarehouse,
    MdItem,
    MdItemCategory,
)

from .models import CanIngredientProfile


PURCHASE_IN_TYPE_NO = "PURCHASE_IN"
CONSUME_OUT_TYPE_NO = "CANTEEN_CONSUME_OUT"
LEDGER_PERMISSION = "canteen_ledger:list"


def ingredient_condition():
    """按未删除的食材身份和物料分类统计；停用物料的历史台账仍保留。"""
    return (
        CanIngredientProfile.deleted_at.is_(None)
        & select(MdItem.id)
        .join(MdItemCategory, MdItemCategory.id == MdItem.category_id)
        .where(
            MdItem.id == CanIngredientProfile.item_id,
            MdItem.deleted_at.is_(None),
            MdItemCategory.deleted_at.is_(None),
            MdItemCategory.category_name == "食堂食材",
        )
        .correlate(CanIngredientProfile)
        .exists()
    )


class CanteenLedgerRepository:
    async def warehouses(self, session: AsyncSession, current_user: AuthenticatedUser) -> list[InvWarehouse]:
        conditions: list[Any] = [
            InvWarehouse.deleted_at.is_(None),
            InvWarehouse.is_active.is_(True),
        ]
        scope = table_scope_condition(InvWarehouse, current_user, LEDGER_PERMISSION)
        if scope is not None:
            conditions.append(scope)
        rows = (
            await session.exec(
                select(InvWarehouse)
                .where(*conditions)
                .order_by(InvWarehouse.warehouse_name)
            )
        ).all()
        return list(rows)

    async def ingredient_options(self, session: AsyncSession) -> list[tuple[CanIngredientProfile, MdItem]]:
        rows = (
            await session.exec(
                select(CanIngredientProfile, MdItem)
                .join(MdItem, MdItem.id == CanIngredientProfile.item_id)
                .where(
                    ingredient_condition(),
                    CanIngredientProfile.is_active.is_(True),
                    MdItem.deleted_at.is_(None),
                    MdItem.is_active.is_(True),
                )
                .order_by(CanIngredientProfile.food_category, MdItem.item_name)
            )
        ).all()
        return [(row[0], row[1]) for row in rows]

    async def order_type_ids(self, session: AsyncSession) -> dict[str, UUID]:
        rows = (
            await session.exec(
                select(InvStockOrderType).where(
                    InvStockOrderType.type_no.in_([PURCHASE_IN_TYPE_NO, CONSUME_OUT_TYPE_NO]),
                    InvStockOrderType.deleted_at.is_(None),
                )
            )
        ).all()
        return {row.type_no: row.id for row in rows}

    def _order_scope(self, current_user: AuthenticatedUser):
        return table_scope_condition(InvStockOrder, current_user, LEDGER_PERMISSION)

    async def receipt_orders(
        self,
        session: AsyncSession,
        *,
        current_user: AuthenticatedUser,
        warehouse_id: UUID,
        date_from: date,
        date_to: date,
        keyword: str | None,
        page: int,
        page_size: int,
    ) -> tuple[int, list[InvStockOrder]]:
        target_warehouse = func.coalesce(InvStockOrderLine.to_warehouse_id, InvStockOrder.to_warehouse_id)
        conditions: list[Any] = [
            ingredient_condition(),
            InvStockOrderType.type_no == PURCHASE_IN_TYPE_NO,
            InvStockOrder.business_date >= date_from,
            InvStockOrder.business_date <= date_to,
            target_warehouse == warehouse_id,
        ]
        scope = self._order_scope(current_user)
        if scope is not None:
            conditions.append(scope)
        if keyword:
            pattern = f"%{keyword.strip()}%"
            conditions.append(
                or_(
                    InvStockOrder.order_no.ilike(pattern),
                    InvStockOrder.counterparty_name_snapshot.ilike(pattern),
                    MdItem.item_name.ilike(pattern),
                )
            )
        base = (
            select(InvStockOrder)
            .join(InvStockOrderType, InvStockOrderType.id == InvStockOrder.order_type_id)
            .join(InvStockOrderLine, InvStockOrderLine.stock_order_id == InvStockOrder.id)
            .join(CanIngredientProfile, CanIngredientProfile.item_id == InvStockOrderLine.item_id)
            .join(MdItem, MdItem.id == InvStockOrderLine.item_id)
            .where(*conditions)
            .distinct()
        )
        total = (await session.exec(select(func.count()).select_from(base.subquery()))).one()
        rows = (
            await session.exec(
                base.order_by(InvStockOrder.business_date.desc(), InvStockOrder.created_at.desc())
                .limit(page_size)
                .offset((page - 1) * page_size)
            )
        ).all()
        return int(total or 0), list(rows)

    async def receipt_lines(
        self, session: AsyncSession, order_ids: list[UUID], warehouse_id: UUID
    ) -> list[tuple[InvStockOrderLine, MdItem, CanIngredientProfile, InvLot | None]]:
        if not order_ids:
            return []
        target_warehouse = func.coalesce(InvStockOrderLine.to_warehouse_id, InvStockOrder.to_warehouse_id)
        rows = (
            await session.exec(
                select(InvStockOrderLine, MdItem, CanIngredientProfile, InvLot)
                .join(InvStockOrder, InvStockOrder.id == InvStockOrderLine.stock_order_id)
                .join(MdItem, MdItem.id == InvStockOrderLine.item_id)
                .join(CanIngredientProfile, CanIngredientProfile.item_id == InvStockOrderLine.item_id)
                .join(InvLot, InvLot.id == InvStockOrderLine.lot_id, isouter=True)
                .where(InvStockOrderLine.stock_order_id.in_(order_ids), target_warehouse == warehouse_id, ingredient_condition())
                .order_by(InvStockOrderLine.stock_order_id, InvStockOrderLine.line_no)
            )
        ).all()
        return [(row[0], row[1], row[2], row[3]) for row in rows]

    async def receipt_order(
        self, session: AsyncSession, order_id: UUID, current_user: AuthenticatedUser
    ) -> InvStockOrder | None:
        conditions: list[Any] = [
            InvStockOrder.id == order_id,
            InvStockOrderType.type_no == PURCHASE_IN_TYPE_NO,
            ingredient_condition(),
        ]
        scope = self._order_scope(current_user)
        if scope is not None:
            conditions.append(scope)
        return (
            await session.exec(
                select(InvStockOrder)
                .join(InvStockOrderType, InvStockOrderType.id == InvStockOrder.order_type_id)
                .join(InvStockOrderLine, InvStockOrderLine.stock_order_id == InvStockOrder.id)
                .join(CanIngredientProfile, CanIngredientProfile.item_id == InvStockOrderLine.item_id)
                .where(*conditions)
                .distinct()
            )
        ).first()

    async def has_meat(self, session: AsyncSession, order_id: UUID) -> bool:
        row = (
            await session.exec(
                select(InvStockOrderLine.id)
                .join(CanIngredientProfile, CanIngredientProfile.item_id == InvStockOrderLine.item_id)
                .where(
                    InvStockOrderLine.stock_order_id == order_id,
                    ingredient_condition(),
                    CanIngredientProfile.food_category == "肉类",
                )
                .limit(1)
            )
        ).first()
        return row is not None

    async def transaction_rows(
        self,
        session: AsyncSession,
        *,
        current_user: AuthenticatedUser,
        date_from: date,
        date_to: date,
    ) -> list[Any]:
        conditions: list[Any] = [
            InvStockOrder.business_date >= date_from,
            InvStockOrder.business_date <= date_to,
            InvStockOrder.status_code == ORDER_CONFIRMED,
            InvStockOrderType.type_no.in_([PURCHASE_IN_TYPE_NO, CONSUME_OUT_TYPE_NO]),
            ingredient_condition(),
        ]
        scope = table_scope_condition(InvStockTransaction, current_user, LEDGER_PERMISSION)
        if scope is not None:
            conditions.append(scope)
        return list(
            (
                await session.exec(
                    select(
                        InvStockOrder.business_date,
                        InvStockOrderType.type_no,
                        InvStockTransaction.quantity,
                        InvStockOrderLine.unit_price,
                        CanIngredientProfile.stock_unit_to_kg,
                        InvStockTransaction.from_warehouse_id,
                        InvStockTransaction.to_warehouse_id,
                    )
                    .select_from(InvStockTransaction)
                    .join(InvStockOrder, InvStockOrder.id == InvStockTransaction.stock_order_id)
                    .join(InvStockOrderType, InvStockOrderType.id == InvStockOrder.order_type_id)
                    .join(InvStockOrderLine, InvStockOrderLine.id == InvStockTransaction.stock_order_line_id)
                    .join(CanIngredientProfile, CanIngredientProfile.item_id == InvStockTransaction.item_id)
                    .where(*conditions)
                )
            ).all()
        )

    async def current_stock(
        self, session: AsyncSession, warehouse_id: UUID, current_user: AuthenticatedUser
    ) -> tuple[Any, Any]:
        conditions: list[Any] = [InvStockBalance.warehouse_id == warehouse_id, ingredient_condition()]
        scope = table_scope_condition(InvStockBalance, current_user, LEDGER_PERMISSION)
        if scope is not None:
            conditions.append(scope)
        row = (
            await session.exec(
                select(
                    func.coalesce(func.sum(InvStockBalance.quantity * CanIngredientProfile.stock_unit_to_kg), 0),
                )
                .select_from(InvStockBalance)
                .join(CanIngredientProfile, CanIngredientProfile.item_id == InvStockBalance.item_id)
                .where(*conditions)
            )
        ).first()
        total = row if row is not None else 0
        available = (
            await session.exec(
                select(
                    func.coalesce(
                        func.sum(
                            (InvStockBalance.quantity - InvStockBalance.reserved_quantity)
                            * CanIngredientProfile.stock_unit_to_kg
                        ),
                        0,
                    )
                )
                .select_from(InvStockBalance)
                .join(CanIngredientProfile, CanIngredientProfile.item_id == InvStockBalance.item_id)
                .where(*conditions, InvStockBalance.stock_status_code == STOCK_AVAILABLE)
            )
        ).one()
        return total, available

    async def expiring_lot_count(
        self, session: AsyncSession, warehouse_id: UUID, current_user: AuthenticatedUser, date_from: date, date_to: date
    ) -> int:
        conditions: list[Any] = [
            InvStockBalance.warehouse_id == warehouse_id,
            InvLot.expiry_date >= date_from,
            InvLot.expiry_date <= date_to,
            InvStockBalance.quantity > 0,
            ingredient_condition(),
        ]
        scope = table_scope_condition(InvStockBalance, current_user, LEDGER_PERMISSION)
        if scope is not None:
            conditions.append(scope)
        count = (
            await session.exec(
                select(func.count(func.distinct(InvLot.id)))
                .select_from(InvLot)
                .join(InvStockBalance, InvStockBalance.lot_id == InvLot.id)
                .join(CanIngredientProfile, CanIngredientProfile.item_id == InvStockBalance.item_id)
                .where(*conditions)
            )
        ).one()
        return int(count or 0)


repository = CanteenLedgerRepository()
