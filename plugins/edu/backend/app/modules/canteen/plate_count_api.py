from datetime import date

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response

from app.auth.dependencies import require_permissions
from app.auth.schemas import AuthenticatedUser
from app.core.response import success_response
from app.framework.export.attachment_headers import binary_attachment_disposition

from .plate_count_schemas import PlateCountReportQuery, PlateCountWrite
from .plate_count_excel import build_plate_count_workbook
from .plate_count_service import service

router = APIRouter(prefix="/plate-counts", tags=["食堂点盘"])


@router.get("/report")
async def daily_report(
    query: PlateCountReportQuery = Depends(),
    current_user: AuthenticatedUser = Depends(require_permissions(["canteen_plate_count:list"])),
):
    return success_response(await service.report(query, current_user))


@router.get("/export")
async def export_report(
    query: PlateCountReportQuery = Depends(),
    current_user: AuthenticatedUser = Depends(require_permissions([
        "canteen_plate_count:list", "canteen_plate_count:export",
    ])),
):
    result = await service.report(query, current_user, exporting=True)
    return Response(
        content=build_plate_count_workbook(result["items"]),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": binary_attachment_disposition("每日食堂点盘.xlsx", ".xlsx"),
            "Cache-Control": "no-store",
        },
    )


@router.get("/day")
async def day_counts(
    service_date: date,
    current_user: AuthenticatedUser = Depends(require_permissions(["canteen_plate_count:list"])),
):
    return success_response(await service.day(service_date, current_user))


@router.get("/month")
async def month_counts(
    month: str = Query(pattern=r"^\d{4}-\d{2}$"),
    current_user: AuthenticatedUser = Depends(require_permissions(["canteen_plate_count:list"])),
):
    return success_response(await service.month(month, current_user))


@router.put("")
async def save_counts(
    payload: PlateCountWrite,
    current_user: AuthenticatedUser = Depends(require_permissions([
        "canteen_plate_count:list", "canteen_plate_count:update",
    ])),
):
    return success_response(await service.save(payload, current_user), "盘子总数已保存")
