"""菜谱采购计划业务编排：自动配餐、营养核算、采购量与库存联动。"""

from __future__ import annotations

from collections import Counter, defaultdict
from copy import deepcopy
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any
from uuid import UUID

from fastapi import status

from app.auth.schemas import AuthenticatedUser
from app.auth.scope_filters import resolve_write_org_id
from app.core.exceptions import AppException
from app.framework.datetime_local import local_now
from app.framework.db.ids import uuid7
from app.framework.db.models import utc_now
from app.framework.db.session import get_session_context
from app.modules.inventory.stock_order.lifecycle import register_source_document_handler
from app.modules.inventory.stock_order.schemas import OrderCreate, OrderLineWrite
from app.modules.inventory.stock_order.service import service as stock_order_service
from app.modules.inventory.warehouse.repository import warehouse_repository

from .models import CanIngredientProfile, CanProcurementPlan, CanRecipe, CanRecipeIngredient
from .ingredient_analysis import confirm_analysis_selection
from .ingredient_materials import ingredient_material_items
from .nutrition import (
    AGE_GROUP,
    NUTRIENT_KEYS,
    SLOT_RULES,
    STANDARD_CODE,
    compliance,
    d,
    day_student_target,
    decimal_json,
    gross_purchase_kg,
    meal_target,
    recipe_nutrients,
    standard_payload,
    weighted_daily_target,
)
from .optimizer import ALGORITHM_VERSION, MAX_PORTION_FACTOR, meal_energy_capacity_issues, resize_dish
from .planning_worker import run_menu_optimization
from .repository import repository
from .purchase_units import PACKAGE_UNIT_CODES, purchase_quantity, stock_unit_weight
from .planning_repository import digest, planning_repository
from .schemas import (
    CreateInboundWrite,
    DailyProcurementGenerate,
    IngredientProfileListQuery,
    IngredientProfileWrite,
    NutritionOptimizeWrite,
    PlanGenerate,
    PlanListQuery,
    PlanMenuUpdate,
    ProcurementBatchUpdate,
    RecipeBatchConfirmWrite,
    RecipeListQuery,
    RecipeWrite,
)


NUTRIENT_REQUIRED_FIELDS = set(NUTRIENT_KEYS)
SLOT_LABELS = {
    "staple": "主食",
    "big_meat": "大荤",
    "secondary_meat": "二荤",
    "vegetable": "小菜",
    "soup": "营养汤",
    "breakfast": "早餐",
}


def _json_model(row) -> dict[str, Any]:
    data: dict[str, Any] = {}
    for key in type(row).model_fields:
        value = getattr(row, key)
        if isinstance(value, Decimal):
            value = str(value)
        elif isinstance(value, UUID):
            value = str(value)
        elif hasattr(value, "isoformat"):
            value = value.isoformat()
        data[key] = value
    return data


def _profile_json(profile: CanIngredientProfile | None) -> dict[str, Any]:
    if profile is None:
        return {}
    return {key: getattr(profile, key) for key in CanIngredientProfile.model_fields}


