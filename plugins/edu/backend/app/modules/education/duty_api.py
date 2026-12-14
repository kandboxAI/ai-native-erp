"""教师坐班（需求 10 / 批次 P1-3）接口：打卡录入与导入、日汇总、离岗预警、坐班看板。

权限分工：
- `education:duty:list` / `:detail`：查询打卡、日汇总、预警与看板；
- `education:duty:create` / `:update` / `:delete`：维护坐班规则与门禁点位（走通用 `/api/education/save` 与 `/delete`）；
- `education:duty:import`：录入与批量导入打卡数据、撤销打卡；
- `education:duty:recompute`：重算日汇总与预警；
- `education:duty:handle`：登记有效例外与处置预警。

**硬件边界**：不做门禁厂商协议对接，导入只认 `/access-import` 的固定模板（xlsx / csv）。
"""

from __future__ import annotations

from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, UploadFile
from fastapi.responses import Response

from app.auth.dependencies import get_current_user
from app.auth.schemas import AuthenticatedUser
from app.core.exceptions import AppException
from app.core.response import success_response
from app.framework.export.xlsx_builder import XLSX_MEDIA_TYPE

from .duty_service import service
from .schemas import (
    AccessEventBatch,
    AccessEventEntry,
    AccessEventQuery,
    DutyDailyQuery,
    DutyDashboardQuery,
    DutyExceptionPayload,
    DutyRecomputePayload,
    DutyTeacherQuery,
    DutyWarningHandle,
    DutyWarningQuery,
)

router = APIRouter(prefix="/duty", tags=["education"])


@router.get("/options")
async def options(user: AuthenticatedUser = Depends(get_current_user)) -> dict:
    return success_response(await service.options(user))


@router.get("/teachers")
async def teachers(params: DutyTeacherQuery = Depends(), user: AuthenticatedUser = Depends(get_current_user)) -> dict:
    """坐班教师分页清单（含部门选项）；教师人数远超单页上限，禁止一次拉全。"""
    return success_response(await service.teachers(user, params))


@router.get("/access-events")
async def access_events(params: AccessEventQuery = Depends(), user: AuthenticatedUser = Depends(get_current_user)) -> dict:
    return success_response(await service.list_events(user, params))


@router.post("/access-events")
async def create_access_event(payload: AccessEventEntry, user: AuthenticatedUser = Depends(get_current_user)) -> dict:
    return success_response(await service.add_events(user, payload))


@router.get("/access-export")
async def export_access_events(params: AccessEventQuery = Depends(), user: AuthenticatedUser = Depends(get_current_user)) -> Response:
    filename, content = await service.export_events(user, params)
    return Response(content=content, media_type=XLSX_MEDIA_TYPE,
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename)}"})


@router.post("/access-events/batch")
async def create_access_events(payload: AccessEventBatch, user: AuthenticatedUser = Depends(get_current_user)) -> dict:
    return success_response(await service.add_events(user, payload))


@router.delete("/access-events/{event_id}")
async def delete_access_event(event_id: UUID, user: AuthenticatedUser = Depends(get_current_user)) -> dict:
    return success_response(await service.remove_event(user, event_id))


@router.get("/access-import/template")
async def download_import_template(_: AuthenticatedUser = Depends(get_current_user)) -> Response:
    filename, content = service.build_template()
    return Response(
        content=content,
        media_type=XLSX_MEDIA_TYPE,
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename)}"},
    )


@router.post("/access-import")
async def import_access_events(
    file: UploadFile = File(...),
    allow_update_existing: bool = Form(False),
    user: AuthenticatedUser = Depends(get_current_user),
) -> dict:
    if not file.filename:
        raise AppException("请选择导入文件")
    content = await file.read()
    return success_response(await service.import_events(user, file.filename, content, allow_update_existing=allow_update_existing))


@router.get("/daily")
async def daily(params: DutyDailyQuery = Depends(), user: AuthenticatedUser = Depends(get_current_user)) -> dict:
    return success_response(await service.list_daily(user, params))


@router.get("/warnings")
async def warnings(params: DutyWarningQuery = Depends(), user: AuthenticatedUser = Depends(get_current_user)) -> dict:
    return success_response(await service.list_warnings(user, params))


@router.post("/warnings/{warning_id}/handle")
async def handle_warning(
    warning_id: UUID, payload: DutyWarningHandle, user: AuthenticatedUser = Depends(get_current_user)
) -> dict:
    return success_response(await service.handle_warning(user, warning_id, payload))


@router.post("/recompute")
async def recompute(payload: DutyRecomputePayload, user: AuthenticatedUser = Depends(get_current_user)) -> dict:
    return success_response(await service.recompute(user, payload))


@router.post("/daily/exception")
async def set_exception(payload: DutyExceptionPayload, user: AuthenticatedUser = Depends(get_current_user)) -> dict:
    return success_response(await service.set_exception(user, payload))


@router.get("/dashboard")
async def dashboard(params: DutyDashboardQuery = Depends(), user: AuthenticatedUser = Depends(get_current_user)) -> dict:
    return success_response(await service.dashboard(user, params))


__all__ = ["router"]
