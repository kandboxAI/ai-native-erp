from __future__ import annotations

import re
import logging
from collections import Counter, defaultdict
from datetime import date, datetime, time
from decimal import Decimal
from statistics import mean
from typing import Any
from uuid import UUID, uuid4

from fastapi import status

from app.auth.schemas import AuthenticatedUser
from app.auth.scope_filters import ensure_org_access, resolve_write_org_id, scoped_conditions
from app.core.exceptions import AppException
from app.framework.datetime_local import LOCAL_TIMEZONE, format_display_datetime, format_picker_datetime, local_now, parse_datetime_input
from app.framework.db.ids import uuid7
from app.framework.db.session import get_session_context
from app.modules.canteen.service import service as canteen_plan_service
from app.modules.education.organization_rules import ensure_campus_org, ensure_campus_org_access
from app.modules.notification_center.service import notify
from app.modules.organization.models import SysOrg

from .excel import parse_sales_workbook
from .models import CanteenDish, CanteenDishRating, CanteenSale, CanteenSubmission, CanteenSurvey, CanteenSurveyDish
from .repository import repository
from .schemas import AnalyticsQuery, DishListQuery, DishWrite, SubmissionWrite, SurveyListQuery, SurveyWrite

PERM_DISH_LIST = "canteen:dish:list"
PERM_DISH_MANAGE = "canteen:dish:manage"
PERM_SURVEY_LIST = "canteen:survey:list"
PERM_SURVEY_MANAGE = "canteen:survey:manage"
PERM_SALES_LIST = "canteen:sales:list"
PERM_SALES_IMPORT = "canteen:sales:import"
PERM_ANALYTICS_VIEW = "canteen:analytics:view"
PERM_ANALYTICS_EXPORT = "canteen:analytics:export"

SURVEY_PUBLISHED_SCENE = "canteen_survey.published"
logger = logging.getLogger(__name__)

# 与管理端手动新建的默认开放时间一致；后台仅补齐仍在开放期的餐次。
DAILY_MEAL_WINDOWS = {
    "breakfast": (time(6), time(10)),
    "lunch": (time(10, 30), time(15)),
    "dinner": (time(16, 30), time(21, 30)),
}

MEAL_LABELS = {"breakfast": "早餐", "lunch": "午餐", "dinner": "晚餐"}
CATEGORY_LABELS = {"staple": "主食", "meat": "荤菜", "vegetable": "素菜", "soup": "汤品", "snack": "点心", "other": "其他"}
STATUS_LABELS = {"draft": "草稿", "published": "进行中", "closed": "已结束"}
SLOT_CATEGORY_CODES = {
    "staple": "staple",
    "big_meat": "meat",
    "secondary_meat": "meat",
    "vegetable": "vegetable",
    "soup": "soup",
    "breakfast": "snack",
}


def _uuid(value: str | UUID, label: str) -> UUID:
    try:
        return value if isinstance(value, UUID) else UUID(str(value))
    except (TypeError, ValueError) as exc:
        raise AppException(f"{label}格式不正确") from exc


def _average(values, empty=None):
    answered = [value for value in values if value is not None]
    return round(mean(answered), 2) if answered else empty


def _dish_row(row: CanteenDish, *, meal_type: str | None = None) -> dict[str, Any]:
    return {
        "id": str(row.id), "org_id": str(row.org_id), "dish_no": row.dish_no, "dish_name": row.dish_name,
        "category_code": row.category_code, "category_label": CATEGORY_LABELS.get(row.category_code, row.category_code),
        "description": row.description, "is_active": row.is_active, "created_at": format_display_datetime(row.created_at),
        "recipe_id": str(row.recipe_id) if row.recipe_id else None,
        "meal_type": meal_type,
        "source_code": "recipe" if row.recipe_id else "manual",
        "source_label": "菜谱与配方" if row.recipe_id else "手工维护",
    }


def _survey_row(row: CanteenSurvey, *, dish_count: int = 0, submission_count: int = 0) -> dict[str, Any]:
    return {
        "id": str(row.id), "org_id": str(row.org_id), "title": row.title, "service_date": row.service_date.isoformat(),
        "meal_type_code": row.meal_type_code, "meal_type_label": MEAL_LABELS.get(row.meal_type_code, row.meal_type_code),
        "meal_standard": float(row.meal_standard), "start_at": format_display_datetime(row.start_at),
        "start_at_value": format_picker_datetime(row.start_at), "end_at": format_display_datetime(row.end_at),
        "end_at_value": format_picker_datetime(row.end_at), "status_code": row.status_code,
        "status_label": STATUS_LABELS.get(row.status_code, row.status_code), "dish_count": dish_count,
        "submission_count": submission_count, "published_at": format_display_datetime(row.published_at),
        "closed_at": format_display_datetime(row.closed_at), "qr_content": f"HQTASTE:{row.qr_token}",
    }


