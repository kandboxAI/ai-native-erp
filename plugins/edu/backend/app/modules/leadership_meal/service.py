from collections import defaultdict
from datetime import date
from typing import Any
from uuid import UUID

from starlette.concurrency import run_in_threadpool

from app.auth.schemas import AuthenticatedUser
from app.core.exceptions import AppException
from app.framework.datetime_local import format_display_datetime, local_now
from app.framework.db.session import get_session_context

from .catalog import PERM_CREATE, PERM_DELETE, PERM_VIEW_ALL
from app.modules.file.service import PHOTO_MAX_BYTES, register_file_access, register_file_scene, service as file_service
from app.modules.canteen.service import service as canteen_service
from app.modules.user_profile.public import business_account_choices

from .models import LeadershipMealRecord
from .repository import repository
from .schemas import MAX_PHOTOS_PER_RECORD, LeadershipMealCreate, LeadershipMealQuery
from .excel import build_records_workbook, photo_thumbnail

MEAL_LABELS = {"lunch": "午餐", "dinner": "晚餐"}
EXPORT_LIMIT = 10000
EXPORT_PHOTO_LIMIT = 300
# 现场照片统一使用文件模块（file-attachment-design.md）
BUSINESS_TYPE = "edu_safe_leadership_meal"
SCENE_PHOTO = "leadership_meal_photo"
register_file_scene(SCENE_PHOTO, kinds={"image"}, max_bytes=PHOTO_MAX_BYTES, max_count=MAX_PHOTOS_PER_RECORD)


def _uuid(value: str, label: str) -> UUID:
    try:
        return UUID(value)
    except (TypeError, ValueError) as exc:
        raise AppException(f"{label}格式不正确", status_code=422) from exc


def _record_item(
    row: LeadershipMealRecord,
    photos: list[dict[str, Any]],
    *,
    can_delete: bool,
    leaders=(),
    foods=(),
) -> dict[str, Any]:
    return {
        "id": str(row.id),
        "service_date": row.service_date.isoformat(),
        "meal_type_code": row.meal_type_code,
        "meal_type_label": MEAL_LABELS[row.meal_type_code],
        "leader_names": row.leader_names,
        "leaders": [{"user_id": str(leader.user_id), "user_name_snapshot": leader.user_name_snapshot}
                    for leader in leaders],
        "menu_plan_id": str(row.menu_plan_id) if row.menu_plan_id else None,
        "food_names_snapshot": row.food_names_snapshot,
        "foods": [{"recipe_id": str(food.recipe_id) if food.recipe_id else None,
                   "food_name_snapshot": food.food_name_snapshot} for food in foods],
        "dining_summary": row.dining_summary,
        "issues": row.issues,
        "reporter_name": row.reporter_name_snapshot,
        "submitted_at": format_display_datetime(row.submitted_at),
        "photos": photos,
        "can_delete": can_delete,
    }