class CanteenService:
    @staticmethod
    def _day_nutrition_passed(day):
        return bool(day.get("compliance", {}).get("passed")) and all(
            meal.get("compliance", {}).get("passed", False) for meal in day.get("meals", [])
        )

    @classmethod
    def _nutrition_passed(cls, snapshot):
        return bool((snapshot or {}).get("overall_passed")) and all(
            cls._day_nutrition_passed(day) for day in (snapshot or {}).get("days", [])
        )

    async def _budget_locked_plan(self, session, plan_id, current_user, *, action):
        # 先鉴权，再按组织串行化，最后锁行；日采购和来源菜谱保持一致锁顺序。
        plan = await repository.plan(session, plan_id, current_user, action=action)
        if plan is None:
            return None
        await repository.lock_official_plan_period(session, plan.org_id)
        return await repository.plan(session, plan_id, current_user, action=action, for_update=True)

    async def planning_task_org(self, kind, payload, current_user, plan_id=None):
        """任务入队前校验原有动作范围，轮询仍按同一组织重新校验。"""
        async with get_session_context() as session:
            if kind == "generate":
                warehouse = await repository.warehouse(session, payload.warehouse_id) if payload.warehouse_id else None
                if warehouse is None:
                    raise AppException("请选择有效的食堂仓库")
                return resolve_write_org_id(current_user, warehouse.org_id, "canteen_plan:create")
            plan = await repository.plan(session, plan_id, current_user, action="update")
            if plan is None:
                raise AppException("采购计划不存在", status_code=404)
            return plan.org_id

    @staticmethod
    def _plan_fingerprint(plan):
        fields = ("id", "org_id", "source_plan_id", "status_code", "updated_at", "menu_snapshot", "procurement_snapshot",
                  "nutrition_snapshot", "generation_config", "budget_amount", "estimated_amount", "warehouse_id",
                  "inbound_order_ids", "start_date", "end_date", "default_student_male_count",
                  "default_student_female_count", "default_staff_count")
        return digest({key: getattr(plan, key, None) for key in fields})

    @staticmethod
    def _resource_fingerprint(details, prices, costs):
        return digest({"details": sorted(details, key=lambda row: row["id"]),
                       "prices": {str(key): value for key, value in prices.items()},
                       "costs": {str(key): value for key, value in costs.items()}})

    async def _optimize(self, *args, target_dates=None, on_progress=None, generation=False, reduce_cost=None):
        def progress(done, total, day):
            if on_progress:
                on_progress(10 + int(75 * done / max(total, 1)), f"正在优化 {day}（{done}/{total} 天）")
        return await run_menu_optimization(*args, target_dates=target_dates,
                                           on_progress=progress, generation=generation, reduce_cost=reduce_cost)

    async def recipe_dish_catalog(self) -> list[dict[str, Any]]:
        """向教育口味调研提供菜谱目录，不暴露配方和采购数据。"""
        async with get_session_context() as session:
            recipes = await repository.recipe_dish_catalog(session)
        return [
            {
                "recipe_id": recipe.id,
                "recipe_name": recipe.recipe_name,
                "meal_type": recipe.meal_type,
                "slot_type": recipe.slot_type,
                "cooking_method": recipe.cooking_method,
                "remark": recipe.remark,
                "is_formula_confirmed": recipe.is_formula_confirmed,
                "is_active": recipe.is_active and recipe.deleted_at is None,
                "is_deleted": recipe.deleted_at is not None,
            }
            for recipe in recipes
        ]

    async def meal_menu(
        self,
        *,
        org_id: UUID,
        service_date: date,
        meal_type_code: str,
        session=None,
        for_update: bool = False,
        audience: str = "student",
    ) -> dict[str, Any]:
        """返回指定组织、日期和餐次的菜单，默认仅学生，audience=all 可读取全餐次食品。

        已确认、采购中和已完成计划是正式来源；草稿只作为候选。存在多个
        同级来源时不猜测使用哪一份，交由前端提示用户先整理计划。调用方先
        校验业务权限和组织范围；提交场景传入同一事务 session 并锁定来源计划。
        """
        if session is None:
            async with get_session_context() as owned_session:
                plans = await repository.plans_covering_date(owned_session, org_id, service_date)
        else:
            plans = await repository.plans_covering_date(session, org_id, service_date, for_update=for_update)

        candidates: list[dict[str, Any]] = []
        for plan in plans:
            dishes: list[dict[str, Any]] = []
            seen_recipe_ids: set[str] = set()
            for day in plan.menu_snapshot or []:
                if str(day.get("date")) != service_date.isoformat():
                    continue
                for meal in day.get("meals") or []:
                    if meal.get("meal_type") != meal_type_code:
                        continue
                    for dish in meal.get("dishes") or []:
                        if audience != "all" and dish.get("audience", "both") not in (audience, "both"):
                            continue
                        recipe_id = str(dish.get("recipe_id") or "").strip()
                        if not recipe_id or recipe_id in seen_recipe_ids:
                            continue
                        try:
                            parsed_recipe_id = UUID(recipe_id)
                        except ValueError:
                            continue
                        seen_recipe_ids.add(recipe_id)
                        dishes.append(
                            {
                                "recipe_id": parsed_recipe_id,
                                "recipe_name": str(dish.get("recipe_name") or "").strip(),
                                "slot_type": str(dish.get("slot_type") or "").strip(),
                            }
                        )
            if dishes:
                candidates.append(
                    {
                        "plan_id": plan.id,
                        "plan_no": plan.plan_no,
                        "plan_name": plan.plan_name,
                        "status_code": plan.status_code,
                        "dishes": dishes,
                    }
                )

        official = [
            item
            for item in candidates
            if item["status_code"] in ("confirmed", "purchasing", "completed")
        ]
        drafts = [item for item in candidates if item["status_code"] == "draft"]
        selected = official if official else drafts
        if len(selected) > 1:
            source = "ambiguous"
        elif official:
            source = "official"
        elif drafts:
            source = "draft"
        else:
            source = "none"
        return {
            "source_code": source,
            "plan": selected[0] if len(selected) == 1 else None,
            "candidate_count": len(selected),
        }

    async def ingredient_list(self, query: IngredientProfileListQuery) -> dict[str, Any]:
        async with get_session_context() as session:
            total, rows = await repository.ingredient_list(session, query)
            items = []
            for profile, item, category_name in rows:
                data = _json_model(profile)
                data.update(
                    item_no=item.item_no,
                    item_name=item.item_name,
                    unit_code=item.unit_code,
                    item_unit_price=str(item.unit_price) if item.unit_price is not None else None,
                    item_category_name=category_name,
                )
                items.append(data)
            return {"items": items, "total": total, "page": query.page, "page_size": query.page_size}

    async def ingredient_save(
        self, profile_id: UUID | None, payload: IngredientProfileWrite, current_user: AuthenticatedUser
    ) -> dict[str, Any]:
        async with get_session_context() as session:
            if payload.analysis_selection is not None:
                selection = payload.analysis_selection
                _, item = await confirm_analysis_selection(
                    session, current_user, payload.item_id, profile_id, selection.source_url, payload.food_category,
                    version=selection.analysis_version,
                )
            else:
                item = await repository.item(session, payload.item_id)
            if item is None:
                raise AppException("物料不存在", status_code=status.HTTP_400_BAD_REQUEST)
            row = await repository.ingredient_by_id(session, profile_id, lock=True) if profile_id else await repository.ingredient_by_item(session, payload.item_id)
            if profile_id and row is None:
                raise AppException("食材档案不存在", status_code=404)
            if not profile_id and row is not None:
                raise AppException("该物料已维护食材档案，请在列表中维护", status_code=409)
            if row is not None and payload.expected_updated_at is not None and row.updated_at != payload.expected_updated_at:
                raise AppException("食材档案已被修改，请刷新后核对并保存", status_code=409)
            if row is None or row.item_id != payload.item_id:
                permission_key = "canteen_ingredient:update" if profile_id else "canteen_ingredient:create"
                candidates = await ingredient_material_items(
                    session, current_user, item_ids={payload.item_id}, permission_key=permission_key,
                )
                if not candidates:
                    raise AppException("请选择数据范围内分类为“食堂食材”的启用物料")
            data = payload.model_dump()
            if row is not None:
                for field in ("edible_rate", "loss_rate", "purchase_rounding_jin"):
                    if field not in payload.model_fields_set:
                        data[field] = getattr(row, field)
            if data["stock_unit_to_kg"] is None:
                data["stock_unit_to_kg"] = (
                    row.stock_unit_to_kg if row is not None and row.item_id == payload.item_id
                    else stock_unit_weight(item.unit_code, item.specification, getattr(item, "unit_weight_kg", None))
                )
            if data["stock_unit_to_kg"] is None:
                raise AppException("请填写一个库存基本单位折合多少千克", status_code=422)
            if row is None or row.item_id != payload.item_id:
                data["is_whole_package_purchase"] = item.unit_code in PACKAGE_UNIT_CODES
            complete = all(data.get(key) is not None for key in NUTRIENT_REQUIRED_FIELDS)
            data["is_nutrition_complete"] = complete
            if row is None:
                row = CanIngredientProfile(**data, created_by=current_user.user_id, updated_by=current_user.user_id)
            else:
                if row.item_id != payload.item_id and await repository.ingredient_by_item(session, payload.item_id):
                    raise AppException("该物料已维护食材档案", status_code=status.HTTP_409_CONFLICT)
                for key, value in data.items():
                    setattr(row, key, value)
                row.updated_at = utc_now()
                row.updated_by = current_user.user_id
            await repository.save_ingredient(session, row)
            await session.commit()
            return _json_model(row)

    async def ingredient_delete(self, profile_id: UUID, current_user: AuthenticatedUser) -> None:
        async with get_session_context() as session:
            profile = await repository.ingredient_for_delete(session, profile_id, current_user)
            if profile is None:
                raise AppException("食材营养档案不存在或不在删除范围内", status_code=status.HTTP_404_NOT_FOUND)
            if await repository.ingredient_has_recipe_reference(session, profile.item_id):
                raise AppException("该食材已被菜谱配方引用，请先调整相关配方", status_code=status.HTTP_409_CONFLICT)
            profile.deleted_at = profile.updated_at = utc_now()
            profile.deleted_by = profile.updated_by = current_user.user_id
            await repository.save_ingredient(session, profile)
            await session.commit()

    async def recipe_list(self, query: RecipeListQuery) -> dict[str, Any]:
        async with get_session_context() as session:
            total, recipes = await repository.recipe_list(session, query)
            details = await self._recipe_details(session, recipes)
            return {"items": details, "total": total, "page": query.page, "page_size": query.page_size}

    async def recipe_detail(self, recipe_id: UUID) -> dict[str, Any]:
        async with get_session_context() as session:
            row = await repository.recipe(session, recipe_id)
            if row is None:
                raise AppException("菜谱不存在", status_code=status.HTTP_404_NOT_FOUND)
            return (await self._recipe_details(session, [row]))[0]

    async def _recipe_details(self, session, recipes: list[CanRecipe]) -> list[dict[str, Any]]:
        ingredients = await repository.recipe_ingredients(session, {row.id for row in recipes})
        grouped: dict[UUID, list[dict[str, Any]]] = defaultdict(list)
        for line, item, profile in ingredients:
            grouped[line.recipe_id].append(
                {
                    **_json_model(line),
                    "item_no": item.item_no,
                    "item_name": item.item_name,
                    "unit_code": item.unit_code,
                    "profile": _profile_json(profile),
                }
            )
        result = []
        for recipe in recipes:
            data = _json_model(recipe)
            data["ingredients"] = grouped.get(recipe.id, [])
            nutrients, missing = recipe_nutrients(grouped.get(recipe.id, []))
            data["nutrition_per_serving"] = {key: decimal_json(value) for key, value in nutrients.items()}
            data["missing_nutrition_items"] = missing
            result.append(data)
        return result

    async def recipe_save(
        self, recipe_id: UUID | None, payload: RecipeWrite, current_user: AuthenticatedUser
    ) -> dict[str, Any]:
        async with get_session_context() as session:
            item_ids = {line.item_id for line in payload.ingredients}
            # 与配方导入保持一致，先锁关联物料，再处理菜谱和营养档案。
            items = await repository.items_by_ids(session, item_ids, lock_reference=True)
            recipe = await repository.recipe(session, recipe_id, for_update=True) if recipe_id else None
            if recipe_id and recipe is None:
                raise AppException("菜谱不存在", status_code=status.HTTP_404_NOT_FOUND)
            if item_ids - items.keys():
                raise AppException("菜谱包含不存在的食材", status_code=status.HTTP_400_BAD_REQUEST)
            profiles = {
                profile.item_id: profile for profile, _ in await repository.all_ingredient_rows(
                    session, active_only=False, item_ids=item_ids, lock=True,
                )
            }
            if payload.is_formula_confirmed:
                inactive_items = [item.item_name for item in items.values() if not item.is_active]
                if inactive_items:
                    raise AppException(
                        f"配方包含已停用物料，不能确认：{'、'.join(inactive_items)}",
                        status_code=status.HTTP_400_BAD_REQUEST,
                    )
                inactive_profiles = [
                    str(item_id)
                    for item_id in item_ids
                    if item_id in profiles and not profiles[item_id].is_active
                ]
                if inactive_profiles:
                    raise AppException("配方包含已停用食材档案，不能确认", status_code=status.HTTP_400_BAD_REQUEST)
                missing_profiles = [
                    str(item_id)
                    for item_id in item_ids
                    if item_id not in profiles or not profiles[item_id].is_nutrition_complete
                ]
                if missing_profiles:
                    raise AppException("配方包含营养数据不完整的食材，不能确认", status_code=status.HTTP_400_BAD_REQUEST)
                if not payload.ingredients:
                    raise AppException("配方没有食材，不能确认", status_code=status.HTTP_400_BAD_REQUEST)
            data = payload.model_dump(exclude={"ingredients"})
            if recipe is None:
                recipe = CanRecipe(**data, formula_source="manual" if payload.is_formula_confirmed else "system_reference", created_by=current_user.user_id, updated_by=current_user.user_id)
            else:
                for key, value in data.items():
                    setattr(recipe, key, value)
                recipe.updated_at = utc_now()
                recipe.updated_by = current_user.user_id
            lines = [
                CanRecipeIngredient(
                    recipe_id=recipe.id,
                    item_id=line.item_id,
                    net_quantity_g=line.net_quantity_g,
                    is_seasoning=line.is_seasoning,
                    sort_no=line.sort_no or index,
                    remark=line.remark,
                    created_by=current_user.user_id,
                    updated_by=current_user.user_id,
                )
                for index, line in enumerate(payload.ingredients, start=1)
            ]
            await repository.save_recipe(session, recipe, lines)
            await session.commit()
            return (await self._recipe_details(session, [recipe]))[0]

    async def recipe_delete(self, recipe_id: UUID, current_user: AuthenticatedUser) -> None:
        async with get_session_context() as session:
            recipe = await repository.recipe(session, recipe_id, for_update=True)
            if recipe is None:
                raise AppException("菜谱不存在", status_code=status.HTTP_404_NOT_FOUND)
            recipe.deleted_at = utc_now()
            recipe.deleted_by = current_user.user_id
            recipe.updated_at = utc_now()
            recipe.updated_by = current_user.user_id
            session.add(recipe)
            await session.commit()

    async def recipe_batch_confirm(
        self,
        payload: RecipeBatchConfirmWrite,
        current_user: AuthenticatedUser,
    ) -> dict[str, Any]:
        async with get_session_context() as session:
            requested_ids = set(payload.recipe_ids)
            recipes = await repository.recipes_by_ids(session, requested_ids, for_update=True)
            found_ids = {recipe.id for recipe in recipes}
            if found_ids != requested_ids:
                raise AppException("部分菜谱不存在或已删除，请刷新后重试", status_code=status.HTTP_404_NOT_FOUND)

            lines = await repository.raw_recipe_ingredients(session, requested_ids)
            grouped: dict[UUID, list[CanRecipeIngredient]] = defaultdict(list)
            for line in lines:
                grouped[line.recipe_id].append(line)
            item_ids = {line.item_id for line in lines}
            items = await repository.items_by_ids(session, item_ids)
            profiles = {
                profile.item_id: profile
                for profile, _ in await repository.all_ingredient_rows(session, active_only=False)
                if profile.item_id in item_ids
            }

            failures: list[str] = []
            for recipe in recipes:
                recipe_lines = grouped.get(recipe.id, [])
                reasons: list[str] = []
                if not recipe.is_active:
                    reasons.append("菜谱已停用")
                if not recipe_lines:
                    reasons.append("没有配方食材")
                for line in recipe_lines:
                    item = items.get(line.item_id)
                    profile = profiles.get(line.item_id)
                    if item is None:
                        reasons.append("包含不存在或已删除的物料")
                    elif not item.is_active:
                        reasons.append(f"物料「{item.item_name}」已停用")
                    if profile is None:
                        reasons.append("包含未维护食材档案的物料")
                    elif not profile.is_active:
                        reasons.append("包含已停用食材档案")
                    elif not profile.is_nutrition_complete:
                        reasons.append("包含营养数据不完整的食材")
                if reasons:
                    failures.append(f"{recipe.recipe_name}：{'、'.join(dict.fromkeys(reasons))}")

            if failures:
                detail = "；".join(failures[:10])
                if len(failures) > 10:
                    detail += f"；另有{len(failures) - 10}个菜谱未通过"
                raise AppException(f"批量校准未通过：{detail}", status_code=status.HTTP_400_BAD_REQUEST)

            changed = 0
            for recipe in recipes:
                if not recipe.is_formula_confirmed:
                    recipe.is_formula_confirmed = True
                    recipe.updated_at = utc_now()
                    recipe.updated_by = current_user.user_id
                    session.add(recipe)
                    changed += 1
            await session.commit()
            return {
                "selected_count": len(recipes),
                "confirmed_count": changed,
                "already_confirmed_count": len(recipes) - changed,
            }

    async def options(self, current_user: AuthenticatedUser, *, archive_kind: str | None = None) -> dict[str, Any]:
        async with get_session_context() as session:
            ingredients = (
                await repository.all_ingredient_rows(session, active_only=False)
                if archive_kind is None or (
                    archive_kind == "recipes" and any(
                        key in current_user.permissions for key in ("canteen_recipe:create", "canteen_recipe:update")
                    )
                ) else []
            )
            material_items = (
                await ingredient_material_items(session, current_user)
                if "canteen_ingredient:create" in current_user.permissions else []
            )
            confirmed_recipes = await repository.all_recipes(session, confirmed_only=True) if archive_kind is None else []
            recipe_options = await self._recipe_details(session, confirmed_recipes) if archive_kind is None else []
            return {
                "standard": standard_payload(),
                "auto_menu_rules": [
                    {
                        "meal_type": meal_type,
                        "slot_type": slot_type,
                        "dish_count": rule.count,
                        "default_selection_ratio": decimal_json(rule.selection_ratio, "0.0001"),
                        "slot_label": SLOT_LABELS[slot_type],
                    }
                    for meal_type, rules in SLOT_RULES.items()
                    for slot_type, rule in rules.items()
                ],
                "warehouses": await repository.warehouses(session, current_user) if archive_kind is None else [],
                "ingredients": [
                    {
                        "profile_id": str(profile.id),
                        "item_id": str(item.id),
                        "item_no": item.item_no,
                        "item_name": item.item_name,
                        "unit_code": item.unit_code,
                        "food_category": profile.food_category,
                        "nutrition_complete": profile.is_nutrition_complete,
                        "is_active": profile.is_active and item.is_active,
                    }
                    for profile, item in ingredients
                ],
                "material_items": [
                    {
                        "item_id": str(item.id),
                        "item_no": item.item_no,
                        "item_name": item.item_name,
                        "unit_code": item.unit_code,
                        "stock_unit_to_kg": decimal_json(weight, "0.000001") if weight is not None else None,
                        "unit_price": str(item.unit_price) if item.unit_price is not None else None,
                    }
                    for item in material_items
                    for weight in [stock_unit_weight(item.unit_code, getattr(item, "specification", None), getattr(item, "unit_weight_kg", None))]
                ],
                "recipe_options": [
                    {
                        "id": recipe["id"],
                        "recipe_name": recipe["recipe_name"],
                        "meal_type": recipe["meal_type"],
                        "slot_type": recipe["slot_type"],
                        "target_group": recipe["target_group"],
                        "nutrition_per_serving": recipe["nutrition_per_serving"],
                    }
                    for recipe in recipe_options
                ],
                "slot_labels": SLOT_LABELS,
            }

    async def plan_list(self, query: PlanListQuery, current_user: AuthenticatedUser) -> dict[str, Any]:
        async with get_session_context() as session:
            total, rows = await repository.plan_list(session, query, current_user)
            changed = False
            for plan in rows:
                if plan.status_code in ("purchasing", "completed"):
                    changed = await self._refresh_inbound(session, plan) or changed
            if changed:
                await session.commit()
                if query.status_code in ("purchasing", "completed"):
                    total, rows = await repository.plan_list(session, query, current_user)
            daily_plans = await repository.daily_plans_for_sources(
                session, rows, current_user, action="list",
            )
            execution_statuses = await self._execution_statuses(session, rows, daily_plans)
            return {
                "items": [
                    {**self._plan_summary(row), "procurement_execution_status_code": execution_statuses[row.id]}
                    for row in rows
                ],
                "total": total,
                "page": query.page,
                "page_size": query.page_size,
            }

    async def _execution_statuses(
        self, session, plans: list[CanProcurementPlan], daily_plans: list[CanProcurementPlan],
    ) -> dict[UUID, str]:
        """复用库存公开统计，批量计算单据执行状态及周期内日采购的汇总状态。"""
        all_plans = {row.id: row for row in [*plans, *daily_plans]}
        order_stats = await stock_order_service.source_document_order_stats_in_session(
            session, source_doc_type_code="canteen_plan", source_doc_ids=set(all_plans),
        )
        result = {
            key: self._procurement_execution_status(row, order_stats.get(key))
            for key, row in all_plans.items()
        }
        by_source: dict[UUID, list[CanProcurementPlan]] = defaultdict(list)
        for row in daily_plans:
            if row.source_plan_id is not None:
                by_source[row.source_plan_id].append(row)
        for plan in plans:
            if plan.source_plan_id is None:
                result[plan.id] = self._daily_execution_status(
                    plan, by_source.get(plan.id, []), result, fallback=result[plan.id],
                )
        return result

    @staticmethod
    def _daily_execution_status(
        source: CanProcurementPlan, daily_plans: list[CanProcurementPlan],
        statuses: dict[UUID, str], *, fallback: str,
    ) -> str:
        # 取消/软删除不计入有效进度；缺少尚未生成的供餐日期时不能提前算整周完成。
        active = [
            row for row in daily_plans
            if row.status_code != "cancelled" and row.deleted_at is None
        ]
        if not active:
            return fallback
        states = {statuses[row.id] for row in active}
        start, end = source.start_date.isoformat(), source.end_date.isoformat()
        expected_dates = {
            str(day.get("date")) for day in source.menu_snapshot or []
            if day.get("meals") and start <= str(day.get("date")) <= end
        }
        completed_dates = {row.start_date.isoformat() for row in active if statuses[row.id] == "completed"}
        if states == {"completed"} and expected_dates and expected_dates <= completed_dates:
            return "completed"
        if states & {"completed", "partially_received"}:
            return "partially_received"
        if "purchasing" in states:
            return "purchasing"
        if "reversed" in states:
            return "reversed"
        if "voided" in states:
            return "voided"
        return "not_started"

    def _procurement_execution_status(
        self,
        row: CanProcurementPlan,
        order_stats: dict[str, int] | None = None,
    ) -> str:
        has_confirmed_inbound = any(
            d(line.get("inbound_kg")) > 0 for line in row.procurement_snapshot or []
        )
        if row.status_code == "completed":
            return "completed"
        if row.status_code == "purchasing":
            return "partially_received" if has_confirmed_inbound else "purchasing"
        stats = order_stats or {}
        if stats.get("confirmed_reversal_count", 0) > 0 and not has_confirmed_inbound:
            return "reversed"
        if (
            stats.get("original_count", 0) > 0
            and stats.get("active_original_count", 0) == 0
        ):
            return "voided"
        if stats.get("active_original_count", 0) > 0:
            return "partially_received" if has_confirmed_inbound else "purchasing"
        return "not_started"

    def _plan_summary(
        self,
        row: CanProcurementPlan,
        order_stats: dict[str, int] | None = None,
    ) -> dict[str, Any]:
        return {
            "id": str(row.id),
            "org_id": str(row.org_id),
            "plan_no": row.plan_no,
            "plan_name": row.plan_name,
            "source_plan_id": str(row.source_plan_id) if row.source_plan_id else None,
            "start_date": row.start_date.isoformat(),
            "end_date": row.end_date.isoformat(),
            "status_code": row.status_code,
            "procurement_execution_status_code": self._procurement_execution_status(
                row,
                order_stats,
            ),
            "budget_amount": str(row.budget_amount),
            "estimated_amount": str(row.estimated_amount),
            "budget_remaining": str(Decimal(row.budget_amount) - Decimal(row.estimated_amount)),
            "student_count": row.default_student_male_count + row.default_student_female_count,
            "staff_count": row.default_staff_count,
            "nutrition_passed": self._nutrition_passed(row.nutrition_snapshot),
            "procurement_line_count": len(row.procurement_snapshot or []),
            "created_at": row.created_at.isoformat(),
            "updated_at": row.updated_at.isoformat(),
        }

    async def plan_detail(self, plan_id: UUID, current_user: AuthenticatedUser) -> dict[str, Any]:
        async with get_session_context() as session:
            plan = await repository.plan(session, plan_id, current_user, action="detail")
            if plan is None:
                raise AppException("采购计划不存在", status_code=status.HTTP_404_NOT_FOUND)
            await self._refresh_inbound(session, plan)
            daily_plans = await repository.daily_plans_for_sources(
                session, [plan], current_user, action="detail",
            )
            execution_statuses = await self._execution_statuses(session, [plan], daily_plans)
            await session.commit()
            data = self._plan_detail_json(plan)
            data["procurement_execution_status_code"] = execution_statuses[plan.id]
            if plan.source_plan_id is None:
                data["daily_plans"] = [
                    {**self._plan_summary(row), "procurement_execution_status_code": execution_statuses[row.id]}
                    for row in daily_plans
                ]
            return data

    def _plan_detail_json(
        self,
        plan: CanProcurementPlan,
        order_stats: dict[str, int] | None = None,
    ) -> dict[str, Any]:
        data = _json_model(plan)
        if data.get("nutrition_snapshot"):
            snapshot = deepcopy(data["nutrition_snapshot"])
            for day in snapshot.get("days", []):
                day.setdefault("compliance", {})["passed"] = self._day_nutrition_passed(day)
            snapshot["overall_passed"] = self._nutrition_passed(snapshot)
            if not snapshot["overall_passed"] and not snapshot.get("warning"):
                snapshot["warning"] = "每日或餐次营养校验未通过，请调整菜谱并重新计算。"
            data["nutrition_snapshot"] = snapshot
        data["budget_remaining"] = str(Decimal(plan.budget_amount) - Decimal(plan.estimated_amount))
        data["procurement_execution_status_code"] = self._procurement_execution_status(
            plan,
            order_stats,
        )
        return data

    async def _planning_resources(self, session):
        recipes = await repository.all_recipes(session, confirmed_only=True)
        if not recipes:
            raise AppException(
                "没有已确认的菜谱配方，请先在菜谱库确认参考配方",
                status_code=status.HTTP_400_BAD_REQUEST,
            )
        recipe_details = await self._recipe_details(session, recipes)
        details_by_id = {UUID(item["id"]): item for item in recipe_details}
        used_items = {
            UUID(line["item_id"])
            for recipe in recipe_details
            for line in recipe["ingredients"]
        }
        profiles, prices = await self._ingredient_resources(session, used_items)
        return (
            recipes, recipe_details, details_by_id, profiles, prices,
            self._recipe_costs(recipe_details, prices),
        )

    async def _ingredient_resources(self, session, used_items: set[UUID]):
        profiles = {
            profile.item_id: (profile, item)
            for profile, item in await repository.all_ingredient_rows(session)
        }
        price_data = await repository.price_data(session, used_items)
        prices: dict[UUID, tuple[Decimal | None, str]] = {}
        for item_id, (profile, item) in profiles.items():
            price_row = price_data.get(item_id, {})
            candidates = [
                (profile.manual_purchase_price, "手工采购价"),
                (price_row.get("latest"), "最近采购入库价"),
                (price_row.get("average"), "库存加权平均价"),
                (item.unit_price, "物料参考价"),
            ]
            prices[item_id] = next(
                ((Decimal(value), source) for value, source in candidates if value is not None),
                (None, "缺少价格"),
            )
        return profiles, prices

    @staticmethod
    def _daily_menu(source: CanProcurementPlan, payload: DailyProcurementGenerate):
        day = next((row for row in source.menu_snapshot if row["date"] == payload.purchase_date.isoformat()), None)
        if day is None:
            raise AppException("采购日期没有已排定的菜谱", status_code=400)
        original_meals = {meal["meal_type"] for meal in day["meals"]}
        if {row.meal_type for row in payload.headcounts} != original_meals:
            raise AppException("请填写当天菜谱的全部餐次人数，不供餐的餐次填写零", status_code=400)
        counts = {row.meal_type: row for row in payload.headcounts}
        result = deepcopy(day)
        meals = []
        for meal in result["meals"]:
            row = counts[meal["meal_type"]]
            meal.update(student_male_count=row.student_male_count, student_female_count=row.student_female_count, staff_count=row.staff_count)
            if row.student_male_count + row.student_female_count + row.staff_count == 0:
                continue
            for dish in meal["dishes"]:
                audience = dish.get("audience", "both")
                students = row.student_male_count + row.student_female_count
                ratio = d(dish["selection_ratio"])
                dish["student_servings"] = decimal_json(Decimal(students) * ratio if audience in ("student", "both") else Decimal("0"))
                dish["staff_servings"] = decimal_json(Decimal(row.staff_count) * ratio if audience in ("staff", "both") else Decimal("0"))
            # 分人群菜谱不能用教职工菜品替代新增的学生供餐，反之亦然。
            for audience, count in (("student", row.student_male_count + row.student_female_count), ("staff", row.staff_count)):
                if count and not any(dish.get("audience", "both") in (audience, "both") for dish in meal["dishes"]):
                    raise AppException("当天菜谱缺少对应就餐人群的菜品，请先调整周期菜谱", status_code=400)
            meals.append(meal)
        result["meals"] = meals
        return [result]

    async def generate_daily_procurement(self, plan_id: UUID, payload: DailyProcurementGenerate, current_user: AuthenticatedUser):
        async with get_session_context() as session:
            source = await self._budget_locked_plan(session, plan_id, current_user, action="detail")
            if source is None:
                raise AppException("菜谱计划不存在", status_code=404)
            resolve_write_org_id(current_user, source.org_id, "canteen_plan:create")
            if source.source_plan_id or source.status_code != "confirmed" or source.inbound_order_ids:
                raise AppException("请使用已确认且未整单采购的周期菜谱生成日采购计划", status_code=409)
            if not self._nutrition_passed(source.nutrition_snapshot):
                raise AppException("来源周期菜谱尚未通过营养校验，请先撤回并调整菜谱", status_code=409)
            warehouse = await repository.warehouse(session, source.warehouse_id) if source.warehouse_id else None
            if warehouse is None or warehouse.org_id != source.org_id:
                raise AppException("菜谱计划的食堂仓库不可用或组织不一致", status_code=400)
            plan = await repository.active_daily_plan(session, org_id=source.org_id, warehouse_id=warehouse.id, purchase_date=payload.purchase_date)
            if plan:
                if plan.source_plan_id != source.id or plan.status_code != "draft" or plan.inbound_order_ids:
                    raise AppException("当天已有日采购计划，请查看原计划；只有未关联入库单的草稿可以重新生成", status_code=409)
                if not payload.replace_draft:
                    raise AppException("当天已有日采购草稿，请确认后重新生成", status_code=409)
                if "canteen_plan:update" not in current_user.permissions:
                    raise AppException("缺少修改日采购草稿的权限", status_code=403)
                allowed = await repository.plan(session, plan.id, current_user, action="update")
                if allowed is None:
                    raise AppException("无权重新生成当天采购草稿", status_code=403)
                resolve_write_org_id(current_user, plan.org_id, "canteen_plan:update")
            menu = self._daily_menu(source, payload)
            used_items = {UUID(line["item_id"]) for day in menu for meal in day["meals"] for dish in meal["dishes"] for line in dish.get("ingredients", [])}
            profiles, prices = await self._ingredient_resources(session, used_items)
            procurement, estimated = await self._aggregate_procurement(session, menu, profiles, prices, warehouse.id, use_snapshot=True)
            if estimated > payload.budget_amount:
                raise AppException(f"当天预计采购金额 {estimated} 元，超过日预算 {payload.budget_amount} 元", status_code=409)
            await self._check_daily_period_budget(session, source, estimated, exclude_plan_id=plan.id if plan else None)
            generation = PlanGenerate(plan_name=source.plan_name, start_date=payload.purchase_date, end_date=payload.purchase_date,
                                      budget_amount=payload.budget_amount, headcounts=payload.headcounts, include_weekends=True)
            if plan is None:
                plan = CanProcurementPlan(
                    source_plan_id=source.id, org_id=source.org_id, warehouse_id=warehouse.id,
                    plan_no=f"CP{local_now().strftime('%Y%m%d')}{str(uuid7())[-6:].upper()}",
                    plan_name=f"{payload.purchase_date.isoformat()} 日采购 · {source.plan_name}"[:128],
                    start_date=payload.purchase_date, end_date=payload.purchase_date,
                    budget_amount=payload.budget_amount, standard_code=source.standard_code,
                    standard_age_group=source.standard_age_group, created_by=current_user.user_id,
                )
            peak = max(payload.headcounts, key=lambda row: row.student_male_count + row.student_female_count)
            plan.default_student_male_count = peak.student_male_count
            plan.default_student_female_count = peak.student_female_count
            plan.default_staff_count = max(row.staff_count for row in payload.headcounts)
            plan.budget_amount = payload.budget_amount
            plan.menu_snapshot = menu
            plan.procurement_snapshot = procurement
            plan.estimated_amount = estimated
            plan.nutrition_snapshot = self._nutrition_summary(menu, generation)
            plan.generation_config = {"daily_procurement": True, "headcounts": [row.model_dump(mode="json") for row in payload.headcounts], "generated_at": utc_now().isoformat()}
            plan.updated_at = utc_now()
            plan.updated_by = current_user.user_id
            await repository.save_plan(session, plan)
            await session.commit()
            return self._plan_detail_json(plan)

    async def _check_daily_period_budget(self, session, source, amount, *, exclude_plan_id=None):
        committed = await repository.daily_committed_amount(
            session, source_plan_id=source.id, org_id=source.org_id, exclude_plan_id=exclude_plan_id
        )
        remaining = Decimal(source.budget_amount) - committed
        if amount > remaining:
            raise AppException(
                f"周期预算剩余 {remaining} 元（其他日采购已占用 {committed} 元），"
                f"本次日采购需要 {amount} 元，超过周期总预算", status_code=409,
            )

    def _generation_payload_for_plan(
        self,
        plan: CanProcurementPlan,
        *,
        menu_rows: list[dict[str, Any]] | None = None,
    ) -> PlanGenerate:
        headcounts = [
            {
                "date": day["date"],
                "meal_type": meal["meal_type"],
                "student_male_count": meal.get("student_male_count", 0),
                "student_female_count": meal.get("student_female_count", 0),
                "staff_count": meal.get("staff_count", 0),
            }
            for day in (plan.menu_snapshot or [])
            for meal in day.get("meals", [])
        ]
        stored_rules = (plan.generation_config or {}).get("auto_menu_rules") or []
        auto_menu_rules = [
            {
                "meal_type": row["meal_type"],
                "slot_type": row["slot_type"],
                "selection_ratio": row.get(
                    "selection_ratio", row.get("default_selection_ratio")
                ),
            }
            for row in stored_rules
            if row.get("selection_ratio", row.get("default_selection_ratio")) is not None
        ]
        return PlanGenerate(
            plan_name=plan.plan_name,
            start_date=plan.start_date,
            end_date=plan.end_date,
            budget_amount=plan.budget_amount,
            warehouse_id=plan.warehouse_id,
            default_student_male_count=plan.default_student_male_count,
            default_student_female_count=plan.default_student_female_count,
            default_staff_count=plan.default_staff_count,
            include_weekends=bool(
                (plan.generation_config or {}).get("include_weekends", False)
            ),
            headcounts=headcounts,
            auto_menu_rules=auto_menu_rules,
            menu_rows=menu_rows or [],
            remark=plan.remark,
        )

    @staticmethod
    def _nutrition_issue_labels(day: dict[str, Any]) -> list[str]:
        labels = {
            "energy_kcal": "能量",
            "protein_g": "蛋白质",
            "calcium_mg": "钙",
            "iron_mg": "铁",
            "zinc_mg": "锌",
            "vitamin_a_ug": "维生素A",
            "vitamin_b1_mg": "维生素B1",
            "vitamin_b2_mg": "维生素B2",
            "vitamin_c_mg": "维生素C",
            "dietary_fiber_g": "膳食纤维",
            "fat_energy_ratio": "脂肪供能比",
            "carbohydrate_energy_ratio": "碳水供能比",
        }
        result = []
        for key, item in (day.get("compliance", {}).get("items") or {}).items():
            if item.get("passed") is not False:
                continue
            label = labels.get(key, key)
            if item.get("min") is not None:
                direction = "偏低" if d(item.get("actual")) < d(item.get("min")) else "偏高"
            else:
                direction = "偏低" if d(item.get("ratio")) < 1 else "偏高"
            result.append(f"{label}{direction}")
        meal_labels = {"breakfast": "早餐", "lunch": "午餐", "dinner": "晚餐"}
        for meal in day.get("meals", []):
            result.extend(f"{meal_labels.get(meal['meal_type'], meal['meal_type'])}{label}"
                          for label in CanteenService._nutrition_issue_labels(meal))
        return result

    @staticmethod
    def _menu_changes(
        before: list[dict[str, Any]], after: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        changes: list[dict[str, Any]] = []
        for before_day, after_day in zip(before, after, strict=True):
            for before_meal, after_meal in zip(
                before_day.get("meals", []), after_day.get("meals", []), strict=True
            ):
                for before_dish, after_dish in zip(
                    before_meal.get("dishes", []),
                    after_meal.get("dishes", []),
                    strict=True,
                ):
                    recipe_changed = before_dish["recipe_id"] != after_dish["recipe_id"]
                    ratio_changed = d(before_dish.get("selection_ratio")) != d(
                        after_dish.get("selection_ratio")
                    )
                    portion_changed = d(before_dish.get("portion_factor", "1")) != d(after_dish.get("portion_factor", "1"))
                    if not recipe_changed and not ratio_changed and not portion_changed:
                        continue
                    changes.append(
                        {
                            "date": before_day["date"],
                            "meal_type": before_meal["meal_type"],
                            "slot_type": before_dish["slot_type"],
                            "before_recipe_name": before_dish["recipe_name"],
                            "after_recipe_name": after_dish["recipe_name"],
                            "before_selection_ratio": before_dish["selection_ratio"],
                            "after_selection_ratio": after_dish["selection_ratio"],
                            "before_portion_factor": before_dish.get("portion_factor", "1"),
                            "after_portion_factor": after_dish.get("portion_factor", "1"),
                        }
                    )
        return changes

    async def update_plan_menu(
        self,
        plan_id: UUID,
        payload: PlanMenuUpdate,
        current_user: AuthenticatedUser,
    ) -> dict[str, Any]:
        async with get_session_context() as session:
            plan = await repository.plan(
                session,
                plan_id,
                current_user,
                action="update",
                for_update=True,
            )
            if plan is None:
                raise AppException("采购计划不存在", status_code=status.HTTP_404_NOT_FOUND)
            if plan.status_code != "draft":
                raise AppException("只有草稿计划可以调整菜谱，请先撤回确认", status_code=status.HTTP_409_CONFLICT)
            if plan.source_plan_id:
                raise AppException("日采购沿用周期菜谱，请从周期菜谱重新生成日采购草稿", status_code=409)
            if plan.inbound_order_ids:
                raise AppException("计划已关联采购入库单，不能再调整菜谱", status_code=status.HTTP_409_CONFLICT)
            warehouse = await repository.warehouse(session, plan.warehouse_id) if plan.warehouse_id else None
            if warehouse is None:
                raise AppException("计划关联的食堂仓库不可用", status_code=status.HTTP_400_BAD_REQUEST)

            current_meal_keys = {
                (day["date"], meal["meal_type"])
                for day in (plan.menu_snapshot or [])
                for meal in day.get("meals", [])
            }
            submitted_meal_keys = {(row.date.isoformat(), row.meal_type) for row in payload.rows}
            if submitted_meal_keys != current_meal_keys:
                raise AppException(
                    "调整后的日期和餐次必须与原计划一致",
                    status_code=status.HTTP_400_BAD_REQUEST,
                )
            current_topology = Counter(
                (
                    day["date"],
                    meal["meal_type"],
                    dish.get("audience", "both"),
                    dish["slot_type"],
                )
                for day in (plan.menu_snapshot or [])
                for meal in day.get("meals", [])
                for dish in meal.get("dishes", [])
            )
            submitted_topology = Counter(
                (
                    row.date.isoformat(),
                    row.meal_type,
                    row.audience,
                    row.slot_type,
                )
                for row in payload.rows
            )
            if submitted_topology != current_topology:
                raise AppException(
                    "只能替换原计划中的菜品或调整选择比例，不能增删菜品类别和适用人群",
                    status_code=status.HTTP_400_BAD_REQUEST,
                )
            if any(row.date < plan.start_date or row.date > plan.end_date for row in payload.rows):
                raise AppException("调整菜谱的日期必须在计划周期内", status_code=status.HTTP_400_BAD_REQUEST)

            (
                recipes,
                _recipe_details,
                details_by_id,
                profiles,
                prices,
                recipe_costs,
            ) = await self._planning_resources(session)
            recipes_by_id = {recipe.id: recipe for recipe in recipes}
            missing_recipe_ids = {row.recipe_id for row in payload.rows} - set(recipes_by_id)
            if missing_recipe_ids:
                raise AppException(
                    "调整内容包含不存在、已停用或尚未校准的菜谱",
                    status_code=status.HTTP_400_BAD_REQUEST,
                )
            generation_payload = self._generation_payload_for_plan(
                plan,
                menu_rows=[
                    {
                        "date": row.date,
                        "meal_type": row.meal_type,
                        "audience": row.audience,
                        "slot_type": row.slot_type,
                        "recipe_name": recipes_by_id[row.recipe_id].recipe_name,
                        "selection_ratio": row.selection_ratio,
                        "portion_factor": row.portion_factor,
                    }
                    for row in payload.rows
                ],
            )
            menu = self._build_menu(
                generation_payload,
                recipes,
                details_by_id,
                recipe_costs,
                rotate=False,
            )
            forecast = None
            if (plan.generation_config or {}).get("nutrition_first"):
                procurement, estimated, forecast = await self._forecast_procurement(session, menu, profiles, prices, warehouse.id)
            else:
                procurement, estimated = await self._aggregate_procurement(session, menu, profiles, prices, warehouse.id, use_snapshot=True)
            if estimated > Decimal(plan.budget_amount):
                raise AppException(
                    f"调整后预计采购金额为 {estimated} 元，超过预算 {plan.budget_amount} 元",
                    status_code=status.HTTP_409_CONFLICT,
                )
            nutrition = self._nutrition_summary(menu, generation_payload)
            plan.menu_snapshot = menu
            plan.procurement_snapshot = procurement
            plan.nutrition_snapshot = nutrition
            plan.estimated_amount = estimated
            generation_config = dict(plan.generation_config or {})
            if forecast is not None:
                generation_config["daily_procurement_forecast"] = forecast
            generation_config.update(
                {
                    "menu_adjusted": True,
                    "menu_adjusted_at": utc_now().isoformat(),
                    "menu_adjusted_by": str(current_user.user_id),
                }
            )
            plan.generation_config = generation_config
            plan.updated_at = utc_now()
            plan.updated_by = current_user.user_id
            await repository.save_plan(session, plan)
            await session.commit()
            return self._plan_detail_json(plan)

    async def optimize_plan_nutrition(
        self,
        plan_id: UUID,
        payload: NutritionOptimizeWrite,
        current_user: AuthenticatedUser,
        *, on_progress=None,
    ) -> dict[str, Any]:
        async with get_session_context() as session:
            plan = await repository.plan(
                session,
                plan_id,
                current_user,
                action="update",
                for_update=payload.apply,
            )
            if plan is None:
                raise AppException("采购计划不存在", status_code=status.HTTP_404_NOT_FOUND)
            if plan.status_code != "draft":
                raise AppException(
                    "只有草稿计划可以智能优化，请先撤回确认",
                    status_code=status.HTTP_409_CONFLICT,
                )
            if plan.source_plan_id:
                raise AppException("日采购沿用周期菜谱，请从周期菜谱重新生成日采购草稿", status_code=409)
            if plan.inbound_order_ids:
                raise AppException(
                    "计划已关联采购入库单，不能再优化菜谱",
                    status_code=status.HTTP_409_CONFLICT,
                )
            warehouse = (
                await repository.warehouse(session, plan.warehouse_id)
                if plan.warehouse_id
                else None
            )
            if warehouse is None:
                raise AppException(
                    "计划关联的食堂仓库不可用",
                    status_code=status.HTTP_400_BAD_REQUEST,
                )

            available_dates = {day["date"] for day in (plan.menu_snapshot or [])}
            requested_dates = {value.isoformat() for value in payload.dates}
            unknown_dates = requested_dates - available_dates
            if unknown_dates:
                raise AppException(
                    "待优化日期不在当前计划周期内",
                    status_code=status.HTTP_400_BAD_REQUEST,
                )
            failed_dates = {
                day["date"]
                for day in (plan.nutrition_snapshot or {}).get("days", [])
                if not self._day_nutrition_passed(day)
            }
            target_dates = requested_dates or failed_dates
            if not target_dates:
                return {
                    "applied": False,
                    "can_apply": False,
                    "message": "当前计划所有日期均已达到营养参考范围，无需优化",
                    "summary": {
                        "target_date_count": 0,
                        "before_passed_count": len(available_dates),
                        "after_passed_count": len(available_dates),
                        "before_estimated_amount": str(plan.estimated_amount),
                        "after_estimated_amount": str(plan.estimated_amount),
                        "budget_remaining": str(
                            Decimal(plan.budget_amount) - Decimal(plan.estimated_amount)
                        ),
                    },
                    "changes": [],
                    "remaining_issues": [],
                    "plan": None,
                }

            (
                recipes,
                _recipe_details,
                details_by_id,
                profiles,
                prices,
                recipe_costs,
            ) = await self._planning_resources(session)
            generation_payload = self._generation_payload_for_plan(plan)
            resource_fingerprint = self._resource_fingerprint(_recipe_details, prices, recipe_costs)
            plan_fingerprint = self._plan_fingerprint(plan)
            cached = None
            if payload.apply and payload.preview_token:
                cached = await planning_repository.preview(current_user, str(payload.preview_token))
                if (cached["plan_fingerprint"] != plan_fingerprint
                        or cached["resource_fingerprint"] != resource_fingerprint
                        or cached["target_dates"] != sorted(target_dates)):
                    raise AppException("计划、配方或价格已变化，请重新生成优化预览", status_code=409)
                optimized_menu, optimization = cached["menu"], cached["optimization"]
            else:
                optimized_menu, optimization = await self._optimize(
                    plan.menu_snapshot or [], recipes, details_by_id, recipe_costs,
                    generation_payload, target_dates=target_dates, on_progress=on_progress, generation=True,
                )
            if on_progress:
                on_progress(90, "正在核算采购量、库存和预算")
            changes = self._menu_changes(plan.menu_snapshot or [], optimized_menu)
            nutrition = self._nutrition_summary(optimized_menu, generation_payload)
            forecast = None
            if (plan.generation_config or {}).get("nutrition_first"):
                procurement, estimated, forecast = await self._forecast_procurement(session, optimized_menu, profiles, prices, warehouse.id)
            else:
                procurement, estimated = await self._aggregate_procurement(session, optimized_menu, profiles, prices, warehouse.id, use_snapshot=True)
            if cached and digest(procurement) != cached["procurement_fingerprint"]:
                raise AppException("库存或采购条件已变化，请重新生成优化预览", status_code=409)
            before_days = {
                day["date"]: day
                for day in (plan.nutrition_snapshot or {}).get("days", [])
            }
            after_days = {
                day["date"]: day for day in nutrition.get("days", [])
            }
            before_passed = sum(
                self._day_nutrition_passed(before_days.get(date, {}))
                for date in target_dates
            )
            after_passed = sum(
                self._day_nutrition_passed(after_days.get(date, {}))
                for date in target_dates
            )
            diagnostics_by_date = {
                item["date"]: item
                for item in optimization.get("diagnostics", [])
            }
            remaining_issues = []
            for date in sorted(target_dates):
                if date not in after_days or after_days[date].get(
                    "compliance", {}
                ).get("passed", False):
                    continue
                diagnostic = diagnostics_by_date.get(date, {})
                diagnostic_status = diagnostic.get("status", "best_effort")
                if diagnostic_status == "no_alternative":
                    reason = "没有可替换的同类已校准菜谱，且当前比例没有可调空间"
                else:
                    reason = (
                        "已完成多步组合搜索和细粒度比例微调，但在本次有限搜索范围内"
                        "尚未找到完全达标方案；这不等同于菜谱库一定无解"
                    )
                remaining_issues.append(
                    {
                        "date": date,
                        "items": self._nutrition_issue_labels(after_days[date]),
                        "status": diagnostic_status,
                        "reason": reason,
                        "before_failed_count": diagnostic.get(
                            "before_failed_count"
                        ),
                        "after_failed_count": diagnostic.get("after_failed_count"),
                        "alternative_recipe_count": diagnostic.get(
                            "alternative_recipe_count"
                        ),
                    }
                )
            within_budget = estimated <= Decimal(plan.budget_amount)
            can_apply = bool(changes) and within_budget
            message = "已找到更优的菜谱组合，请核对优化预览"
            if not changes:
                if remaining_issues and all(
                    item["status"] == "no_alternative"
                    for item in remaining_issues
                ):
                    message = (
                        "当前未达标日期没有可替换的同类已校准菜谱，且比例没有可调空间；"
                        "请补充营养结构更合适的已校准菜谱"
                    )
                else:
                    message = (
                        "本次多步组合搜索未找到更优方案，这不代表菜谱库一定无可行解；"
                        "可手工调整或补充候选菜谱后重试"
                    )
            elif not within_budget:
                message = "优化方案超过周期预算，暂不能应用；请增加预算或补充低成本候选菜谱"
            elif remaining_issues:
                message = (
                    "方案已有改善，但仍有日期在本次有限搜索范围内未完全达标；"
                    "可先应用改进结果，再手工调整对应日期"
                )

            result = {
                "applied": False,
                "can_apply": can_apply,
                "message": message,
                "summary": {
                    "target_date_count": len(target_dates),
                    "before_passed_count": before_passed,
                    "after_passed_count": after_passed,
                    "before_estimated_amount": str(plan.estimated_amount),
                    "after_estimated_amount": str(estimated),
                    "budget_remaining": str(Decimal(plan.budget_amount) - estimated),
                    "algorithm_version": optimization["algorithm_version"],
                    "move_count": optimization["move_count"],
                },
                "changes": changes,
                "remaining_issues": remaining_issues,
                "plan": None,
            }
            if not payload.apply:
                if can_apply:
                    result["preview_token"] = await planning_repository.save_preview(current_user, {
                        "plan_fingerprint": plan_fingerprint, "resource_fingerprint": resource_fingerprint,
                        "target_dates": sorted(target_dates), "menu": optimized_menu, "optimization": optimization,
                        "procurement_fingerprint": digest(procurement),
                    })
                return result
            if not changes:
                raise AppException(message, status_code=status.HTTP_409_CONFLICT)
            if not within_budget:
                raise AppException(message, status_code=status.HTTP_409_CONFLICT)

            plan.menu_snapshot = optimized_menu
            plan.procurement_snapshot = procurement
            plan.nutrition_snapshot = nutrition
            plan.estimated_amount = estimated
            generation_config = dict(plan.generation_config or {})
            if forecast is not None:
                generation_config["daily_procurement_forecast"] = forecast
            generation_config.update(
                {
                    "nutrition_optimizer": {
                        **optimization,
                        "optimized_at": utc_now().isoformat(),
                        "optimized_by": str(current_user.user_id),
                        "target_dates": sorted(target_dates),
                    }
                }
            )
            plan.generation_config = generation_config
            plan.updated_at = utc_now()
            plan.updated_by = current_user.user_id
            await repository.save_plan(session, plan)
            await session.commit()
            result["applied"] = True
            result["plan"] = self._plan_detail_json(plan)
            return result

    async def generate_plan(self, payload: PlanGenerate, current_user: AuthenticatedUser, *, on_progress=None) -> dict[str, Any]:
        async with get_session_context() as session:
            warehouse = await repository.warehouse(session, payload.warehouse_id) if payload.warehouse_id else None
            if warehouse is None:
                raise AppException("请选择有效的食堂仓库", status_code=status.HTTP_400_BAD_REQUEST)
            org_id = resolve_write_org_id(current_user, warehouse.org_id, "canteen_plan:create")
            (
                recipes,
                _recipe_details,
                details_by_id,
                profiles,
                prices,
                recipe_costs,
            ) = await self._planning_resources(session)
            initial_optimization = {
                "algorithm_version": ALGORITHM_VERSION,
                "move_count": 0,
                "changed_dates": [],
                "skipped_reason": "导入菜谱保持用户指定内容" if payload.menu_rows else None,
            }
            candidates = []
            seen = set()
            for rotate in (True, False):
                optimization = dict(initial_optimization)
                menu = self._build_menu(payload, recipes, details_by_id, recipe_costs, rotate=rotate)
                if not payload.menu_rows:
                    capacity_issues = meal_energy_capacity_issues(menu, recipes, details_by_id)
                    if capacity_issues:
                        issue = capacity_issues[0]
                        meal_name = {"breakfast": "早餐", "lunch": "午餐", "dinner": "晚餐"}[issue["meal_type"]]
                        raise AppException(
                            f"当前配餐份数无法满足营养要求，未保存计划。{issue['date']} {meal_name}人均"
                            f"{issue['servings']:.2f}份；即使全部采用适用的最高能量配方并放大至"
                            f"{MAX_PORTION_FACTOR}倍，每人能量上限也只有 {issue['maximum_energy_kcal']:.2f} 千卡，"
                            f"低于该餐下限 {issue['minimum_energy_kcal']:.2f} 千卡。"
                            "请提高该餐的总份数（每道选择比例），或补充适用的配方；调整后仍需校验其他营养指标和预算。",
                            status_code=409,
                        )
                key = digest(menu)
                if key in seen:
                    continue
                seen.add(key)
                seed_nutrition = self._nutrition_summary(menu, payload)
                if seed_nutrition["overall_passed"]:
                    procurement, estimated, forecast = await self._forecast_procurement(session, menu, profiles, prices, warehouse.id)
                    candidates.append((menu, optimization, seed_nutrition, procurement, estimated, forecast))
                    if estimated <= payload.budget_amount or payload.menu_rows:
                        break
                if not payload.menu_rows:
                    reduce_cost = any(candidate[2]["overall_passed"] and candidate[4] > payload.budget_amount
                                      for candidate in candidates)
                    menu, optimization = await self._optimize(menu, recipes, details_by_id, recipe_costs,
                                                              payload, on_progress=on_progress, generation=True, reduce_cost=reduce_cost)
                nutrition = self._nutrition_summary(menu, payload)
                procurement, estimated, forecast = await self._forecast_procurement(
                    session, menu, profiles, prices, warehouse.id
                )
                candidates.append((menu, optimization, nutrition, procurement, estimated, forecast))
                if nutrition["overall_passed"] and estimated <= payload.budget_amount:
                    break
                if payload.menu_rows:
                    break
            feasible = [candidate for candidate in candidates if candidate[2]["overall_passed"]]
            if not feasible:
                best = min(candidates, key=lambda candidate: sum(
                    not day.get("compliance", {}).get("passed", False) for day in candidate[2]["days"]
                ))
                issues = "；".join(
                    f"{day['date']}：{'、'.join(self._nutrition_issue_labels(day))}"
                    for day in best[2]["days"] if not day.get("compliance", {}).get("passed", False)
                )
                raise AppException(
                    f"尚未找到营养达标的周期菜谱，未保存计划。{issues}。"
                    "请补充或校准候选配方、调整用餐配置后重试；有限搜索未找到方案不代表一定无解。",
                    status_code=409,
                )
            menu, optimization, nutrition, procurement, estimated, forecast = min(feasible, key=lambda candidate: candidate[4])
            if estimated > payload.budget_amount:
                raise AppException(
                    f"本次搜索找到的营养达标方案预计采购 {estimated} 元，预算 {payload.budget_amount} 元，"
                    f"尚差 {estimated - payload.budget_amount} 元，未保存计划。请调整预算或补充低成本配方后重试；"
                    "该金额不是全局最低预算。", status_code=409,
                )
            if on_progress:
                on_progress(95, "正在保存菜谱和采购计划")
            plan = CanProcurementPlan(
                id=uuid7(),
                org_id=org_id,
                plan_no=f"CP{local_now().strftime('%Y%m%d')}{str(uuid7())[-6:].upper()}",
                plan_name=payload.plan_name,
                start_date=payload.start_date,
                end_date=payload.end_date,
                budget_amount=payload.budget_amount,
                estimated_amount=estimated,
                warehouse_id=payload.warehouse_id,
                standard_code=STANDARD_CODE,
                standard_age_group=AGE_GROUP,
                default_student_male_count=payload.default_student_male_count,
                default_student_female_count=payload.default_student_female_count,
                default_staff_count=payload.default_staff_count,
                menu_snapshot=menu,
                procurement_snapshot=procurement,
                nutrition_snapshot=nutrition,
                generation_config={
                    "procurement_mode": "daily",
                    "nutrition_first": True,
                    "daily_procurement_forecast": forecast,
                    "standard": standard_payload(),
                    "include_weekends": payload.include_weekends,
                    "auto_menu_rules": [
                        {
                            "meal_type": meal_type,
                            "slot_type": slot_type,
                            "dish_count": SLOT_RULES[meal_type][slot_type].count,
                            "selection_ratio": decimal_json(selection_ratio, "0.0001"),
                        }
                        for (meal_type, slot_type), selection_ratio in self._auto_menu_ratio_map(payload).items()
                    ],
                    "price_priority": ["手工采购价", "最近采购入库价", "库存加权平均价", "物料参考价"],
                    "quantity_formula": "每人净用量×人数÷可食率×(1+损耗率)",
                    "jin_to_kg": "1斤=0.5千克",
                    "imported_menu": bool(payload.menu_rows),
                    "nutrition_optimizer": {
                        **optimization,
                        "overall_passed": nutrition["overall_passed"],
                        "generated_at": utc_now().isoformat(),
                    },
                },
                remark=payload.remark,
                created_by=current_user.user_id,
                updated_by=current_user.user_id,
            )
            await repository.save_plan(session, plan)
            await session.commit()
            return self._plan_detail_json(plan)

    def _recipe_costs(
        self, recipe_details: list[dict[str, Any]], prices: dict[UUID, tuple[Decimal | None, str]]
    ) -> dict[UUID, Decimal | None]:
        result: dict[UUID, Decimal | None] = {}
        for recipe in recipe_details:
            total = Decimal("0")
            valid = True
            for line in recipe["ingredients"]:
                profile = line.get("profile") or {}
                item_id = UUID(line["item_id"])
                price, _ = prices.get(item_id, (None, "缺少价格"))
                factor = d(profile.get("stock_unit_to_kg")) or Decimal("1")
                if price is None:
                    valid = False
                    break
                kg = gross_purchase_kg(d(line["net_quantity_g"]), d(profile.get("edible_rate")), d(profile.get("loss_rate")))
                total += kg * price / factor
            result[UUID(recipe["id"])] = total if valid else None
        return result

    def _headcount(self, payload: PlanGenerate, current_date, meal_type: str) -> tuple[int, int, int]:
        override = next((row for row in payload.headcounts if row.date == current_date and row.meal_type == meal_type), None)
        if override:
            return override.student_male_count, override.student_female_count, override.staff_count
        return payload.default_student_male_count, payload.default_student_female_count, payload.default_staff_count

    def _auto_menu_ratio_map(self, payload: PlanGenerate) -> dict[tuple[str, str], Decimal]:
        result = {
            (meal_type, slot_type): rule.selection_ratio
            for meal_type, rules in SLOT_RULES.items()
            for slot_type, rule in rules.items()
        }
        for row in payload.auto_menu_rules:
            key = (row.meal_type, row.slot_type)
            if row.slot_type not in SLOT_RULES[row.meal_type]:
                raise AppException(
                    f"{row.meal_type} 不支持配置「{SLOT_LABELS[row.slot_type]}」选择比例",
                    status_code=status.HTTP_400_BAD_REQUEST,
                )
            result[key] = row.selection_ratio
        return result

    def _build_menu(
        self,
        payload: PlanGenerate,
        recipes: list[CanRecipe],
        details_by_id: dict[UUID, dict[str, Any]],
        costs: dict[UUID, Decimal | None],
        *,
        rotate: bool,
    ) -> list[dict[str, Any]]:
        auto_menu_ratios = self._auto_menu_ratio_map(payload)
        recipes_by_name = {recipe.recipe_name: recipe for recipe in recipes}
        imported: dict[tuple[Any, str], list[dict[str, Any]]] = defaultdict(list)
        for row in payload.menu_rows:
            recipe = recipes_by_name.get(row.recipe_name)
            if recipe is None:
                raise AppException(f"导入菜品「{row.recipe_name}」不存在或配方尚未确认", status_code=status.HTTP_400_BAD_REQUEST)
            meal_matches = recipe.meal_type in (row.meal_type, "all") or (
                row.meal_type in ("lunch", "dinner") and recipe.meal_type == "lunch_dinner"
            )
            if not meal_matches:
                raise AppException(
                    f"导入菜品「{row.recipe_name}」不适用于 {row.meal_type}",
                    status_code=status.HTTP_400_BAD_REQUEST,
                )
            if recipe.slot_type != row.slot_type:
                raise AppException(
                    f"导入菜品「{row.recipe_name}」的类别与菜谱档案不一致",
                    status_code=status.HTTP_400_BAD_REQUEST,
                )
            allowed_audiences = {
                "both": {"student", "staff", "both"},
                "student": {"student"},
                "staff": {"staff"},
            }[recipe.target_group]
            if row.audience not in allowed_audiences:
                raise AppException(
                    f"导入菜品「{row.recipe_name}」不适用于所选人群",
                    status_code=status.HTTP_400_BAD_REQUEST,
                )
            imported[(row.date, row.meal_type)].append(
                {"recipe": recipe, "ratio": row.selection_ratio, "audience": row.audience,
                 "slot_type": row.slot_type, "portion_factor": row.portion_factor}
            )
        for (menu_date, meal_type), values in imported.items():
            male, female, staff = self._headcount(payload, menu_date, meal_type)
            if male + female + staff <= 0:
                raise AppException(
                    f"{menu_date.isoformat()} {meal_type} 已导入菜谱，但就餐人数为0",
                    status_code=status.HTTP_400_BAD_REQUEST,
                )
            rules = SLOT_RULES[meal_type]
            unexpected_slots = {value["slot_type"] for value in values} - set(rules)
            if unexpected_slots:
                raise AppException(
                    f"{menu_date.isoformat()} {meal_type} 包含不适用的菜品类别",
                    status_code=status.HTTP_400_BAD_REQUEST,
                )
            audience_counts = {"student": male + female, "staff": staff}
            for audience, headcount in audience_counts.items():
                if headcount <= 0:
                    continue
                for slot_type, rule in rules.items():
                    expected_ratio = Decimal(rule.count) * auto_menu_ratios[(meal_type, slot_type)]
                    actual_ratio = sum(
                        (
                            d(value["ratio"])
                            for value in values
                            if value["slot_type"] == slot_type
                            and value["audience"] in (audience, "both")
                        ),
                        Decimal("0"),
                    )
                    if actual_ratio != expected_ratio:
                        raise AppException(
                            f"{menu_date.isoformat()} {meal_type} 的{audience}「{SLOT_LABELS[slot_type]}」"
                            f"选择比例合计应为 {expected_ratio}，当前为 {actual_ratio}",
                            status_code=status.HTTP_400_BAD_REQUEST,
                        )
        current = payload.start_date
        days: list[dict[str, Any]] = []
        day_index = 0
        while current <= payload.end_date:
            if not payload.include_weekends and current.weekday() >= 5 and not any(key[0] == current for key in imported):
                current += timedelta(days=1)
                continue
            day = {"date": current.isoformat(), "weekday": current.weekday() + 1, "meals": []}
            for meal_type in ("breakfast", "lunch", "dinner"):
                male, female, staff = self._headcount(payload, current, meal_type)
                if male + female + staff <= 0:
                    continue
                chosen: list[dict[str, Any]] = []
                if imported.get((current, meal_type)):
                    chosen = imported[(current, meal_type)]
                else:
                    for slot_type, rule in SLOT_RULES[meal_type].items():
                        student_count = male + female
                        allowed_target_groups = (
                            {"both"}
                            if student_count > 0 and staff > 0
                            else ({"both", "staff"} if staff > 0 else {"both", "student"})
                        )
                        candidates = [
                            recipe
                            for recipe in recipes
                            if recipe.slot_type == slot_type
                            and recipe.target_group in allowed_target_groups
                            and recipe.meal_type in (meal_type, "all", "lunch_dinner" if meal_type in ("lunch", "dinner") else "__none__")
                        ]
                        def candidate_key(recipe: CanRecipe):
                            cost = costs.get(recipe.id)
                            effective_cost = cost if cost is not None else Decimal("999999")
                            if not rotate:
                                return (cost is None, effective_cost, recipe.sort_no, recipe.recipe_name)
                            nutrients = details_by_id[recipe.id].get("nutrition_per_serving", {})
                            # 仅用于初始候选排序；最终组合必须通过营养和日采购预算校验。
                            value = (
                                d(nutrients.get("energy_kcal")) / Decimal("500")
                                + d(nutrients.get("protein_g")) / Decimal("20")
                                + d(nutrients.get("calcium_mg")) / Decimal("400")
                                + d(nutrients.get("iron_mg")) / Decimal("10")
                                + d(nutrients.get("vitamin_c_mg")) / Decimal("50")
                                + d(nutrients.get("dietary_fiber_g")) / Decimal("10")
                            )
                            value = max(value, Decimal("0.01"))
                            return (cost is None, effective_cost / value, effective_cost, recipe.sort_no, recipe.recipe_name)

                        candidates.sort(key=candidate_key)
                        if len(candidates) < rule.count:
                            raise AppException(
                                f"{meal_type} 的「{SLOT_LABELS[slot_type]}」已确认菜谱不足，需要 {rule.count} 道，当前 {len(candidates)} 道",
                                status_code=status.HTTP_400_BAD_REQUEST,
                            )
                        offset = (day_index * rule.count) % len(candidates) if rotate else 0
                        selected = [candidates[(offset + index) % len(candidates)] for index in range(rule.count)]
                        chosen.extend(
                            {
                                "recipe": recipe,
                                "ratio": auto_menu_ratios[(meal_type, slot_type)],
                                "audience": "both",
                                "slot_type": slot_type,
                            }
                            for recipe in selected
                        )
                dishes = []
                for value in chosen:
                    recipe = value["recipe"]
                    ratio = d(value["ratio"])
                    audience = value["audience"]
                    detail = details_by_id[recipe.id]
                    student_servings = Decimal(male + female) * ratio if audience in ("student", "both") else Decimal("0")
                    staff_servings = Decimal(staff) * ratio if audience in ("staff", "both") else Decimal("0")
                    dishes.append(
                        {
                            "recipe_id": str(recipe.id),
                            "recipe_name": recipe.recipe_name,
                            "slot_type": value["slot_type"],
                            "slot_label": SLOT_LABELS.get(value["slot_type"], value["slot_type"]),
                            "audience": audience,
                            "selection_ratio": decimal_json(ratio, "0.0001"),
                            "student_servings": decimal_json(student_servings),
                            "staff_servings": decimal_json(staff_servings),
                            "estimated_unit_cost": decimal_json(costs.get(recipe.id) or Decimal("0"), "0.01") if costs.get(recipe.id) is not None else None,
                            "nutrition_per_serving": detail["nutrition_per_serving"],
                            "ingredients": [
                                {
                                    "item_id": line["item_id"],
                                    "item_name": line["item_name"],
                                    "net_quantity_g": line["net_quantity_g"],
                                }
                                for line in detail["ingredients"]
                            ],
                        }
                    )
                    resize_dish(dishes[-1], d(value.get("portion_factor", "1")))
                day["meals"].append(
                    {
                        "meal_type": meal_type,
                        "student_male_count": male,
                        "student_female_count": female,
                        "staff_count": staff,
                        "dishes": dishes,
                    }
                )
            if day["meals"]:
                days.append(day)
                day_index += 1
            current += timedelta(days=1)
        if not days:
            raise AppException("计划周期内没有供餐日期", status_code=status.HTTP_400_BAD_REQUEST)
        return days

    async def _forecast_procurement(self, session, menu, profiles, prices, warehouse_id):
        """按供餐日期滚动模拟买量；库存、在途及采购取整余量仅抵扣一次。"""
        item_ids = {UUID(line["item_id"]) for day in menu for meal in day["meals"]
                    for dish in meal["dishes"] for line in dish.get("ingredients", [])}
        stocks = dict(await repository.stock_by_item(session, item_ids, warehouse_id))
        transit = dict(await repository.in_transit_by_item(session, item_ids, warehouse_id))
        forecast, combined = [], {}
        estimated = Decimal("0")
        summed_fields = ("net_requirement_kg", "gross_requirement_kg", "gross_requirement_jin",
                         "suggested_purchase_kg", "suggested_purchase_jin", "planned_purchase_kg",
                         "planned_purchase_jin", "estimated_amount")
        for day in sorted(menu, key=lambda row: row["date"]):
            lines, amount = await self._aggregate_procurement(
                session, [day], profiles, prices, warehouse_id, use_snapshot=True,
                balances=(stocks, transit), advance_balances=True,
            )
            forecast.append({"date": day["date"], "estimated_amount": str(amount), "lines": lines})
            estimated += amount
            for line in lines:
                if line["item_id"] not in combined:
                    combined[line["item_id"]] = deepcopy(line)
                else:
                    total = combined[line["item_id"]]
                    for field in summed_fields:
                        total[field] = str(d(total[field]) + d(line[field]))
        return list(combined.values()), estimated, forecast

    async def _aggregate_procurement(
        self,
        session,
        menu: list[dict[str, Any]],
        profiles: dict[UUID, tuple[CanIngredientProfile, Any]],
        prices: dict[UUID, tuple[Decimal | None, str]],
        warehouse_id: UUID | None,
        *,
        use_snapshot: bool = False,
        balances: tuple[dict[UUID, Decimal], dict[UUID, Decimal]] | None = None,
        advance_balances: bool = False,
    ) -> tuple[list[dict[str, Any]], Decimal]:
        net_grams: dict[UUID, Decimal] = defaultdict(Decimal)
        recipe_ids = {UUID(dish["recipe_id"]) for day in menu for meal in day["meals"] for dish in meal["dishes"]}
        rows = [] if use_snapshot else await repository.recipe_ingredients(session, recipe_ids)
        formula: dict[UUID, list[CanRecipeIngredient]] = defaultdict(list)
        for line, _, _ in rows:
            formula[line.recipe_id].append(line)
        for day in menu:
            for meal in day["meals"]:
                for dish in meal["dishes"]:
                    servings = d(dish["student_servings"]) + d(dish["staff_servings"])
                    if use_snapshot:
                        if servings <= 0:
                            continue
                        if not dish.get("ingredients"):
                            raise AppException(f"菜品“{dish['recipe_name']}”缺少已保存的配方，请先完善周期菜谱", status_code=400)
                        for line in dish["ingredients"]:
                            net_grams[UUID(line["item_id"])] += d(line["net_quantity_g"]) * servings
                    else:
                        for line in formula[UUID(dish["recipe_id"])]:
                            net_grams[line.item_id] += Decimal(line.net_quantity_g) * servings * d(dish.get("portion_factor", "1"))
        item_ids = set(net_grams)
        missing_profiles = [str(item_id) for item_id in item_ids if item_id not in profiles]
        if missing_profiles:
            raise AppException("菜谱包含未维护食材档案的物料", status_code=status.HTTP_400_BAD_REQUEST)
        if balances is None:
            stocks = await repository.stock_by_item(session, item_ids, warehouse_id)
            in_transit = await repository.in_transit_by_item(session, item_ids, warehouse_id)
        else:
            stocks, in_transit = balances
        lines: list[dict[str, Any]] = []
        estimated = Decimal("0")
        missing_prices: list[str] = []
        for item_id in sorted(item_ids, key=lambda value: profiles[value][1].item_name):
            profile, item = profiles[item_id]
            price_per_unit, price_source = prices.get(item_id, (None, "缺少价格"))
            if price_per_unit is None:
                missing_prices.append(item.item_name)
                continue
            factor = Decimal(profile.stock_unit_to_kg)
            price_per_kg = Decimal(price_per_unit) / factor
            gross_kg = gross_purchase_kg(net_grams[item_id], Decimal(profile.edible_rate), Decimal(profile.loss_rate))
            available_kg = stocks.get(item_id, Decimal("0")) * factor
            transit_kg = in_transit.get(item_id, Decimal("0")) * factor
            shortage_kg = max(gross_kg - available_kg - transit_kg, Decimal("0"))
            whole_package = getattr(profile, "is_whole_package_purchase", False) and item.unit_code in PACKAGE_UNIT_CODES
            purchase_kg, purchase_jin = purchase_quantity(
                shortage_kg, Decimal(profile.purchase_rounding_jin), factor if whole_package else None,
            )
            amount = purchase_kg / factor * Decimal(price_per_unit) if whole_package else purchase_kg * price_per_kg
            estimated += amount
            if advance_balances:
                # 使用未舍入的需求推进余额；页面三位小数仅用于展示。
                stocks[item_id] = max(available_kg + transit_kg + purchase_kg - gross_kg, Decimal("0")) / factor
                in_transit[item_id] = Decimal("0")
            lines.append(
                {
                    "item_id": str(item_id),
                    "item_no": item.item_no,
                    "item_name": item.item_name,
                    "food_category": profile.food_category,
                    "unit_code": item.unit_code,
                    "stock_unit_to_kg": decimal_json(factor, "0.000001"),
                    **({
                        "is_whole_package_purchase": True,
                        "unit_price_per_stock_unit": decimal_json(Decimal(price_per_unit), "0.01"),
                    } if whole_package else {}),
                    "net_requirement_kg": decimal_json(net_grams[item_id] / Decimal("1000")),
                    "gross_requirement_kg": decimal_json(gross_kg),
                    "gross_requirement_jin": decimal_json(gross_kg * Decimal("2")),
                    "available_stock_kg": decimal_json(available_kg),
                    "in_transit_kg": decimal_json(transit_kg),
                    "suggested_purchase_kg": decimal_json(purchase_kg, "0.000001" if whole_package else "0.001"),
                    "suggested_purchase_jin": decimal_json(purchase_jin, "0.000001" if whole_package else "0.001"),
                    "planned_purchase_kg": decimal_json(purchase_kg, "0.000001" if whole_package else "0.001"),
                    "planned_purchase_jin": decimal_json(purchase_jin, "0.000001" if whole_package else "0.001"),
                    "actual_purchase_kg": None,
                    "actual_purchase_jin": None,
                    "inbound_kg": "0.000",
                    "inbound_jin": "0.000",
                    "unit_price_per_kg": decimal_json(price_per_kg, "0.01"),
                    "price_source": price_source,
                    "estimated_amount": decimal_json(amount, "0.01"),
                    "supplier_id": None,
                    "remark": None,
                }
            )
        if missing_prices:
            raise AppException(f"以下食材缺少采购价格：{'、'.join(missing_prices)}", status_code=status.HTTP_400_BAD_REQUEST)
        return lines, estimated.quantize(Decimal("0.01"))

    def _nutrition_summary(self, menu: list[dict[str, Any]], payload: PlanGenerate) -> dict[str, Any]:
        days = []
        overall_passed = True
        for day in menu:
            daily_actual = {key: Decimal("0") for key in NUTRIENT_KEYS}
            meal_rows = []
            daily_target = day_student_target(day, served_meals_only=True)
            for meal in day["meals"]:
                students = meal["student_male_count"] + meal["student_female_count"]
                actual = {key: Decimal("0") for key in NUTRIENT_KEYS}
                if students > 0:
                    for dish in meal["dishes"]:
                        per_serving = dish["nutrition_per_serving"]
                        ratio = d(dish["student_servings"]) / students
                        for key in NUTRIENT_KEYS:
                            actual[key] += d(per_serving.get(key)) * ratio
                for key in NUTRIENT_KEYS:
                    daily_actual[key] += actual[key]
                target = meal_target(weighted_daily_target(meal["student_male_count"], meal["student_female_count"]), meal["meal_type"])
                meal_check = compliance(actual, target, meal_type=meal["meal_type"])
                meal_rows.append(
                    {
                        "meal_type": meal["meal_type"],
                        "actual": {key: decimal_json(value) for key, value in actual.items()},
                        "target": {key: decimal_json(value) for key, value in target.items()},
                        "compliance": meal_check,
                    }
                )
            daily_check = compliance(daily_actual, daily_target)
            daily_check["daily_passed"] = daily_check["passed"]
            daily_check["passed"] = daily_check["passed"] and all(row["compliance"]["passed"] for row in meal_rows)
            overall_passed = overall_passed and daily_check["passed"]
            days.append(
                {
                    "date": day["date"],
                    "actual": {key: decimal_json(value) for key, value in daily_actual.items()},
                    "target": {key: decimal_json(value) for key, value in daily_target.items()},
                    "compliance": daily_check,
                    "meals": meal_rows,
                }
            )
        return {
            "standard": standard_payload(),
            "validation_policy": "daily_and_meal_v1",
            "overall_passed": overall_passed,
            "days": days,
            "warning": None if overall_passed else "部分日期或餐次未达到WS/T 554—2017参考范围，请调整菜谱或配方后重新生成。",
        }

    async def update_procurement(
        self, plan_id: UUID, payload: ProcurementBatchUpdate, current_user: AuthenticatedUser
    ) -> dict[str, Any]:
        async with get_session_context() as session:
            plan = await self._budget_locked_plan(session, plan_id, current_user, action="update")
            if plan is None:
                raise AppException("采购计划不存在", status_code=status.HTTP_404_NOT_FOUND)
            if plan.status_code in ("completed", "cancelled"):
                raise AppException("已完成或已取消的计划不能修改", status_code=status.HTTP_409_CONFLICT)
            updates = {str(row.item_id): row for row in payload.lines}
            estimated = Decimal("0")
            next_lines = []
            for line in deepcopy(plan.procurement_snapshot):
                update = updates.get(line["item_id"])
                if update:
                    whole_package = line.get("is_whole_package_purchase")
                    factor = d(line.get("stock_unit_to_kg")) if whole_package else None
                    precision = "0.000001" if whole_package else "0.001"
                    planned_kg = update.planned_purchase_kg
                    if update.planned_purchase_jin is not None:
                        planned_kg = update.planned_purchase_jin / Decimal("2")
                    if planned_kg is not None:
                        if factor and planned_kg % factor:
                            raise AppException(f"「{line['item_name']}」的计划买量必须是整包装重量的整数倍", 422)
                        line["planned_purchase_kg"] = decimal_json(planned_kg, precision)
                        line["planned_purchase_jin"] = decimal_json(planned_kg * Decimal("2"), precision)
                    actual_kg = update.actual_purchase_kg
                    if update.actual_purchase_jin is not None:
                        actual_kg = update.actual_purchase_jin / Decimal("2")
                    if actual_kg is not None:
                        if factor and actual_kg % factor:
                            raise AppException(f"「{line['item_name']}」的实际买量必须是整包装重量的整数倍", 422)
                        line["actual_purchase_kg"] = decimal_json(actual_kg, precision)
                        line["actual_purchase_jin"] = decimal_json(actual_kg * Decimal("2"), precision)
                    if update.unit_price_per_kg is not None and (
                        not factor or update.unit_price_per_kg != d(line.get("unit_price_per_kg"))
                    ):
                        line["unit_price_per_kg"] = decimal_json(update.unit_price_per_kg, "0.01")
                        if factor:
                            line["unit_price_per_stock_unit"] = str(
                                (update.unit_price_per_kg * factor).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                            )
                        line["price_source"] = "计划人工调整价"
                    if update.supplier_id is not None:
                        line["supplier_id"] = str(update.supplier_id)
                    if update.remark is not None:
                        line["remark"] = update.remark
                quantity = d(line.get("planned_purchase_kg"))
                if line.get("is_whole_package_purchase") and line.get("unit_price_per_stock_unit") is not None:
                    amount = quantity / d(line["stock_unit_to_kg"]) * d(line["unit_price_per_stock_unit"])
                else:
                    amount = quantity * d(line.get("unit_price_per_kg"))
                line["estimated_amount"] = decimal_json(amount, "0.01")
                estimated += amount
                next_lines.append(line)
            if plan.source_plan_id:
                source = await repository.plan(session, plan.source_plan_id, current_user, action="update")
                if source is None or source.org_id != plan.org_id:
                    raise AppException("来源周期菜谱不可用", status_code=409)
                if estimated > plan.budget_amount:
                    raise AppException("调整后的买量或单价超过日预算", status_code=409)
                await self._check_daily_period_budget(session, source, estimated, exclude_plan_id=plan.id)
            plan.procurement_snapshot = next_lines
            plan.estimated_amount = estimated.quantize(Decimal("0.01"))
            plan.updated_at = utc_now()
            plan.updated_by = current_user.user_id
            session.add(plan)
            await session.commit()
            return self._plan_detail_json(plan)

    async def transition(self, plan_id: UUID, target: str, current_user: AuthenticatedUser) -> dict[str, Any]:
        async with get_session_context() as session:
            plan = await self._budget_locked_plan(session, plan_id, current_user, action="confirm")
            if plan is None:
                raise AppException("采购计划不存在", status_code=status.HTTP_404_NOT_FOUND)
            allowed = {
                ("draft", "confirmed"),
                ("confirmed", "draft"),
            }
            if (plan.status_code, target) not in allowed:
                raise AppException(f"不能从 {plan.status_code} 变更为 {target}", status_code=status.HTTP_409_CONFLICT)
            if target == "confirmed":
                if plan.estimated_amount > plan.budget_amount:
                    raise AppException("计划已超预算，不能确认", status_code=status.HTTP_409_CONFLICT)
                conflict = None
                if plan.source_plan_id:
                    source = await repository.plan(session, plan.source_plan_id, current_user, action="confirm")
                    if source is None or source.status_code != "confirmed" or source.org_id != plan.org_id or source.warehouse_id != plan.warehouse_id:
                        raise AppException("来源菜谱计划不可用，不能确认日采购", status_code=409)
                    if not self._nutrition_passed(source.nutrition_snapshot):
                        raise AppException("来源周期菜谱尚未通过营养校验，不能确认日采购", status_code=409)
                    await self._check_daily_period_budget(session, source, Decimal(plan.estimated_amount), exclude_plan_id=plan.id)
                else:
                    if not self._nutrition_passed(plan.nutrition_snapshot):
                        raise AppException("周期菜谱尚未通过营养校验，不能确认", status_code=409)
                    conflict = await repository.overlapping_official_plan(
                        session,
                        org_id=plan.org_id,
                        start_date=plan.start_date,
                        end_date=plan.end_date,
                        exclude_plan_id=plan.id,
                    )
                if conflict is not None:
                    raise AppException(
                        f"计划周期与正式计划“{conflict.plan_name}”({conflict.plan_no}，"
                        f"{conflict.start_date} 至 {conflict.end_date})重叠，请先撤回或取消冲突计划",
                        status_code=status.HTTP_409_CONFLICT,
                    )
                plan.confirmed_at = utc_now()
                plan.confirmed_by = current_user.user_id
            elif target == "draft":
                if not plan.source_plan_id and await repository.has_active_daily_plan(session, plan.id):
                    raise AppException("请先删除日采购草稿或取消日采购计划，再撤回周期菜谱", status_code=409)
                plan.confirmed_at = None
                plan.confirmed_by = None
            plan.status_code = target
            plan.updated_at = utc_now()
            plan.updated_by = current_user.user_id
            session.add(plan)
            await session.commit()
            return self._plan_detail_json(plan)

    async def cancel_plan(self, plan_id: UUID, current_user: AuthenticatedUser) -> dict[str, Any]:
        async with get_session_context() as session:
            plan = await repository.plan(session, plan_id, current_user, action="cancel", for_update=True)
            if plan is None:
                raise AppException("采购计划不存在", status_code=status.HTTP_404_NOT_FOUND)
            if plan.status_code not in ("confirmed", "purchasing"):
                raise AppException("只有已确认或采购中的计划可以取消", status_code=status.HTTP_409_CONFLICT)
            if not plan.source_plan_id and await repository.has_active_daily_plan(session, plan.id):
                raise AppException("请先处理未取消的日采购计划，再取消周期菜谱", status_code=409)
            committed = await stock_order_service.source_document_item_quantities_in_session(
                session,
                source_doc_type_code="canteen_plan",
                source_doc_id=plan.id,
                confirmed_only=False,
            )
            if any(quantity > 0 for quantity in committed.values()):
                raise AppException(
                    "计划已有未作废的采购入库单，请先在仓库入库管理中作废；已确认入库的计划不能直接取消",
                    status_code=status.HTTP_409_CONFLICT,
                )
            plan.status_code = "cancelled"
            plan.updated_at = utc_now()
            plan.updated_by = current_user.user_id
            session.add(plan)
            await session.commit()
            return self._plan_detail_json(plan)

    async def delete_plan(self, plan_id: UUID, current_user: AuthenticatedUser) -> None:
        async with get_session_context() as session:
            plan = await repository.plan(session, plan_id, current_user, action="delete", for_update=True)
            if plan is None:
                raise AppException("采购计划不存在", status_code=status.HTTP_404_NOT_FOUND)
            if plan.status_code != "draft":
                raise AppException("只有草稿计划可以删除", status_code=status.HTTP_409_CONFLICT)
            plan.deleted_at = utc_now()
            plan.deleted_by = current_user.user_id
            session.add(plan)
            await session.commit()

    async def create_inbound(
        self, plan_id: UUID, payload: CreateInboundWrite, current_user: AuthenticatedUser
    ) -> dict[str, Any]:
        async with get_session_context() as session:
            plan = await repository.plan(session, plan_id, current_user, action="create_inbound", for_update=True)
            if plan is None:
                raise AppException("采购计划不存在", status_code=status.HTTP_404_NOT_FOUND)
            if plan.status_code not in ("confirmed", "purchasing"):
                raise AppException("计划确认后才能生成入库单", status_code=status.HTTP_409_CONFLICT)
            if plan.warehouse_id is None:
                raise AppException("计划未选择食堂仓库", status_code=status.HTTP_400_BAD_REQUEST)
            if not getattr(plan, "source_plan_id", None) and (
                (getattr(plan, "generation_config", None) or {}).get("procurement_mode") == "daily"
                or await repository.has_active_daily_plan(session, plan.id)
            ):
                raise AppException("请先按每天菜谱和就餐人数生成日采购计划，再从日采购计划生成入库单", status_code=409)
            order_type = await repository.purchase_in_type(session)
            if order_type is None:
                raise AppException("采购入库单类型不存在或已停用", status_code=status.HTTP_400_BAD_REQUEST)
            committed_quantities = await stock_order_service.source_document_item_quantities_in_session(
                session,
                source_doc_type_code="canteen_plan",
                source_doc_id=plan.id,
                confirmed_only=False,
            )
            selected = {str(item_id) for item_id in payload.item_ids}
            lines = []
            for line in plan.procurement_snapshot:
                if selected and line["item_id"] not in selected:
                    continue
                kg = d(line.get("actual_purchase_kg")) if payload.use_actual_purchase and line.get("actual_purchase_kg") is not None else d(line.get("planned_purchase_kg"))
                factor = d(line.get("stock_unit_to_kg")) or Decimal("1")
                committed_kg = committed_quantities.get(UUID(line["item_id"]), Decimal("0")) * factor
                remaining_kg = max(kg - committed_kg, Decimal("0"))
                quantity = remaining_kg / factor
                if quantity <= 0:
                    continue
                if line.get("is_whole_package_purchase") and remaining_kg % factor:
                    raise AppException(f"「{line['item_name']}」的剩余买量无法按整包装入库，请核对采购明细", 422)
                price_per_stock_unit = line.get("unit_price_per_stock_unit")
                lines.append(
                    OrderLineWrite(
                        item_id=UUID(line["item_id"]),
                        to_warehouse_id=plan.warehouse_id,
                        quantity=quantity,
                        unit_code=line["unit_code"],
                        unit_price=d(price_per_stock_unit) if price_per_stock_unit is not None else d(line.get("unit_price_per_kg")) * factor,
                        remark=f"来源菜谱采购计划 {plan.plan_no}",
                    )
                )
            if not lines:
                raise AppException("没有待入库的采购明细", status_code=status.HTTP_400_BAD_REQUEST)
            order_payload = OrderCreate(
                order_type_id=order_type.id,
                org_id=plan.org_id,
                business_date=payload.business_date or (plan.start_date if getattr(plan, "source_plan_id", None) else None),
                to_warehouse_id=plan.warehouse_id,
                supplier_id=payload.supplier_id,
                purpose="食堂菜谱采购入库",
                source_doc_type_code="canteen_plan",
                source_doc_id=plan.id,
                currency_code="CNY",
                remark=f"由菜谱采购计划 {plan.plan_no} 生成",
                lines=lines,
            )
        order = await stock_order_service.create(order_payload, current_user)
        async with get_session_context() as session:
            plan = await repository.plan(session, plan_id, current_user, action="create_inbound", for_update=True)
            if plan is None:
                return order
            plan.inbound_order_ids = list(dict.fromkeys([*(plan.inbound_order_ids or []), order["id"]]))
            plan.status_code = "purchasing"
            plan.updated_at = utc_now()
            plan.updated_by = current_user.user_id
            session.add(plan)
            await session.commit()
        return order

    async def refresh_plan_from_stock_order(
        self,
        session,
        order,
        _order_type,
        _lines,
        current_user: AuthenticatedUser,
    ) -> None:
        """库存确认、作废或冲销时，在同一事务内回写来源采购计划。"""

        if order.source_doc_id is None:
            return
        plan = await repository.plan_for_inventory_sync(
            session,
            plan_id=order.source_doc_id,
            org_id=order.org_id,
        )
        if plan is None:
            raise AppException("库存单据关联的菜谱采购计划不存在", status_code=status.HTTP_409_CONFLICT)
        await self._refresh_inbound(session, plan, updated_by=current_user.user_id)

    async def _refresh_inbound(
        self,
        session,
        plan: CanProcurementPlan,
        *,
        updated_by: UUID | None = None,
    ) -> bool:
        confirmed_quantities = await stock_order_service.source_document_item_quantities_in_session(
            session,
            source_doc_type_code="canteen_plan",
            source_doc_id=plan.id,
            confirmed_only=True,
        )
        committed_quantities = await stock_order_service.source_document_item_quantities_in_session(
            session,
            source_doc_type_code="canteen_plan",
            source_doc_id=plan.id,
            confirmed_only=False,
        )
        has_purchase_target = False
        completed = True
        changed = False
        next_lines = []
        for line in plan.procurement_snapshot:
            factor = d(line.get("stock_unit_to_kg")) or Decimal("1")
            inbound_kg = confirmed_quantities.get(UUID(line["item_id"]), Decimal("0")) * factor
            current = d(line.get("inbound_kg"))
            if current != inbound_kg:
                precision = "0.000001" if line.get("is_whole_package_purchase") else "0.001"
                line["inbound_kg"] = decimal_json(inbound_kg, precision)
                line["inbound_jin"] = decimal_json(inbound_kg * Decimal("2"), precision)
                changed = True
            target = d(line.get("actual_purchase_kg")) if line.get("actual_purchase_kg") is not None else d(line.get("planned_purchase_kg"))
            if target > 0:
                has_purchase_target = True
                completed = completed and inbound_kg >= target
            next_lines.append(line)
        completed = has_purchase_target and completed
        has_active_commitment = any(quantity > 0 for quantity in committed_quantities.values())
        if changed:
            plan.procurement_snapshot = next_lines
        if plan.status_code in ("confirmed", "purchasing", "completed"):
            if completed:
                next_status = "completed"
            elif has_active_commitment:
                next_status = "purchasing"
            else:
                next_status = "confirmed"
        else:
            next_status = plan.status_code
        if plan.status_code != next_status:
            plan.status_code = next_status
            changed = True
        if changed:
            plan.updated_at = utc_now()
            plan.updated_by = updated_by
            session.add(plan)
        return changed


service = CanteenService()
register_source_document_handler("canteen_plan", service.refresh_plan_from_stock_order)
