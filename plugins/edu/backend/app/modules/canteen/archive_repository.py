"""档案导入导出的查询契约：当前租户、软删除和操作权限的数据范围。

仅联查物料的编号、名称及状态；不写库存模块。两类档案当前均为租户共享目录，
无org_id，继续使用底座对现有模型的数据范围求值，不增加隐式组织放行。
"""
from sqlalchemy import select, text

from app.auth.scope_filters import scoped_conditions
from app.modules.inventory.models import MdItem

from .models import CanIngredientProfile, CanRecipe
from .repository import repository


class ArchiveRepository:
    async def lock_import(self, session, schema):
        # 事务锁按租户隔离，串行化两类批量导入，避免并发新增及配方/营养交叉导入。
        await session.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"), {"key": f"canteen-archive:{schema}"})

    async def records(self, session, kind, user, *, action, query=None, names=None, lock=False):
        model = CanRecipe if kind == "recipe" else CanIngredientProfile
        permission = f"canteen_{kind}"
        conditions = scoped_conditions(model, user, f"{permission}:list")
        conditions += scoped_conditions(model, user, f"{permission}:{action}")
        statement = select(model)
        if kind == "ingredient":
            statement = statement.join(MdItem, MdItem.id == model.item_id)
            conditions.append(MdItem.deleted_at.is_(None))
        if names is not None:
            conditions.append(CanRecipe.recipe_name.in_(names) if kind == "recipe" else MdItem.item_no.in_(names))
        if query is not None:
            if query.keyword:
                pattern = f"%{query.keyword.strip()}%"
                conditions.append(model.recipe_name.ilike(pattern) if kind == "recipe" else (MdItem.item_no.ilike(pattern) | MdItem.item_name.ilike(pattern)))
            if kind == "recipe":
                if query.active_only:
                    conditions.append(model.is_active.is_(True))
                if query.slot_type:
                    conditions.append(model.slot_type == query.slot_type)
                if query.confirmed is not None:
                    conditions.append(model.is_formula_confirmed == query.confirmed)
                if query.meal_type:
                    meals = [query.meal_type, "all"]
                    if query.meal_type in {"lunch", "dinner"}:
                        meals.append("lunch_dinner")
                    conditions.append(model.meal_type.in_(meals))
            else:
                if query.food_category:
                    conditions.append(model.food_category == query.food_category)
                if query.nutrition_complete is not None:
                    conditions.append(model.is_nutrition_complete == query.nutrition_complete)
        statement = statement.where(*conditions).order_by(model.id)
        if lock:
            statement = statement.with_for_update(of=model)
        return list((await session.execute(statement)).scalars().all())

    async def occupied(self, session, kind, names):
        """仅用于拒绝同名但无权访问的目标，不向客户端返回该目标字段。"""
        if kind == "recipe":
            statement = select(CanRecipe.recipe_name).where(CanRecipe.recipe_name.in_(names), CanRecipe.deleted_at.is_(None))
        else:
            statement = select(MdItem.item_no).join(CanIngredientProfile, CanIngredientProfile.item_id == MdItem.id).where(
                MdItem.item_no.in_(names), CanIngredientProfile.deleted_at.is_(None), MdItem.deleted_at.is_(None),
            )
        return set((await session.execute(statement)).scalars().all())

    async def materials(self, session, numbers, *, lock=False):
        # 与现有菜谱配方的物料引用契约一致：租户共享物料，不要求库存业务写权限。
        statement = select(MdItem).where(MdItem.item_no.in_(numbers), MdItem.deleted_at.is_(None)).order_by(MdItem.id)
        if lock:
            statement = statement.with_for_update()
        return {row.item_no: row for row in (await session.execute(statement)).scalars().all()}

    async def ingredient_rows(self, session, item_ids, *, lock=False):
        statement = select(CanIngredientProfile).where(CanIngredientProfile.item_id.in_(item_ids), CanIngredientProfile.deleted_at.is_(None)).order_by(CanIngredientProfile.id)
        if lock:
            statement = statement.with_for_update()
        return {row.item_id: row for row in (await session.execute(statement)).scalars().all()}

    async def recipe_lines(self, session, ids):
        return await repository.raw_recipe_ingredients(session, ids)


archive_repository = ArchiveRepository()
