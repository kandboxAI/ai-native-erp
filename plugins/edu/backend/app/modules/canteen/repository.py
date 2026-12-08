"""菜谱采购计划数据访问层；所有 SQL / ORM 查询集中在此文件。"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import and_, func, inspect, or_, text
from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

from app.auth.schemas import AuthenticatedUser
from app.auth.scope_filters import scoped_conditions, table_scope_condition
from app.framework.datetime_local import local_date_end, local_date_start
from app.modules.inventory.constants import ORDER_CONFIRMED, ORDER_VOIDED, STOCK_AVAILABLE
from app.modules.inventory.models import (
    InvStockBalance,
    InvStockOrder,
    InvStockOrderLine,
    InvStockOrderType,
    InvWarehouse,
    MdItem,
    MdItemCategory,
)
from app.modules.inventory.public import material_catalog_scope_conditions

from .models import CanIngredientProfile, CanProcurementPlan, CanRecipe, CanRecipeIngredient
from .schemas import IngredientProfileListQuery, PlanListQuery, RecipeListQuery


OFFICIAL_PLAN_STATUSES = ("confirmed", "purchasing", "completed")


class CanteenRepository:
    async def has_open_warehouse_plans(self, session: AsyncSession, warehouse_id: UUID) -> bool:
        # 同一部署中可能有尚未开通 EDU 的租户；不跨租户探测，也不要求它创建食堂表。
        from app.framework.db.tenant import get_tenant_schema
        connection = await session.connection()
        present = await connection.run_sync(lambda conn: inspect(conn).has_table(
            CanProcurementPlan.__tablename__, schema=get_tenant_schema() if conn.dialect.name == "postgresql" else None,
        ))
        if not present:
            return False
        return (await session.exec(select(CanProcurementPlan.id).where(
            CanProcurementPlan.warehouse_id == warehouse_id,
            CanProcurementPlan.deleted_at.is_(None),
            CanProcurementPlan.status_code.notin_(["completed", "cancelled"]),
        ).limit(1))).first() is not None

    async def ingredient_list(
        self, session: AsyncSession, query: IngredientProfileListQuery
    ) -> tuple[int, list[tuple[CanIngredientProfile, MdItem, str | None]]]:
        conditions = [CanIngredientProfile.deleted_at.is_(None)]
        if query.keyword:
            pattern = f"%{query.keyword.strip()}%"
            conditions.append(or_(MdItem.item_name.ilike(pattern), MdItem.item_no.ilike(pattern)))
        if query.food_category:
            conditions.append(CanIngredientProfile.food_category == query.food_category)
        if query.nutrition_complete is not None:
            conditions.append(CanIngredientProfile.is_nutrition_complete == query.nutrition_complete)
        base = (
            select(CanIngredientProfile, MdItem, MdItemCategory.category_name)
            .join(MdItem, MdItem.id == CanIngredientProfile.item_id)
            .join(MdItemCategory, MdItemCategory.id == MdItem.category_id, isouter=True)
            .where(*conditions)
        )
        total = (await session.exec(select(func.count()).select_from(base.subquery()))).one()
        rows = (
            await session.exec(
                base.order_by(CanIngredientProfile.food_category, MdItem.item_name)
                .limit(query.page_size)
                .offset((query.page - 1) * query.page_size)
            )
        ).all()
        return int(total or 0), [(row[0], row[1], row[2]) for row in rows]

    async def all_ingredient_rows(
        self, session: AsyncSession, *, active_only: bool = True, item_ids: set[UUID] | None = None, lock=False,
        limit: int | None = None,
    ) -> list[tuple[CanIngredientProfile, MdItem]]:
        statement = (
            select(CanIngredientProfile, MdItem)
            .join(MdItem, MdItem.id == CanIngredientProfile.item_id)
            .where(CanIngredientProfile.deleted_at.is_(None), MdItem.deleted_at.is_(None))
        )
        if active_only:
            statement = statement.where(CanIngredientProfile.is_active.is_(True), MdItem.is_active.is_(True))
        if item_ids is not None:
            statement = statement.where(CanIngredientProfile.item_id.in_(item_ids))
        if lock:
            # 与营养档案删除、配方批量导入使用同一档案行锁。
            statement = statement.order_by(CanIngredientProfile.id).with_for_update(of=CanIngredientProfile)
        else:
            statement = statement.order_by(MdItem.item_name)
        return [(row[0], row[1]) for row in (await session.exec(statement.limit(limit))).all()]

    async def ingredient_by_id(self, session: AsyncSession, profile_id: UUID, *, lock=False) -> CanIngredientProfile | None:
        query = select(CanIngredientProfile).where(CanIngredientProfile.id == profile_id, CanIngredientProfile.deleted_at.is_(None))
        if lock:
            query = query.with_for_update()
        return (await session.exec(query)).first()

    async def ingredient_by_item(self, session: AsyncSession, item_id: UUID) -> CanIngredientProfile | None:
        return (
            await session.exec(
                select(CanIngredientProfile).where(CanIngredientProfile.item_id == item_id, CanIngredientProfile.deleted_at.is_(None))
            )
        ).first()

    async def ingredient_for_delete(
        self, session: AsyncSession, profile_id: UUID, user: AuthenticatedUser,
    ) -> CanIngredientProfile | None:
        query = (
            select(CanIngredientProfile)
            .join(MdItem, MdItem.id == CanIngredientProfile.item_id)
            .where(
                CanIngredientProfile.id == profile_id,
                *scoped_conditions(CanIngredientProfile, user, "canteen_ingredient:list"),
                *scoped_conditions(CanIngredientProfile, user, "canteen_ingredient:delete", include_deleted=True),
                *material_catalog_scope_conditions(user, "canteen_ingredient:delete"),
            )
            .with_for_update(of=CanIngredientProfile)
        )
        return (await session.exec(query)).first()

    async def ingredient_has_recipe_reference(self, session: AsyncSession, item_id: UUID) -> bool:
        reference = (
            select(CanRecipeIngredient.id)
            .join(CanRecipe, CanRecipe.id == CanRecipeIngredient.recipe_id)
            .where(CanRecipeIngredient.item_id == item_id, CanRecipe.deleted_at.is_(None))
            .limit(1)
        )
        return (await session.exec(reference)).first() is not None

    async def active_ingredient_item_ids(
        self,
        session: AsyncSession,
        item_ids: set[UUID] | None = None,
    ) -> set[UUID]:
        statement = select(MdItem.id).join(
            MdItemCategory, MdItemCategory.id == MdItem.category_id, isouter=True,
        ).join(
            CanIngredientProfile, CanIngredientProfile.item_id == MdItem.id, isouter=True,
        ).where(
            MdItem.deleted_at.is_(None),
            MdItem.is_active.is_(True),
            or_(
                and_(MdItemCategory.category_name == "食堂食材", MdItemCategory.deleted_at.is_(None)),
                and_(CanIngredientProfile.deleted_at.is_(None), CanIngredientProfile.is_active.is_(True)),
            ),
        )
        if item_ids is not None:
            if not item_ids:
                return set()
            statement = statement.where(MdItem.id.in_(item_ids))
        return set((await session.exec(statement)).all())

    async def item(self, session: AsyncSession, item_id: UUID) -> MdItem | None:
        return (
            await session.exec(select(MdItem).where(MdItem.id == item_id, MdItem.deleted_at.is_(None)))
        ).first()

    async def save_ingredient(self, session: AsyncSession, row: CanIngredientProfile) -> CanIngredientProfile:
        session.add(row)
        await session.flush()
        return row

    async def recipe_list(self, session: AsyncSession, query: RecipeListQuery) -> tuple[int, list[CanRecipe]]:
        conditions = [CanRecipe.deleted_at.is_(None)]
        if query.active_only:
            conditions.append(CanRecipe.is_active.is_(True))
        if query.keyword:
            conditions.append(CanRecipe.recipe_name.ilike(f"%{query.keyword.strip()}%"))
        if query.meal_type:
            conditions.append(or_(CanRecipe.meal_type == query.meal_type, CanRecipe.meal_type == "all", and_(query.meal_type in ("lunch", "dinner"), CanRecipe.meal_type == "lunch_dinner")))
        if query.slot_type:
            conditions.append(CanRecipe.slot_type == query.slot_type)
        if query.confirmed is not None:
            conditions.append(CanRecipe.is_formula_confirmed == query.confirmed)
        base = select(CanRecipe).where(*conditions)
        total = (await session.exec(select(func.count()).select_from(base.subquery()))).one()
        rows = (
            await session.exec(
                base.order_by(CanRecipe.slot_type, CanRecipe.sort_no, CanRecipe.recipe_name)
                .limit(query.page_size)
                .offset((query.page - 1) * query.page_size)
            )
        ).all()
        return int(total or 0), list(rows)

    async def all_recipes(self, session: AsyncSession, *, confirmed_only: bool = False) -> list[CanRecipe]:
        statement = select(CanRecipe).where(CanRecipe.deleted_at.is_(None), CanRecipe.is_active.is_(True))
        if confirmed_only:
            statement = statement.where(CanRecipe.is_formula_confirmed.is_(True))
        return list((await session.exec(statement.order_by(CanRecipe.slot_type, CanRecipe.sort_no, CanRecipe.recipe_name))).all())

    async def recipe_dish_catalog(self, session: AsyncSession) -> list[CanRecipe]:
        """返回菜品档案同步所需的完整菜谱目录，包含已停用和软删除菜谱。"""
        return list(
            (
                await session.exec(
                    select(CanRecipe).order_by(
                        CanRecipe.slot_type,
                        CanRecipe.sort_no,
                        CanRecipe.recipe_name,
                    )
                )
            ).all()
        )

    async def recipe(self, session: AsyncSession, recipe_id: UUID, *, for_update: bool = False) -> CanRecipe | None:
        statement = select(CanRecipe).where(CanRecipe.id == recipe_id, CanRecipe.deleted_at.is_(None))
        if for_update:
            statement = statement.with_for_update()
        return (await session.exec(statement)).first()

    async def recipes_by_names(self, session: AsyncSession, names: set[str]) -> dict[str, CanRecipe]:
        if not names:
            return {}
        rows = (
            await session.exec(select(CanRecipe).where(CanRecipe.recipe_name.in_(names), CanRecipe.deleted_at.is_(None)))
        ).all()
        return {row.recipe_name: row for row in rows}

    async def recipes_by_ids(
        self,
        session: AsyncSession,
        recipe_ids: set[UUID],
        *,
        for_update: bool = False,
    ) -> list[CanRecipe]:
        if not recipe_ids:
            return []
        statement = select(CanRecipe).where(
            CanRecipe.id.in_(recipe_ids),
            CanRecipe.deleted_at.is_(None),
        )
        if for_update:
            statement = statement.with_for_update()
        return list((await session.exec(statement)).all())

    async def raw_recipe_ingredients(
        self,
        session: AsyncSession,
        recipe_ids: set[UUID],
    ) -> list[CanRecipeIngredient]:
        if not recipe_ids:
            return []
        return list(
            (
                await session.exec(
                    select(CanRecipeIngredient)
                    .where(CanRecipeIngredient.recipe_id.in_(recipe_ids))
                    .order_by(CanRecipeIngredient.recipe_id, CanRecipeIngredient.sort_no)
                )
            ).all()
        )

    async def items_by_ids(
        self, session: AsyncSession, item_ids: set[UUID], *, lock_reference=False,
    ) -> dict[UUID, MdItem]:
        if not item_ids:
            return {}
        query = select(MdItem).where(MdItem.id.in_(item_ids), MdItem.deleted_at.is_(None))
        if lock_reference:
            query = query.order_by(MdItem.id).with_for_update(read=True, key_share=True)
        rows = (await session.exec(query)).all()
        return {row.id: row for row in rows}

    async def recipe_ingredients(
        self, session: AsyncSession, recipe_ids: set[UUID]
    ) -> list[tuple[CanRecipeIngredient, MdItem, CanIngredientProfile | None]]:
        if not recipe_ids:
            return []
        rows = (
            await session.exec(
                select(CanRecipeIngredient, MdItem, CanIngredientProfile)
                .join(MdItem, MdItem.id == CanRecipeIngredient.item_id)
                .join(
                    CanIngredientProfile,
                    and_(CanIngredientProfile.item_id == CanRecipeIngredient.item_id, CanIngredientProfile.deleted_at.is_(None)),
                    isouter=True,
                )
                .where(CanRecipeIngredient.recipe_id.in_(recipe_ids))
                .order_by(CanRecipeIngredient.recipe_id, CanRecipeIngredient.sort_no, MdItem.item_name)
            )
        ).all()
        return [(row[0], row[1], row[2]) for row in rows]

    async def save_recipe(
        self, session: AsyncSession, recipe: CanRecipe, ingredients: list[CanRecipeIngredient] | None = None
    ) -> CanRecipe:
        session.add(recipe)
        await session.flush()
        if ingredients is not None:
            existing = list((await session.exec(select(CanRecipeIngredient).where(CanRecipeIngredient.recipe_id == recipe.id))).all())
            for row in existing:
                await session.delete(row)
            # 配方行受 (recipe_id, item_id) 唯一索引约束。必须先把旧行实际
            # DELETE，再插入替换行；否则 SQLAlchemy 可能先发 INSERT，导致
            # 未变更食材也与旧行冲突。
            if existing:
                await session.flush()
            for row in ingredients:
                session.add(row)
            await session.flush()
        return recipe

    async def plan_list(
        self, session: AsyncSession, query: PlanListQuery, current_user: AuthenticatedUser
    ) -> tuple[int, list[CanProcurementPlan]]:
        conditions: list[Any] = [CanProcurementPlan.deleted_at.is_(None)]
        scope = table_scope_condition(CanProcurementPlan, current_user, "canteen_plan:list")
        if scope is not None:
            conditions.append(scope)
        if query.keyword:
            pattern = f"%{query.keyword.strip()}%"
            conditions.append(or_(CanProcurementPlan.plan_no.ilike(pattern), CanProcurementPlan.plan_name.ilike(pattern)))
        if query.status_code:
            conditions.append(CanProcurementPlan.status_code == query.status_code)
        if query.source_plan_id:
            conditions.append(CanProcurementPlan.source_plan_id == query.source_plan_id)
        if query.plan_kind == "daily":
            conditions.append(CanProcurementPlan.source_plan_id.is_not(None))
        elif query.plan_kind == "menu":
            conditions.append(CanProcurementPlan.source_plan_id.is_(None))
        if query.start_date:
            conditions.append(CanProcurementPlan.end_date >= query.start_date)
        if query.end_date:
            conditions.append(CanProcurementPlan.start_date <= query.end_date)
        base = select(CanProcurementPlan).where(*conditions)
        total = (await session.exec(select(func.count()).select_from(base.subquery()))).one()
        rows = (
            await session.exec(
                base.order_by(CanProcurementPlan.start_date.desc(), CanProcurementPlan.created_at.desc())
                .limit(query.page_size)
                .offset((query.page - 1) * query.page_size)
            )
        ).all()
        return int(total or 0), list(rows)

    async def plans_covering_date(
        self,
        session: AsyncSession,
        org_id: UUID,
        service_date: date,
        *, for_update: bool = False,
    ) -> list[CanProcurementPlan]:
        """查询组织内覆盖供餐日期的未删除计划，供下游按计划状态判定菜单来源。"""
        statement = select(CanProcurementPlan).where(
            CanProcurementPlan.org_id == org_id,
            CanProcurementPlan.source_plan_id.is_(None),
            CanProcurementPlan.start_date <= service_date,
            CanProcurementPlan.end_date >= service_date,
            CanProcurementPlan.deleted_at.is_(None),
            CanProcurementPlan.status_code != "cancelled",
        ).order_by(CanProcurementPlan.updated_at.desc())
        if for_update:
            statement = statement.with_for_update()
        return list((await session.exec(statement)).all())

    async def plan(
        self, session: AsyncSession, plan_id: UUID, current_user: AuthenticatedUser, *, action: str, for_update: bool = False
    ) -> CanProcurementPlan | None:
        conditions: list[Any] = [CanProcurementPlan.id == plan_id, CanProcurementPlan.deleted_at.is_(None)]
        scope = table_scope_condition(CanProcurementPlan, current_user, f"canteen_plan:{action}")
        if scope is not None:
            conditions.append(scope)
        statement = select(CanProcurementPlan).where(*conditions)
        if for_update:
            statement = statement.with_for_update()
        return (await session.exec(statement)).first()

    async def plan_for_inventory_sync(
        self,
        session: AsyncSession,
        *,
        plan_id: UUID,
        org_id: UUID,
    ) -> CanProcurementPlan | None:
        """按库存来源单据回写采购计划；调用方已完成库存权限与组织范围校验。"""

        return (
            await session.exec(
                select(CanProcurementPlan)
                .where(
                    CanProcurementPlan.id == plan_id,
                    CanProcurementPlan.org_id == org_id,
                    CanProcurementPlan.deleted_at.is_(None),
                )
                .with_for_update()
            )
        ).first()

    async def lock_official_plan_period(self, session: AsyncSession, org_id: UUID) -> None:
        """串行化同一组织的正式计划确认，避免并发确认穿透冲突检查。"""

        await session.exec(
            text("select pg_advisory_xact_lock(hashtextextended(:key, 0))").bindparams(
                key=f"canteen_plan_period:{org_id}"
            )
        )

    async def overlapping_official_plan(
        self,
        session: AsyncSession,
        *,
        org_id: UUID,
        start_date: date,
        end_date: date,
        exclude_plan_id: UUID,
    ) -> CanProcurementPlan | None:
        """查询同一组织内与给定闭区间重叠的正式计划。"""

        return (
            await session.exec(
                select(CanProcurementPlan)
                .where(
                    CanProcurementPlan.org_id == org_id,
                    CanProcurementPlan.id != exclude_plan_id,
                    CanProcurementPlan.source_plan_id.is_(None),
                    CanProcurementPlan.start_date <= end_date,
                    CanProcurementPlan.end_date >= start_date,
                    CanProcurementPlan.status_code.in_(OFFICIAL_PLAN_STATUSES),
                    CanProcurementPlan.deleted_at.is_(None),
                )
                .order_by(CanProcurementPlan.start_date, CanProcurementPlan.created_at)
                .limit(1)
            )
        ).first()

    async def active_daily_plan(self, session: AsyncSession, *, org_id: UUID, warehouse_id: UUID, purchase_date: date) -> CanProcurementPlan | None:
        """调用方已校验源计划的创建范围；组织锁与唯一索引共同防止重复生成。"""
        return (await session.exec(select(CanProcurementPlan).where(
            CanProcurementPlan.org_id == org_id,
            CanProcurementPlan.warehouse_id == warehouse_id,
            CanProcurementPlan.start_date == purchase_date,
            CanProcurementPlan.source_plan_id.is_not(None),
            CanProcurementPlan.deleted_at.is_(None),
            CanProcurementPlan.status_code != "cancelled",
        ).with_for_update())).first()

    async def has_active_daily_plan(self, session: AsyncSession, source_plan_id: UUID) -> bool:
        return (await session.exec(select(CanProcurementPlan.id).where(
            CanProcurementPlan.source_plan_id == source_plan_id,
            CanProcurementPlan.deleted_at.is_(None),
            CanProcurementPlan.status_code != "cancelled",
        ).limit(1))).first() is not None

    async def daily_committed_amount(self, session: AsyncSession, *, source_plan_id: UUID,
                                     org_id: UUID, exclude_plan_id: UUID | None = None) -> Decimal:
        """来源计划动作范围已校验；只返回同组织有效子单的预算占用合计，不发布子单记录。"""
        conditions = [
            CanProcurementPlan.source_plan_id == source_plan_id,
            CanProcurementPlan.org_id == org_id,
            CanProcurementPlan.deleted_at.is_(None),
            CanProcurementPlan.status_code != "cancelled",
        ]
        if exclude_plan_id:
            conditions.append(CanProcurementPlan.id != exclude_plan_id)
        amount = (await session.exec(select(func.coalesce(func.sum(CanProcurementPlan.estimated_amount), 0))
                                    .where(*conditions))).one()
        return Decimal(amount)

    async def daily_plans(self, session: AsyncSession, source_plan_id: UUID, current_user: AuthenticatedUser) -> list[CanProcurementPlan]:
        """在来源菜谱内查看日采购历史，含已取消单据，仍过滤软删除及无权数据。"""
        conditions = [
            CanProcurementPlan.source_plan_id == source_plan_id,
            CanProcurementPlan.deleted_at.is_(None),
        ]
        scope = table_scope_condition(CanProcurementPlan, current_user, "canteen_plan:detail")
        if scope is not None:
            conditions.append(scope)
        return list((await session.exec(select(CanProcurementPlan).where(*conditions).order_by(CanProcurementPlan.start_date))).all())

    async def daily_plans_for_sources(
        self, session: AsyncSession, sources: list[CanProcurementPlan],
        current_user: AuthenticatedUser, *, action: str,
    ) -> list[CanProcurementPlan]:
        """批量读取已授权来源的日采购，状态汇总与明细使用相同组织、仓库及范围边界。"""
        roots = [row for row in sources if row.source_plan_id is None]
        if not roots:
            return []
        conditions = [
            or_(*(and_(
                CanProcurementPlan.source_plan_id == row.id,
                CanProcurementPlan.org_id == row.org_id,
                CanProcurementPlan.warehouse_id == row.warehouse_id,
            ) for row in roots)),
            CanProcurementPlan.deleted_at.is_(None),
        ]
        scope = table_scope_condition(CanProcurementPlan, current_user, f"canteen_plan:{action}")
        if scope is not None:
            conditions.append(scope)
        return list((await session.exec(select(CanProcurementPlan).where(*conditions)
                                       .order_by(CanProcurementPlan.start_date))).all())

    async def save_plan(self, session: AsyncSession, plan: CanProcurementPlan) -> CanProcurementPlan:
        session.add(plan)
        await session.flush()
        return plan

    async def warehouses(self, session: AsyncSession, current_user: AuthenticatedUser) -> list[dict[str, Any]]:
        conditions = [
            InvWarehouse.deleted_at.is_(None),
            InvWarehouse.is_active.is_(True),
        ]
        scope = table_scope_condition(InvWarehouse, current_user, "canteen_plan:list")
        if scope is not None:
            conditions.append(scope)
        rows = (
            await session.exec(
                select(InvWarehouse)
                .where(*conditions)
                .order_by(InvWarehouse.warehouse_name)
            )
        ).all()
        return [
            {
                "warehouse_id": str(warehouse.id),
                "warehouse_name": warehouse.warehouse_name,
                "org_id": str(warehouse.org_id),
                "label": warehouse.warehouse_name,
            }
            for warehouse in rows
        ]

    async def warehouse(self, session: AsyncSession, warehouse_id: UUID) -> InvWarehouse | None:
        return (
            await session.exec(
                select(InvWarehouse).where(
                    InvWarehouse.id == warehouse_id,
                    InvWarehouse.deleted_at.is_(None),
                    InvWarehouse.is_active.is_(True),
                ).with_for_update(read=True, of=InvWarehouse)
            )
        ).first()

    async def stock_by_item(self, session: AsyncSession, item_ids: set[UUID], warehouse_id: UUID | None) -> dict[UUID, Decimal]:
        if not item_ids or warehouse_id is None:
            return {item_id: Decimal("0") for item_id in item_ids}
        rows = (
            await session.exec(
                select(
                    InvStockBalance.item_id,
                    func.sum(InvStockBalance.quantity - InvStockBalance.reserved_quantity),
                )
                .where(
                    InvStockBalance.item_id.in_(item_ids),
                    InvStockBalance.warehouse_id == warehouse_id,
                    InvStockBalance.stock_status_code == STOCK_AVAILABLE,
                )
                .group_by(InvStockBalance.item_id)
            )
        ).all()
        result = {item_id: Decimal("0") for item_id in item_ids}
        result.update({row[0]: Decimal(row[1] or 0) for row in rows})
        return result

    async def in_transit_by_item(self, session: AsyncSession, item_ids: set[UUID], warehouse_id: UUID | None) -> dict[UUID, Decimal]:
        if not item_ids or warehouse_id is None:
            return {item_id: Decimal("0") for item_id in item_ids}
        rows = (
            await session.exec(
                select(InvStockOrderLine.item_id, func.sum(InvStockOrderLine.quantity))
                .join(InvStockOrder, InvStockOrder.id == InvStockOrderLine.stock_order_id)
                .join(InvStockOrderType, InvStockOrderType.id == InvStockOrder.order_type_id)
                .where(
                    InvStockOrderLine.item_id.in_(item_ids),
                    func.coalesce(InvStockOrderLine.to_warehouse_id, InvStockOrder.to_warehouse_id) == warehouse_id,
                    InvStockOrderType.direction_code == "in",
                    InvStockOrder.status_code.notin_([ORDER_CONFIRMED, ORDER_VOIDED]),
                )
                .group_by(InvStockOrderLine.item_id)
            )
        ).all()
        result = {item_id: Decimal("0") for item_id in item_ids}
        result.update({row[0]: Decimal(row[1] or 0) for row in rows})
        return result

    async def price_data(self, session: AsyncSession, item_ids: set[UUID]) -> dict[UUID, dict[str, Decimal | None]]:
        if not item_ids:
            return {}
        result: dict[UUID, dict[str, Decimal | None]] = {
            item_id: {"latest": None, "average": None} for item_id in item_ids
        }
        rows = (
            await session.exec(
                select(InvStockOrderLine.item_id, InvStockOrderLine.unit_price, InvStockOrder.confirmed_at)
                .join(InvStockOrder, InvStockOrder.id == InvStockOrderLine.stock_order_id)
                .join(InvStockOrderType, InvStockOrderType.id == InvStockOrder.order_type_id)
                .where(
                    InvStockOrderLine.item_id.in_(item_ids),
                    InvStockOrder.status_code == ORDER_CONFIRMED,
                    InvStockOrderType.direction_code == "in",
                    InvStockOrderLine.unit_price.is_not(None),
                )
                .order_by(InvStockOrder.confirmed_at.desc())
            )
        ).all()
        for item_id, price, _ in rows:
            if result[item_id]["latest"] is None:
                result[item_id]["latest"] = Decimal(price)
        averages = (
            await session.exec(
                select(
                    InvStockOrderLine.item_id,
                    func.sum(InvStockOrderLine.amount) / func.nullif(func.sum(InvStockOrderLine.quantity), 0),
                )
                .join(InvStockOrder, InvStockOrder.id == InvStockOrderLine.stock_order_id)
                .join(InvStockOrderType, InvStockOrderType.id == InvStockOrder.order_type_id)
                .where(
                    InvStockOrderLine.item_id.in_(item_ids),
                    InvStockOrder.status_code == ORDER_CONFIRMED,
                    InvStockOrderType.direction_code == "in",
                    InvStockOrderLine.amount.is_not(None),
                )
                .group_by(InvStockOrderLine.item_id)
            )
        ).all()
        for item_id, price in averages:
            result[item_id]["average"] = Decimal(price) if price is not None else None
        return result

    async def purchase_in_type(self, session: AsyncSession) -> InvStockOrderType | None:
        return (
            await session.exec(
                select(InvStockOrderType).where(
                    InvStockOrderType.type_no == "PURCHASE_IN",
                    InvStockOrderType.deleted_at.is_(None),
                )
            )
        ).first()


repository = CanteenRepository()