class LeadershipMealService:
    async def leader_options(self, current_user: AuthenticatedUser, keyword: str = ""):
        if current_user.org_id is None:
            raise AppException("当前账号未关联组织", status_code=403)
        async with get_session_context() as session:
            accounts = await business_account_choices(
                session, current_user, current_user.org_id, PERM_CREATE, keyword=keyword,
            )
        return {"items": [{**account, "user_id": str(account["user_id"])} for account in accounts[:50]],
                "has_more": len(accounts) > 50}

    async def _menu_context(self, session, day, meal_type, current_user, *, for_update=False):
        if current_user.org_id is None:
            raise AppException("当前账号未关联组织", status_code=403)
        org_id = await repository.org_for_create(session, current_user)
        if org_id is None:
            raise AppException("当前组织已停用或不在陪餐填报的数据范围内", status_code=403)
        menu = await canteen_service.meal_menu(
            org_id=current_user.org_id, service_date=day, meal_type_code=meal_type,
            session=session, for_update=for_update, audience="all",
        )
        if menu["source_code"] == "ambiguous":
            raise AppException("当天该餐次匹配到多份食谱，请先由食堂管理人员确认唯一食谱后重试", status_code=409)
        return menu

    async def food_options(self, day: date, meal_type: str, current_user: AuthenticatedUser):
        async with get_session_context() as session:
            menu = await self._menu_context(session, day, meal_type, current_user)
        plan = menu["plan"]
        return {
            "menu_plan_id": str(plan["plan_id"]) if plan else None,
            "can_manual": menu["source_code"] == "none",
            "items": [{"recipe_id": str(item["recipe_id"]), "food_name": item["recipe_name"]}
                      for item in plan["dishes"]] if plan else [],
        }

    async def export(
        self, query: LeadershipMealQuery, current_user: AuthenticatedUser
    ) -> bytes:
        photos_by_record: dict[str, list[bytes | None]] = defaultdict(list)
        async with get_session_context() as session:
            rows = await repository.export_records(
                session, query, current_user, limit=EXPORT_LIMIT + 1,
            )
            if len(rows) > EXPORT_LIMIT:
                raise AppException("导出记录超过 10000 条，请缩小查询范围后重试", status_code=422)
            org_by_record = {row.id: row.org_id for row in rows}
            attachments = await file_service.list_for_business(
                session, BUSINESS_TYPE, list(org_by_record), scene_code=SCENE_PHOTO,
            )
            attachments = [file for file in attachments if org_by_record.get(file.business_id) == file.org_id]
            if len(attachments) > EXPORT_PHOTO_LIMIT:
                raise AppException(
                    f"导出照片超过 {EXPORT_PHOTO_LIMIT} 张，请缩小查询范围后重试", status_code=422,
                )
            for file in attachments:
                try:
                    _, content = await file_service.read_bound_for_ingest(
                        session, file.id, org_id=file.org_id, scene_code=SCENE_PHOTO,
                        business_type_code=BUSINESS_TYPE, business_id=file.business_id, lock=False,
                    )
                except AppException as exc:
                    if exc.status_code not in {404, 409, 413, 422}:
                        raise
                    thumbnail = None
                else:
                    thumbnail = await run_in_threadpool(photo_thumbnail, content)
                photos_by_record[str(file.business_id)].append(thumbnail)
            items = [_record_item(row, [], can_delete=False) for row in rows]
        return await run_in_threadpool(build_records_workbook, items, photos_by_record)

    async def create(
        self, payload: LeadershipMealCreate, current_user: AuthenticatedUser
    ) -> dict[str, Any]:
        if current_user.org_id is None:
            raise AppException("当前账号未关联组织", status_code=403)
        async with get_session_context() as session:
            menu = await self._menu_context(
                session, payload.service_date, payload.meal_type_code, current_user, for_update=True,
            )
            plan = menu["plan"]
            if menu["source_code"] == "none":
                if payload.recipe_ids or not payload.manual_food_names:
                    raise AppException("当天该餐次没有食谱，请手动填写陪餐食品", status_code=409)
                foods = [{"food_name_snapshot": name} for name in payload.manual_food_names]
            else:
                if payload.manual_food_names or payload.menu_plan_id != plan["plan_id"]:
                    raise AppException("当天食谱已更新，请刷新后重新选择陪餐食品", status_code=409)
                dishes = {item["recipe_id"]: item for item in plan["dishes"]}
                if any(recipe_id not in dishes for recipe_id in payload.recipe_ids):
                    raise AppException("所选食品不属于当天该餐次的食谱，请刷新后重新选择", status_code=422)
                foods = [{"recipe_id": recipe_id, "food_name_snapshot": dishes[recipe_id]["recipe_name"]}
                         for recipe_id in payload.recipe_ids]
            if any(not food["food_name_snapshot"].strip() or len(food["food_name_snapshot"]) > 200 for food in foods):
                raise AppException("食品名称须为1至200字，请先修正食谱中的名称", status_code=422)
            accounts = await business_account_choices(
                session, current_user, current_user.org_id, PERM_CREATE, user_ids=payload.leader_user_ids,
            )
            account_map = {account["user_id"]: account for account in accounts}
            if any(user_id not in account_map for user_id in payload.leader_user_ids):
                raise AppException("所选陪餐领导账号已停用、已移出当前组织或不在可选范围内，请重新选择", status_code=422)
            accounts = [account_map[user_id] for user_id in payload.leader_user_ids]
            leader_names = "、".join(account["display_name"] for account in accounts)
            if len(leader_names) > 500:
                raise AppException("陪餐领导姓名总长度超过500字，请减少选择人数", status_code=422)
            if await repository.duplicate_exists(
                session,
                org_id=current_user.org_id,
                user_id=current_user.user_id,
                service_date=payload.service_date,
                meal_type_code=payload.meal_type_code,
            ):
                raise AppException(
                    f"您已提交{payload.service_date.isoformat()}的{MEAL_LABELS[payload.meal_type_code]}陪餐记录",
                    status_code=409,
                )
            now = local_now()
            row = LeadershipMealRecord(
                org_id=current_user.org_id,
                service_date=payload.service_date,
                meal_type_code=payload.meal_type_code,
                leader_names=leader_names,
                menu_plan_id=plan["plan_id"] if plan else None,
                food_names_snapshot="\n".join(food["food_name_snapshot"] for food in foods),
                dining_summary=payload.dining_summary,
                issues=payload.issues,
                reporter_name_snapshot=current_user.display_name or "校园用户",
                submitted_at=now,
                created_by=current_user.user_id,
                updated_by=current_user.user_id,
            )
            await repository.save_record(session, row)
            leaders = await repository.save_leaders(session, row, accounts, current_user)
            saved_foods = await repository.save_foods(session, row, foods, current_user)
            await file_service.bind(
                session, payload.photo_ids, user=current_user, org_id=row.org_id, scene_code=SCENE_PHOTO,
                business_type_code=BUSINESS_TYPE, business_id=row.id,
            )
            await session.commit()
            photos = await file_service.items_for_business(session, BUSINESS_TYPE, [row.id])
        return _record_item(
            row, photos[row.id], can_delete=PERM_DELETE in current_user.permissions, leaders=leaders, foods=saved_foods,
        )

    async def list(
        self, query: LeadershipMealQuery, current_user: AuthenticatedUser
    ) -> dict[str, Any]:
        async with get_session_context() as session:
            rows, total = await repository.list_records(session, query, current_user)
            leaders = await repository.leaders_for_records(session, rows)
            foods = await repository.foods_for_records(session, rows)
            photos = await file_service.items_for_business(session, BUSINESS_TYPE, [row.id for row in rows])
        can_delete = PERM_DELETE in current_user.permissions
        return {
            "items": [
                _record_item(row, photos.get(row.id, []), can_delete=can_delete, leaders=leaders.get(row.id, []), foods=foods.get(row.id, []))
                for row in rows
            ],
            "total": total,
            "page": query.page,
            "page_size": query.page_size,
            "view_all": PERM_VIEW_ALL in current_user.permissions,
            "can_delete": can_delete,
        }

    async def detail(
        self, record_id: str, current_user: AuthenticatedUser
    ) -> dict[str, Any]:
        parsed_id = _uuid(record_id, "记录ID")
        async with get_session_context() as session:
            row = await repository.record(session, parsed_id, current_user)
            if row is None:
                raise AppException("陪餐记录不存在或无权查看", status_code=404)
            photos = (await file_service.items_for_business(session, BUSINESS_TYPE, [row.id]))[row.id]
            leaders = (await repository.leaders_for_records(session, [row])).get(row.id, [])
            foods = (await repository.foods_for_records(session, [row])).get(row.id, [])
        return _record_item(
            row, photos, can_delete=PERM_DELETE in current_user.permissions, leaders=leaders, foods=foods,
        )

    async def today_status(
        self, current_user: AuthenticatedUser
    ) -> dict[str, Any]:
        today = local_now().date()
        async with get_session_context() as session:
            submitted = await repository.submitted_meal_types(
                session, today, current_user
            )
        return {
            "date": today.isoformat(),
            "lunch_submitted": "lunch" in submitted,
            "dinner_submitted": "dinner" in submitted,
        }

    async def delete(
        self, record_id: str, current_user: AuthenticatedUser
    ) -> dict[str, str]:
        parsed_id = _uuid(record_id, "记录ID")
        async with get_session_context() as session:
            row = await repository.record(
                session, parsed_id, current_user, for_delete=True
            )
            if row is None:
                raise AppException("陪餐记录不存在", status_code=404)
            now = local_now()
            row.deleted_at = now
            row.deleted_by = current_user.user_id
            row.updated_at = now
            row.updated_by = current_user.user_id
            session.add(row)
            await session.commit()
        return {"id": record_id}


service = LeadershipMealService()


async def _can_read_meal_files(session, user: AuthenticatedUser, record_id: UUID) -> bool:
    """陪餐照片：能看到该陪餐记录的人（本人，或有查看全部权限）。"""
    return await repository.record(session, record_id, user) is not None


register_file_access(BUSINESS_TYPE, _can_read_meal_files)
