from urllib.parse import quote
from datetime import date

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from pydantic import ValidationError

from app.auth.dependencies import require_permissions
from app.auth.schemas import AuthenticatedUser
from app.core.exceptions import AppException
from app.core.response import success_response

from .catalog import PERM_CREATE, PERM_DELETE, PERM_EXPORT, PERM_LIST
from .schemas import LeadershipMealCreate, LeadershipMealQuery, MealType
from .service import service

router = APIRouter(prefix="/api/leadership-meals", tags=["leadership-meals"])


@router.get("/leaders")
async def leader_options(
    keyword: str = Query(default="", max_length=100),
    current_user: AuthenticatedUser = Depends(require_permissions([PERM_CREATE])),
):
    return success_response(await service.leader_options(current_user, keyword))


@router.get("/foods")
async def food_options(
    service_date: date,
    meal_type_code: MealType,
    current_user: AuthenticatedUser = Depends(require_permissions([PERM_CREATE])),
):
    return success_response(await service.food_options(service_date, meal_type_code, current_user))


def record_query(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    service_date: str | None = Query(default=None),
    meal_type_code: MealType | None = Query(default=None),
    date_from: str | None = Query(default=None),
    date_to: str | None = Query(default=None),
    keyword: str | None = Query(default=None, max_length=200),
) -> LeadershipMealQuery:
    try:
        return LeadershipMealQuery(
            page=page,
            page_size=page_size,
            service_date=service_date,
            meal_type_code=meal_type_code,
            date_from=date_from,
            date_to=date_to,
            keyword=keyword,
        )
    except ValidationError as exc:
        message = "查询日期格式不正确"
        if any(error["loc"] == () for error in exc.errors()):
            message = "开始日期不能晚于结束日期"
        raise AppException(message, status_code=422) from exc


@router.get("/records")
async def list_records(
    query: LeadershipMealQuery = Depends(record_query),
    current_user: AuthenticatedUser = Depends(require_permissions([PERM_LIST])),
):
    return success_response(await service.list(query, current_user))


@router.get("/records/export")
async def export_records(
    query: LeadershipMealQuery = Depends(record_query),
    current_user: AuthenticatedUser = Depends(require_permissions([PERM_LIST, PERM_EXPORT])),
):
    content = await service.export(query, current_user)
    return Response(
        content=content,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{quote('领导陪餐记录.xlsx')}",
            "Cache-Control": "no-store",
        },
    )


@router.get("/records/today-status")
async def today_status(
    current_user: AuthenticatedUser = Depends(require_permissions([PERM_LIST])),
):
    return success_response(await service.today_status(current_user))


@router.post("/records")
async def create_record(
    payload: LeadershipMealCreate,
    current_user: AuthenticatedUser = Depends(require_permissions([PERM_CREATE])),
):
    return success_response(await service.create(payload, current_user), message="提交成功")


@router.get("/records/{record_id}")
async def record_detail(
    record_id: str,
    current_user: AuthenticatedUser = Depends(require_permissions([PERM_LIST])),
):
    return success_response(await service.detail(record_id, current_user))


@router.delete("/records/{record_id}")
async def delete_record(
    record_id: str,
    current_user: AuthenticatedUser = Depends(require_permissions([PERM_DELETE])),
):
    return success_response(
        await service.delete(record_id, current_user), message="删除成功"
    )


__all__ = ["router"]