class CanteenService:
    async def synchronize_daily_surveys(self) -> dict[str, int]:
        """当前租户内按正式供餐菜单补齐当日餐次；不冒用管理员身份。"""
        now = local_now()
        day = now.date()
        async with get_session_context() as session:
            await repository.close_expired(session, now)
            organizations = await repository.organizations(session, [])
            await session.commit()
        created = 0
        failed = 0
        catalog = None
        for org in organizations:
            for meal, (start, end) in DAILY_MEAL_WINDOWS.items():
                start_at = datetime.combine(day, start, tzinfo=LOCAL_TIMEZONE)
                end_at = datetime.combine(day, end, tzinfo=LOCAL_TIMEZONE)
                if not start_at <= now < end_at:
                    continue
                try:
                    async with get_session_context() as session:
                        if not await repository.lock_daily_meal(session, org.id, day, meal):
                            continue
                        # 手工建立的调研也占用餐次，不覆盖、不自动发布手工草稿。
                        if await repository.survey_exists(session, org.id, day, meal):
                            continue
                        menu = await canteen_plan_service.meal_menu(
                            org_id=org.id, service_date=day, meal_type_code=meal,
                        )
                        if menu["source_code"] != "official":
                            continue
                        plan_dishes = menu["plan"]["dishes"]
                        if not plan_dishes:
                            continue
                        if catalog is None:
                            catalog = await canteen_plan_service.recipe_dish_catalog()
                        recipe_ids = {item["recipe_id"] for item in plan_dishes}
                        applicable = {meal, "all"}
                        if meal in {"lunch", "dinner"}:
                            applicable.add("lunch_dinner")
                        recipes = [item for item in catalog if item["recipe_id"] in recipe_ids
                                   and item.get("meal_type") in applicable
                                   and item.get("is_active") and item.get("is_formula_confirmed")
                                   and not item.get("is_deleted")]
                        # 不悄悄漏掉已计划供应但未确认或停用的菜品。
                        if {item["recipe_id"] for item in recipes} != recipe_ids:
                            continue
                        dishes, _ = await self._sync_recipe_dishes(session, org.id, recipes, None)
                        by_recipe = {item.recipe_id: item for item in dishes}
                        row = CanteenSurvey(
                            org_id=org.id, title=f"{day.isoformat()} {MEAL_LABELS[meal]}菜品口味调研",
                            service_date=day, meal_type_code=meal,
                            meal_standard=Decimal("5" if meal == "breakfast" else "10"),
                            start_at=start_at, end_at=end_at, status_code="draft", qr_token=uuid4().hex,
                        )
                        await repository.save_survey(session, row)
                        await repository.replace_survey_dishes(session, row.id, [
                            CanteenSurveyDish(
                                org_id=org.id, survey_id=row.id, dish_id=dish.id,
                                dish_no_snapshot=dish.dish_no, dish_name_snapshot=dish.dish_name,
                                category_code_snapshot=dish.category_code, sort_no=index,
                            ) for index, dish in enumerate(
                                (by_recipe[item["recipe_id"]] for item in plan_dishes), 1,
                            )
                        ])
                        await self._publish_survey(session, row, None)
                        await session.commit()
                        created += 1
                except Exception:
                    # 上下文回滚菜品、调研与通知；其他学校及下一分钟仍可继续。
                    failed += 1
                    logger.exception("自动生成口味调研失败 org=%s date=%s meal=%s", org.id, day, meal)
        return {"created_count": created, "failed_count": failed}

    @staticmethod
    def _recipe_description(recipe: dict[str, Any]) -> str | None:
        parts = []
        if recipe.get("cooking_method"):
            parts.append(f"烹饪方式：{recipe['cooking_method']}")
        if recipe.get("remark"):
            parts.append(str(recipe["remark"]).strip())
        return "；".join(item for item in parts if item) or None

    async def _sync_recipe_dishes(
        self,
        session,
        org_id: UUID,
        recipes: list[dict[str, Any]],
        user_id: UUID | None,
    ) -> tuple[list[CanteenDish], dict[str, int]]:
        recipe_ids = {item["recipe_id"] for item in recipes}
        existing = {
            row.recipe_id: row
            for row in await repository.recipe_dishes(
                session,
                org_id,
                recipe_ids,
                for_update=True,
            )
            if row.recipe_id is not None
        }
        result: list[CanteenDish] = []
        created = 0
        updated = 0
        disabled = 0
        for recipe in recipes:
            recipe_id = recipe["recipe_id"]
            row = existing.get(recipe_id)
            if row is None and recipe.get("is_deleted"):
                continue
            active = bool(recipe.get("is_active") and recipe.get("is_formula_confirmed"))
            values = {
                "dish_name": str(recipe.get("recipe_name") or "").strip(),
                "category_code": SLOT_CATEGORY_CODES.get(str(recipe.get("slot_type") or ""), "other"),
                "description": self._recipe_description(recipe),
                "is_active": active,
            }
            if row is None:
                row = CanteenDish(
                    id=uuid7(),
                    org_id=org_id,
                    recipe_id=recipe_id,
                    dish_no=f"RECIPE-{recipe_id.hex.upper()}",
                    **values,
                    created_by=user_id,
                    updated_by=user_id,
                )
                session.add(row)
                created += 1
            else:
                changed = any(getattr(row, key) != value for key, value in values.items())
                if row.deleted_at is not None and not recipe.get("is_deleted"):
                    row.deleted_at = None
                    row.deleted_by = None
                    changed = True
                for key, value in values.items():
                    setattr(row, key, value)
                if changed:
                    row.updated_at = local_now()
                    row.updated_by = user_id
                    session.add(row)
                    updated += 1
            if not active:
                disabled += 1
            result.append(row)
        await session.flush()
        return result, {"created_count": created, "updated_count": updated, "disabled_count": disabled}

    async def sync_recipe_dishes(
        self,
        user: AuthenticatedUser,
        org_id: UUID | None = None,
    ) -> dict[str, Any]:
        if org_id is None:
            raise AppException("请选择同步菜品所属校区")
        recipes = await canteen_plan_service.recipe_dish_catalog()
        async with get_session_context() as session:
            target_org_id = await ensure_campus_org_access(
                session,
                user,
                org_id,
                PERM_DISH_MANAGE,
            )
            rows, summary = await self._sync_recipe_dishes(
                session,
                target_org_id,
                recipes,
                user.user_id,
            )
            await session.commit()
        return {**summary, "total_count": len(rows), "org_id": str(target_org_id)}

    async def meal_menu_options(
        self,
        service_date: date,
        meal_type_code: str,
        user: AuthenticatedUser,
        org_id: UUID | None = None,
    ) -> dict[str, Any]:
        if org_id is None:
            raise AppException("请选择调研所属学校或校区")
        async with get_session_context() as session:
            target_org_id = await ensure_campus_org_access(
                session,
                user,
                org_id,
                PERM_SURVEY_MANAGE,
            )
        menu = await canteen_plan_service.meal_menu(
            org_id=target_org_id,
            service_date=service_date,
            meal_type_code=meal_type_code,
        )
        source_code = menu["source_code"]
        applicable_meals = {meal_type_code, "all"}
        if meal_type_code in {"lunch", "dinner"}:
            applicable_meals.add("lunch_dinner")
        if source_code == "none":
            return {
                "source_code": source_code,
                "message": "该学校、供餐日期和餐次暂无菜谱计划，请先生成并确认菜谱计划",
                "plan": None,
                "dishes": [],
                "dish_ids": [],
                "auto_apply": False,
            }
        if source_code == "ambiguous":
            return {
                "source_code": source_code,
                "message": f"该供餐日期和餐次匹配到 {menu['candidate_count']} 份同级菜谱计划，请先保留一份有效计划",
                "plan": None,
                "dishes": [],
                "dish_ids": [],
                "auto_apply": False,
            }

        plan = menu["plan"]
        plan_dishes = plan["dishes"]
        recipe_ids = {item["recipe_id"] for item in plan_dishes}
        catalog = [
            item
            for item in await canteen_plan_service.recipe_dish_catalog()
            if item["recipe_id"] in recipe_ids
            and item.get("meal_type") in applicable_meals
        ]
        async with get_session_context() as session:
            rows, _ = await self._sync_recipe_dishes(
                session,
                target_org_id,
                catalog,
                user.user_id,
            )
            await session.commit()
        row_by_recipe = {row.recipe_id: row for row in rows if row.recipe_id is not None and row.is_active}
        meal_by_recipe = {item["recipe_id"]: item.get("meal_type") for item in catalog}
        dishes = [
            _dish_row(row_by_recipe[item["recipe_id"]], meal_type=meal_by_recipe.get(item["recipe_id"]))
            for item in plan_dishes
            if item["recipe_id"] in row_by_recipe
        ]
        unavailable_count = len(plan_dishes) - len(dishes)
        if source_code == "official":
            message = f"已从菜谱计划“{plan['plan_name']}”匹配到 {len(dishes)} 道学生供应菜品"
        else:
            message = f"找到草稿计划“{plan['plan_name']}”；请先确认菜谱计划，供应菜品将自动带出"
        if unavailable_count:
            message += f"，另有 {unavailable_count} 道菜尚未确认、已停用或不适用本餐次"
        return {
            "source_code": source_code,
            "message": message,
            "plan": {
                "id": str(plan["plan_id"]),
                "plan_no": plan["plan_no"],
                "plan_name": plan["plan_name"],
                "status_code": plan["status_code"],
            },
            "dishes": dishes,
            "dish_ids": [item["id"] for item in dishes],
            "auto_apply": source_code == "official" and bool(dishes),
        }

    async def _close_expired(self, session) -> None:
        await repository.close_expired(session, local_now())

    async def options(self, user: AuthenticatedUser) -> dict[str, Any]:
        permission = next((key for key in (
            PERM_SURVEY_MANAGE, PERM_DISH_LIST, PERM_SURVEY_LIST, PERM_ANALYTICS_VIEW,
        ) if key in user.permissions), PERM_SURVEY_LIST)
        meal_by_recipe = {
            item["recipe_id"]: item.get("meal_type")
            for item in await canteen_plan_service.recipe_dish_catalog()
        }
        async with get_session_context() as session:
            dishes = await repository.all_active_dishes(session, scoped_conditions(CanteenDish, user, permission))
            organizations = await repository.organizations(session, scoped_conditions(SysOrg, user, permission))
            organization_options = [{"label": org.org_name, "value": str(org.id)} for org in organizations]
        return {
            "dishes": [_dish_row(row, meal_type=meal_by_recipe.get(row.recipe_id)) for row in dishes],
            "organizations": organization_options,
            "default_org_id": next((item["value"] for item in organization_options if item["value"] == str(user.org_id)), None),
            "meal_types": [{"value": key, "label": value, "default_standard": {"breakfast": 5, "lunch": 10, "dinner": 10}[key]} for key, value in MEAL_LABELS.items()],
            "categories": [{"value": key, "label": value} for key, value in CATEGORY_LABELS.items()],
        }

    async def list_dishes(self, params: DishListQuery, user: AuthenticatedUser) -> dict[str, Any]:
        async with get_session_context() as session:
            if params.org_id is not None:
                await ensure_campus_org_access(
                    session,
                    user,
                    params.org_id,
                    PERM_DISH_LIST,
                )
            rows, total = await repository.list_dishes(session, params, scoped_conditions(CanteenDish, user, PERM_DISH_LIST))
        return {"list": [_dish_row(row) for row in rows], "total": total, "page": params.page, "page_size": params.page_size}

    async def create_dish(self, payload: DishWrite, user: AuthenticatedUser) -> dict[str, Any]:
        resolved_org_id = resolve_write_org_id(user, payload.org_id, PERM_DISH_MANAGE)
        async with get_session_context() as session:
            org_id = await ensure_campus_org(session, user, resolved_org_id)
            if await repository.dish_no_exists(session, org_id, payload.dish_no):
                raise AppException("菜品编码已存在", status_code=status.HTTP_409_CONFLICT)
            row = CanteenDish(org_id=org_id, **payload.model_dump(exclude={"org_id"}), created_by=user.user_id, updated_by=user.user_id)
            session.add(row)
            await session.commit()
            await session.refresh(row)
        return _dish_row(row)

    async def update_dish(self, dish_id: str, payload: DishWrite, user: AuthenticatedUser) -> dict[str, Any]:
        async with get_session_context() as session:
            row = await repository.dish(session, _uuid(dish_id, "菜品ID"), scoped_conditions(CanteenDish, user, PERM_DISH_MANAGE))
            if not row:
                raise AppException("菜品不存在", status_code=404)
            if row.recipe_id is not None:
                raise AppException("来源于菜谱与配方的菜品请在菜谱页面维护", status_code=409)
            ensure_org_access(user, row.org_id, PERM_DISH_MANAGE)
            if await repository.dish_no_exists(session, row.org_id, payload.dish_no, row.id):
                raise AppException("菜品编码已存在", status_code=409)
            for key, value in payload.model_dump(exclude={"org_id"}).items():
                setattr(row, key, value)
            row.updated_by = user.user_id
            session.add(row)
            await session.commit()
        return _dish_row(row)

    async def delete_dish(self, dish_id: str, user: AuthenticatedUser) -> dict[str, Any]:
        async with get_session_context() as session:
            row = await repository.dish(session, _uuid(dish_id, "菜品ID"), scoped_conditions(CanteenDish, user, PERM_DISH_MANAGE))
            if not row:
                raise AppException("菜品不存在", status_code=404)
            if row.recipe_id is not None:
                raise AppException("来源于菜谱与配方的菜品不能在档案中删除，请在菜谱页面停用", status_code=409)
            row.deleted_at = local_now(); row.deleted_by = user.user_id; row.is_active = False; row.updated_by = user.user_id
            session.add(row); await session.commit()
        return {"id": dish_id}

    async def _survey_dishes(self, session, payload: SurveyWrite, org_id: UUID, user_id: UUID) -> list[CanteenSurveyDish]:
        dishes = await repository.dishes(session, payload.dish_ids)
        by_id = {row.id: row for row in dishes}
        if len(by_id) != len(payload.dish_ids) or any(row.org_id != org_id or not row.is_active for row in dishes):
            raise AppException("包含不存在、已停用或不属于当前组织的菜品")
        return [CanteenSurveyDish(org_id=org_id, survey_id=uuid4(), dish_id=dish.id, dish_no_snapshot=dish.dish_no, dish_name_snapshot=dish.dish_name, category_code_snapshot=dish.category_code, sort_no=index, created_by=user_id, updated_by=user_id) for index, dish in enumerate((by_id[item] for item in payload.dish_ids), 1)]

    async def create_survey(self, payload: SurveyWrite, user: AuthenticatedUser) -> dict[str, Any]:
        if payload.org_id is None:
            raise AppException("请选择调研所属学校或校区")
        async with get_session_context() as session:
            org_id = await ensure_campus_org_access(
                session,
                user,
                payload.org_id,
                PERM_SURVEY_MANAGE,
            )
            if await repository.survey_exists(session, org_id, payload.service_date, payload.meal_type_code):
                raise AppException("该日期和餐次已存在调研", status_code=409)
            dishes = await self._survey_dishes(session, payload, org_id, user.user_id)
            title = (payload.title or f"{payload.service_date.isoformat()} {MEAL_LABELS[payload.meal_type_code]}菜品口味调研").strip()
            row = CanteenSurvey(
                org_id=org_id, title=title, service_date=payload.service_date, meal_type_code=payload.meal_type_code,
                meal_standard=payload.meal_standard, start_at=parse_datetime_input(payload.start_at), end_at=parse_datetime_input(payload.end_at),
                qr_token=uuid4().hex, created_by=user.user_id, updated_by=user.user_id,
            )
            session.add(row); await session.flush(); await repository.replace_survey_dishes(session, row.id, dishes); await session.commit()
        return await self.detail(str(row.id), user)

    async def update_survey(self, survey_id: str, payload: SurveyWrite, user: AuthenticatedUser) -> dict[str, Any]:
        async with get_session_context() as session:
            row = await repository.survey(session, _uuid(survey_id, "调研ID"), scoped_conditions(CanteenSurvey, user, PERM_SURVEY_MANAGE), True)
            if not row: raise AppException("调研不存在", status_code=404)
            if row.status_code != "draft": raise AppException("仅草稿可以修改", status_code=409)
            if payload.org_id is not None and payload.org_id != row.org_id:
                raise AppException("调研所属组织不可修改", status_code=409)
            if await repository.survey_exists(session, row.org_id, payload.service_date, payload.meal_type_code, row.id):
                raise AppException("该日期和餐次已存在调研", status_code=409)
            dishes = await self._survey_dishes(session, payload, row.org_id, user.user_id)
            row.title = (payload.title or f"{payload.service_date.isoformat()} {MEAL_LABELS[payload.meal_type_code]}菜品口味调研").strip()
            row.service_date = payload.service_date; row.meal_type_code = payload.meal_type_code; row.meal_standard = payload.meal_standard
            row.start_at = parse_datetime_input(payload.start_at); row.end_at = parse_datetime_input(payload.end_at); row.updated_by = user.user_id
            session.add(row); await repository.replace_survey_dishes(session, row.id, dishes); await session.commit()
        return await self.detail(survey_id, user)

    async def list_surveys(self, params: SurveyListQuery, user: AuthenticatedUser) -> dict[str, Any]:
        async with get_session_context() as session:
            await self._close_expired(session)
            rows, total = await repository.list_surveys(session, params, scoped_conditions(CanteenSurvey, user, PERM_SURVEY_LIST))
            await session.commit()
        return {"list": [_survey_row(row, dish_count=dishes, submission_count=submissions) for row, dishes, submissions in rows], "total": total, "page": params.page, "page_size": params.page_size}

    async def detail(self, survey_id: str, user: AuthenticatedUser) -> dict[str, Any]:
        async with get_session_context() as session:
            await self._close_expired(session)
            row = await repository.survey(session, _uuid(survey_id, "调研ID"), scoped_conditions(CanteenSurvey, user, PERM_SURVEY_LIST))
            if not row: raise AppException("调研不存在", status_code=404)
            dishes = await repository.survey_dishes(session, row.id)
            submissions = await repository.submissions(session, row.id)
            ratings = await repository.ratings(session, [item.id for item in submissions])
            await session.commit()
        data = _survey_row(row, dish_count=len(dishes), submission_count=len(submissions))
        data["dishes"] = self._dish_statistics(dishes, ratings)
        data["overall_average"] = _average(item.overall_rating for item in submissions)
        data["comments"] = [item.comment.strip() for item in submissions if (item.comment or "").strip()]
        return data

    @staticmethod
    def _dish_statistics(dishes: list[CanteenSurveyDish], ratings: list[CanteenDishRating], *, combine_dishes: bool = False) -> list[dict[str, Any]]:
        keys = {dish.id: dish.dish_id if combine_dishes else dish.id for dish in dishes}
        grouped = defaultdict(list)
        for rating in ratings:
            if rating.survey_dish_id in keys:
                grouped[keys[rating.survey_dish_id]].append(rating)
        # 跨场次分析按稳定菜品 ID 合并，以最近场次的名称快照展示。
        selected = {keys[dish.id]: dish for dish in dishes}
        result = []
        for key, dish in selected.items():
            rows = grouped[key]
            count = len(rows)
            avg = lambda field: _average((getattr(item, field) for item in rows), empty=None)
            repeat_answers = [item.wish_repeat for item in rows if item.wish_repeat is not None]
            result.append({
                "id": str(dish.id), "dish_id": str(dish.dish_id), "dish_no": dish.dish_no_snapshot, "dish_name": dish.dish_name_snapshot,
                "category_code": dish.category_code_snapshot, "response_count": count, "overall_rating": avg("overall_rating"),
                "temperature_rating": avg("temperature_rating"), "portion_rating": avg("portion_rating"), "appearance_rating": avg("appearance_rating"),
                "positive_rate": round(sum(item.overall_rating >= 4 for item in rows) * 100 / count, 1) if count else 0,
                "wish_repeat_rate": round(sum(repeat_answers) * 100 / len(repeat_answers), 1) if repeat_answers else None,
                "saltiness": dict(Counter(item.saltiness_code for item in rows if item.saltiness_code is not None)), "oiliness": dict(Counter(item.oiliness_code for item in rows if item.oiliness_code is not None)),
                "comments": [item.comment.strip() for item in rows if (item.comment or "").strip()],
            })
        return result

    @staticmethod
    def _respondent_rows(
        submissions: list[CanteenSubmission],
        ratings: list[CanteenDishRating],
        dishes: list[CanteenSurveyDish],
        profiles: dict[UUID, dict[str, str]],
    ) -> list[dict[str, Any]]:
        dish_by_id = {item.id: item for item in dishes}
        grouped_ratings: dict[UUID, list[CanteenDishRating]] = defaultdict(list)
        for rating in ratings:
            grouped_ratings[rating.submission_id].append(rating)

        rows = []
        for submission in reversed(submissions):
            profile = profiles.get(submission.student_id, {})
            dish_ratings = []
            for rating in grouped_ratings[submission.id]:
                dish = dish_by_id.get(rating.survey_dish_id)
                if dish is None:
                    continue
                dish_ratings.append(
                    {
                        "dish_name": dish.dish_name_snapshot,
                        "overall_rating": rating.overall_rating,
                        "saltiness_code": rating.saltiness_code,
                        "oiliness_code": rating.oiliness_code,
                        "temperature_rating": rating.temperature_rating,
                        "portion_rating": rating.portion_rating,
                        "appearance_rating": rating.appearance_rating,
                        "wish_repeat": rating.wish_repeat,
                        "comment": rating.comment,
                    }
                )
            rows.append(
                {
                    "submission_id": str(submission.id),
                    "student_name": profile.get("student_name") or "学生档案已停用",
                    "student_no": profile.get("student_no") or "-",
                    "class_name": submission.class_name_snapshot or "未分班",
                    "grade_level": submission.grade_level_snapshot,
                    "overall_rating": submission.overall_rating,
                    "comment": submission.comment,
                    "submitted_at": format_display_datetime(submission.submitted_at),
                    "rated_dish_count": len(dish_ratings),
                    "dish_ratings": dish_ratings,
                }
            )
        return rows

    async def respondents(self, survey_id: str, user: AuthenticatedUser) -> dict[str, Any]:
        async with get_session_context() as session:
            row = await repository.survey(
                session,
                _uuid(survey_id, "调研ID"),
                scoped_conditions(CanteenSurvey, user, PERM_SURVEY_MANAGE),
            )
            if not row:
                raise AppException("调研不存在", status_code=404)
            dishes = await repository.survey_dishes(session, row.id)
            submissions = await repository.submissions(session, row.id)
            ratings = await repository.ratings(session, [item.id for item in submissions])
            profiles = await repository.student_profiles(
                session, [item.student_id for item in submissions]
            )
        return {
            "list": self._respondent_rows(submissions, ratings, dishes, profiles),
            "total": len(submissions),
        }

    async def _publish_survey(self, session, row: CanteenSurvey, user_id: UUID | None) -> None:
        """发布和通知处于同一事务；收件范围不允许配置路由扩大。"""
        now = local_now()
        if row.status_code != "draft":
            raise AppException("仅草稿可以发布", status_code=409)
        if row.end_at <= now:
            raise AppException("截止时间已过，无法发布")
        if not await repository.survey_dishes(session, row.id):
            raise AppException("请至少添加一道菜")
        student_user_ids = await repository.student_user_ids(session, row.org_id)
        if not student_user_ids:
            raise AppException("该学校或校区范围内没有已绑定账号的在校学生，无法发布调研通知", status_code=409)
        result = await notify(
            session, scene_key=SURVEY_PUBLISHED_SCENE,
            recipients=student_user_ids, recipient_limit=student_user_ids,
            actors={"students": student_user_ids}, business_type_code="canteen_survey",
            business_id=row.id,
            payload={
                "title": "菜品口味调研已发布",
                "content": f"{row.title}已发布，请于{format_display_datetime(row.end_at)}前完成评价。",
            },
            org_id=row.org_id, event_key=f"{SURVEY_PUBLISHED_SCENE}:{row.id}:publish",
            redirect_url=f"/pages/taste-survey/index?token={row.qr_token}",
            source_module_code="edu_canteen", created_by=user_id,
        )
        if result.skipped_reason in {"scene_not_configured", "scene_disabled"}:
            raise AppException("菜品调研通知场景未启用，请先升级教育应用配置", status_code=409)
        if result.skipped_reason == "no_recipients":
            raise AppException("该学校或校区范围内没有可接收通知的有效学生账号", status_code=409)
        row.status_code = "published"
        row.published_at = now
        row.updated_by = user_id

    async def transition(self, survey_id: str, action: str, user: AuthenticatedUser) -> dict[str, Any]:
        async with get_session_context() as session:
            row = await repository.survey(session, _uuid(survey_id, "调研ID"), scoped_conditions(CanteenSurvey, user, PERM_SURVEY_MANAGE), True)
            if not row: raise AppException("调研不存在", status_code=404)
            now = local_now()
            if action == "publish":
                await self._publish_survey(session, row, user.user_id)
            elif action == "close":
                if row.status_code != "published": raise AppException("仅进行中的调研可以结束", status_code=409)
                row.status_code = "closed"; row.closed_at = now
            row.updated_by = user.user_id; session.add(row); await session.commit()
        return await self.detail(survey_id, user)

    async def delete_survey(self, survey_id: str, user: AuthenticatedUser) -> dict[str, Any]:
        async with get_session_context() as session:
            row = await repository.survey(session, _uuid(survey_id, "调研ID"), scoped_conditions(CanteenSurvey, user, PERM_SURVEY_MANAGE), True)
            if not row: raise AppException("调研不存在", status_code=404)
            if row.status_code == "published": raise AppException("请先结束进行中的调研再删除", status_code=409)
            if await repository.has_submissions(session, row.id):
                raise AppException("调研已有答卷，不能删除", status_code=409)
            row.deleted_at = local_now(); row.deleted_by = user.user_id; session.add(row); await session.commit()
        return {"id": survey_id}

    async def _student(self, session, user: AuthenticatedUser, day: date, org_id: UUID | None = None):
        if user.org_id is None:
            raise AppException("当前账号未绑定学校或校区", status_code=403)
        context = await repository.student_context(session, user.party_id, day, user.org_id, user_id=user.user_id)
        if not context: raise AppException("当前账号未关联在校学生", status_code=403)
        student, _class = context
        if org_id is not None and not await repository.survey_covers_org(session, org_id, student.org_id):
            raise AppException("当前学生不在该调研学校或校区范围内", status_code=403)
        return context

    async def mobile_list(self, user: AuthenticatedUser) -> dict[str, Any]:
        async with get_session_context() as session:
            await self._close_expired(session)
            student, _ = await self._student(session, user, local_now().date())
            rows = await repository.mobile_surveys(session, student.org_id, student.id)
            await session.commit()
        return {"list": [{**_survey_row(survey, dish_count=count), "submitted": submission is not None, "submitted_at": format_display_datetime(submission.submitted_at) if submission else None} for survey, count, submission in rows]}

    async def mobile_detail(self, survey_ref: str, user: AuthenticatedUser) -> dict[str, Any]:
        async with get_session_context() as session:
            await self._close_expired(session)
            survey = await repository.survey_by_token(session, survey_ref) if len(survey_ref) == 32 else await repository.survey(session, _uuid(survey_ref, "调研ID"))
            if not survey: raise AppException("调研不存在或二维码无效", status_code=404)
            student, _ = await self._student(session, user, survey.service_date, survey.org_id)
            dishes = await repository.survey_dishes(session, survey.id)
            submission = await repository.submission(session, survey.id, student.id)
            ratings = await repository.ratings(session, [submission.id]) if submission else []
            await session.commit()
        data = _survey_row(survey, dish_count=len(dishes))
        existing = {item.survey_dish_id: item for item in ratings}
        data["submitted"] = submission is not None
        data["overall_rating"] = submission.overall_rating if submission else None
        data["comment"] = submission.comment if submission else None
        data["dishes"] = [{
            "id": str(item.id), "dish_id": str(item.dish_id), "dish_no": item.dish_no_snapshot, "dish_name": item.dish_name_snapshot,
            "category_code": item.category_code_snapshot,
            "rating": ({key: value for key, value in vars(existing[item.id]).items() if key in {"overall_rating", "saltiness_code", "oiliness_code", "temperature_rating", "portion_rating", "appearance_rating", "wish_repeat", "comment"}} if item.id in existing else None),
        } for item in dishes]
        return data

    async def submit(self, survey_ref: str, payload: SubmissionWrite, user: AuthenticatedUser) -> dict[str, Any]:
        async with get_session_context() as session:
            survey = await repository.survey_by_token(session, survey_ref) if len(survey_ref) == 32 else await repository.survey(session, _uuid(survey_ref, "调研ID"), for_update=True)
            if not survey: raise AppException("调研不存在或二维码无效", status_code=404)
            now = local_now()
            if survey.status_code != "published" or now < survey.start_at or now >= survey.end_at:
                raise AppException("调研未开始或已结束", status_code=409)
            student, class_row = await self._student(session, user, survey.service_date, survey.org_id)
            allowed = {row.id for row in await repository.survey_dishes(session, survey.id)}
            if any(item.survey_dish_id not in allowed for item in payload.ratings): raise AppException("包含不属于本次调研的菜品")
            submission = await repository.submission(session, survey.id, student.id, True)
            if submission is None:
                submission = CanteenSubmission(org_id=survey.org_id, survey_id=survey.id, student_id=student.id, respondent_user_id=user.user_id, overall_rating=payload.overall_rating, comment=payload.comment, submitted_at=now, created_by=user.user_id, updated_by=user.user_id)
            submission.overall_rating = payload.overall_rating; submission.comment = payload.comment; submission.submitted_at = now; submission.updated_by = user.user_id
            submission.class_id_snapshot = class_row.id if class_row else None; submission.class_name_snapshot = class_row.class_name if class_row else None; submission.grade_level_snapshot = class_row.grade_level if class_row else None
            ratings = [CanteenDishRating(org_id=survey.org_id, submission_id=submission.id, created_by=user.user_id, updated_by=user.user_id, **item.model_dump()) for item in payload.ratings]
            await repository.save_submission(session, submission, ratings); await session.commit()
        return {"survey_id": str(survey.id), "submitted_at": format_display_datetime(now), "updated": True}

    async def import_sales(self, content: bytes, filename: str, user: AuthenticatedUser) -> dict[str, Any]:
        rows = parse_sales_workbook(content, filename)
        org_id = resolve_write_org_id(user, None, PERM_SALES_IMPORT)
        created = updated = 0
        async with get_session_context() as session:
            dishes = await repository.all_active_dishes(session, scoped_conditions(CanteenDish, user, PERM_DISH_LIST))
            by_no = {item.dish_no: item for item in dishes}
            errors = []
            for row_no, data in rows:
                dish = by_no.get(data["dish_no"])
                if not dish:
                    errors.append({"row": row_no, "message": f"菜品编码 {data['dish_no']} 不存在"}); continue
                sale = CanteenSale(org_id=org_id, dish_id=dish.id, service_date=data["service_date"], meal_type_code=data["meal_type_code"], supplied_quantity=data["supplied"], sold_quantity=data["sold"], remaining_quantity=data["remaining"], created_by=user.user_id, updated_by=user.user_id)
                if await repository.upsert_sale(session, sale): created += 1
                else: updated += 1
            if errors:
                await session.rollback()
                return {"created": 0, "updated": 0, "errors": errors}
            await session.commit()
        return {"created": created, "updated": updated, "errors": []}

    async def sales(self, query: AnalyticsQuery, user: AuthenticatedUser) -> dict[str, Any]:
        async with get_session_context() as session:
            rows = await repository.list_sales(session, query, scoped_conditions(CanteenSale, user, PERM_SALES_LIST))
        return {"list": [{"id": str(sale.id), "service_date": sale.service_date.isoformat(), "meal_type_code": sale.meal_type_code, "meal_type_label": MEAL_LABELS.get(sale.meal_type_code), "dish_id": str(dish.id), "dish_no": dish.dish_no, "dish_name": dish.dish_name, "supplied_quantity": sale.supplied_quantity, "sold_quantity": sale.sold_quantity, "remaining_quantity": sale.remaining_quantity, "sell_through_rate": round(sale.sold_quantity * 100 / sale.supplied_quantity, 1) if sale.supplied_quantity else 0} for sale, dish in rows]}

    async def analytics(self, query: AnalyticsQuery, user: AuthenticatedUser) -> dict[str, Any]:
        async with get_session_context() as session:
            surveys = await repository.analytics_surveys(session, query, scoped_conditions(CanteenSurvey, user, PERM_ANALYTICS_VIEW))
            survey_dishes = []
            submissions = []
            for survey in surveys:
                survey_dishes.extend(await repository.survey_dishes(session, survey.id))
                submissions.extend(await repository.submissions(session, survey.id))
            if query.dish_id:
                survey_dishes = [item for item in survey_dishes if item.dish_id == query.dish_id]
            ratings = await repository.ratings(session, [item.id for item in submissions])
            if query.dish_id:
                allowed_ids = {item.id for item in survey_dishes}
                ratings = [item for item in ratings if item.survey_dish_id in allowed_ids]
            sales = await repository.list_sales(session, query, scoped_conditions(CanteenSale, user, PERM_ANALYTICS_VIEW, data_scope="organization"))
        dish_stats = self._dish_statistics(survey_dishes, ratings, combine_dishes=True)
        sales_by_dish = defaultdict(lambda: {"supplied": 0, "sold": 0, "remaining": 0})
        for sale, _ in sales:
            bucket = sales_by_dish[sale.dish_id]; bucket["supplied"] += sale.supplied_quantity; bucket["sold"] += sale.sold_quantity; bucket["remaining"] += sale.remaining_quantity
        for item in dish_stats:
            sale = sales_by_dish[UUID(item["dish_id"])]
            item.update({"supplied_quantity": sale["supplied"], "sold_quantity": sale["sold"], "remaining_quantity": sale["remaining"], "sell_through_rate": round(sale["sold"] * 100 / sale["supplied"], 1) if sale["supplied"] else 0})
        scored = [item for item in dish_stats if item["response_count"]]
        avg_score = mean([item["overall_rating"] for item in scored]) if scored else 0
        with_sales = [item for item in dish_stats if item["supplied_quantity"]]
        avg_sell = mean([item["sell_through_rate"] for item in with_sales]) if with_sales else 0
        for item in dish_stats:
            score = item["overall_rating"] or 0
            item["quadrant"] = ("高分畅销" if score >= avg_score and item["sell_through_rate"] >= avg_sell else "高分滞销" if score >= avg_score else "低分畅销" if item["sell_through_rate"] >= avg_sell else "低分滞销")
        trend = []
        surveys_by_id = {item.id: item for item in surveys}
        by_day_meal = defaultdict(list)
        for survey in surveys:
            by_day_meal[(survey.service_date, survey.meal_type_code)]
        for item in submissions:
            survey = surveys_by_id[item.survey_id]
            by_day_meal[(survey.service_date, survey.meal_type_code)].append(item.overall_rating)
        for (day, meal), values in sorted(by_day_meal.items()):
            trend.append({"date": day.isoformat(), "meal_type_code": meal, "meal_type_label": MEAL_LABELS[meal], "average_rating": _average(values), "responses": len(values)})
        all_comments = [item.comment.strip() for item in submissions if (item.comment or "").strip()] + [item.comment.strip() for item in ratings if (item.comment or "").strip()]
        words = Counter(token for comment in all_comments for token in re.findall(r"[\u4e00-\u9fff]{2,8}", comment) if token not in {"感觉", "比较", "希望", "可以", "菜品"})
        groups = []
        if query.group_by:
            grouped = defaultdict(list)
            for item in submissions:
                key = item.class_name_snapshot if query.group_by == "class" else (f"{item.grade_level_snapshot}年级" if item.grade_level_snapshot else None)
                if key: grouped[key].append(item.overall_rating)
            groups = [{"name": key, "count": len(values), "average_rating": _average(values)} for key, values in grouped.items() if len(values) >= 5]
        meals = []
        for meal, label in MEAL_LABELS.items():
            meal_surveys = [item for item in surveys if item.meal_type_code == meal]
            survey_ids = {item.id for item in meal_surveys}
            responses = [item for item in submissions if item.survey_id in survey_ids]
            scores = [item.overall_rating for item in responses if item.overall_rating is not None]
            meals.append({
                "meal_type_code": meal, "meal_type_label": label,
                "survey_count": len(meal_surveys), "response_count": len(responses),
                "rated_response_count": len(scores), "overall_rating": _average(scores),
                "positive_rate": round(sum(value >= 4 for value in scores) * 100 / len(scores), 1) if scores else None,
            })
        return {
            "period": {"month": query.month, "date_from": query.date_from, "date_to": query.date_to},
            "summary": {"survey_count": len(surveys), "response_count": len(submissions), "overall_rating": _average(item.overall_rating for item in submissions), "dish_count": len({item.dish_id for item in survey_dishes}), "sold_quantity": sum(item.sold_quantity for item, _ in sales), "supplied_quantity": sum(item.supplied_quantity for item, _ in sales)},
            "dishes": dish_stats, "trend": trend, "meals": meals, "keywords": [{"name": key, "count": count} for key, count in words.most_common(20)], "comments": all_comments, "groups": groups,
        }


service = CanteenService()

__all__ = ["service"]
