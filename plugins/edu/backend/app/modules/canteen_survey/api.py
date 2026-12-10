from __future__ import annotations

from typing import Any
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Query, UploadFile
from fastapi.responses import Response

from app.auth.dependencies import get_current_user, require_any_permissions, require_permissions
from app.auth.schemas import AuthenticatedUser
from app.core.exceptions import AppException
from app.core.response import success_response

from .excel import XLSX_MEDIA_TYPE, build_analytics_export, build_sales_template
from .schemas import AnalyticsQuery, DishListQuery, DishSyncRequest, DishWrite, MealMenuQuery, SubmissionWrite, SurveyListQuery, SurveyWrite
from .service import (
    PERM_ANALYTICS_EXPORT,
    PERM_ANALYTICS_VIEW,
    PERM_DISH_LIST,
    PERM_DISH_MANAGE,
    PERM_SALES_IMPORT,
    PERM_SALES_LIST,
    PERM_SURVEY_LIST,
    PERM_SURVEY_MANAGE,
    service,
)

router = APIRouter(prefix="/api/canteen", tags=["canteen"])


@router.get("/options")
async def options(current_user: AuthenticatedUser = Depends(require_any_permissions([PERM_DISH_LIST, PERM_SURVEY_LIST, PERM_SURVEY_MANAGE, PERM_ANALYTICS_VIEW]))):
    return success_response(await service.options(current_user))


@router.post("/dishes/list")
async def list_dishes(payload: DishListQuery, current_user: AuthenticatedUser = Depends(require_permissions([PERM_DISH_LIST]))):
    return success_response(await service.list_dishes(payload, current_user))


@router.post("/dishes/sync")
async def sync_dishes(payload: DishSyncRequest, current_user: AuthenticatedUser = Depends(require_permissions([PERM_DISH_MANAGE]))):
    return success_response(await service.sync_recipe_dishes(current_user, payload.org_id), message="菜谱菜品同步完成")


@router.post("/dishes")
async def create_dish(payload: DishWrite, current_user: AuthenticatedUser = Depends(require_permissions([PERM_DISH_MANAGE]))):
    return success_response(await service.create_dish(payload, current_user))


@router.put("/dishes/{dish_id}")
async def update_dish(dish_id: str, payload: DishWrite, current_user: AuthenticatedUser = Depends(require_permissions([PERM_DISH_MANAGE]))):
    return success_response(await service.update_dish(dish_id, payload, current_user))


@router.delete("/dishes/{dish_id}")
async def delete_dish(dish_id: str, current_user: AuthenticatedUser = Depends(require_permissions([PERM_DISH_MANAGE]))):
    return success_response(await service.delete_dish(dish_id, current_user), message="删除成功")


@router.post("/surveys/list")
async def list_surveys(payload: SurveyListQuery, current_user: AuthenticatedUser = Depends(require_permissions([PERM_SURVEY_LIST]))):
    return success_response(await service.list_surveys(payload, current_user))


@router.post("/surveys/menu-options")
async def survey_menu_options(
    payload: MealMenuQuery,
    current_user: AuthenticatedUser = Depends(require_permissions([PERM_SURVEY_MANAGE])),
):
    return success_response(
        await service.meal_menu_options(
            payload.service_date,
            payload.meal_type_code,
            current_user,
            payload.org_id,
        )
    )


@router.post("/surveys")
async def create_survey(payload: SurveyWrite, current_user: AuthenticatedUser = Depends(require_permissions([PERM_SURVEY_MANAGE]))):
    return success_response(await service.create_survey(payload, current_user))


@router.put("/surveys/{survey_id}")
async def update_survey(survey_id: str, payload: SurveyWrite, current_user: AuthenticatedUser = Depends(require_permissions([PERM_SURVEY_MANAGE]))):
    return success_response(await service.update_survey(survey_id, payload, current_user))


@router.delete("/surveys/{survey_id}")
async def delete_survey(survey_id: str, current_user: AuthenticatedUser = Depends(require_permissions([PERM_SURVEY_MANAGE]))):
    return success_response(await service.delete_survey(survey_id, current_user), message="删除成功")


@router.post("/surveys/{survey_id}/publish")
async def publish_survey(survey_id: str, current_user: AuthenticatedUser = Depends(require_permissions([PERM_SURVEY_MANAGE]))):
    return success_response(await service.transition(survey_id, "publish", current_user))


@router.post("/surveys/{survey_id}/close")
async def close_survey(survey_id: str, current_user: AuthenticatedUser = Depends(require_permissions([PERM_SURVEY_MANAGE]))):
    return success_response(await service.transition(survey_id, "close", current_user))


@router.get("/mobile/list")
async def mobile_list(current_user: AuthenticatedUser = Depends(require_permissions(['canteen:survey:respond']))):
    return success_response(await service.mobile_list(current_user))


@router.get("/mobile/{survey_ref}")
async def mobile_detail(survey_ref: str, current_user: AuthenticatedUser = Depends(require_permissions(['canteen:survey:respond']))):
    return success_response(await service.mobile_detail(survey_ref, current_user))


@router.post("/mobile/{survey_ref}/submit")
async def mobile_submit(survey_ref: str, payload: SubmissionWrite, current_user: AuthenticatedUser = Depends(require_permissions(['canteen:survey:respond']))):
    return success_response(await service.submit(survey_ref, payload, current_user))


@router.get("/sales/template")
async def sales_template(_: AuthenticatedUser = Depends(require_permissions([PERM_SALES_IMPORT]))) -> Response:
    return Response(content=build_sales_template(), media_type=XLSX_MEDIA_TYPE, headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote('菜品销量导入模板.xlsx')}"})


@router.post("/sales/import")
async def import_sales(file: UploadFile = File(...), current_user: AuthenticatedUser = Depends(require_permissions([PERM_SALES_IMPORT]))):
    if not file.filename: raise AppException("请选择导入文件")
    return success_response(await service.import_sales(await file.read(), file.filename, current_user))


@router.get("/sales")
async def list_sales(query: AnalyticsQuery = Query(), current_user: AuthenticatedUser = Depends(require_permissions([PERM_SALES_LIST]))):
    return success_response(await service.sales(query, current_user))


@router.get("/analytics")
async def analytics(query: AnalyticsQuery = Query(), current_user: AuthenticatedUser = Depends(require_permissions([PERM_ANALYTICS_VIEW]))):
    return success_response(await service.analytics(query, current_user))


@router.get("/analytics/export")
async def export_analytics(query: AnalyticsQuery = Query(), current_user: AuthenticatedUser = Depends(require_permissions([PERM_ANALYTICS_EXPORT]))) -> Response:
    content = build_analytics_export(await service.analytics(query, current_user))
    return Response(content=content, media_type=XLSX_MEDIA_TYPE, headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote('口味调研月度汇总.xlsx')}"})


@router.get("/surveys/{survey_id}/respondents")
async def survey_respondents(
    survey_id: str,
    current_user: AuthenticatedUser = Depends(require_permissions([PERM_SURVEY_MANAGE])),
):
    return success_response(await service.respondents(survey_id, current_user))


@router.get("/surveys/{survey_id}")
async def survey_detail(survey_id: str, current_user: AuthenticatedUser = Depends(require_permissions([PERM_SURVEY_LIST]))):
    return success_response(await service.detail(survey_id, current_user))


__all__ = ["router"]
