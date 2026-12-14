from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response

from app.auth.dependencies import require_any_permissions, require_permissions
from app.auth.schemas import AuthenticatedUser
from app.core.exceptions import AppException
from app.core.response import success_response
from app.framework.export.attachment_headers import binary_attachment_disposition
from app.modules.patrol import elevator_service
from app.modules.patrol.elevator_spec import PERM_EXPORT
from app.modules.patrol.inspection_schemas import InspectionQuery
from app.modules.patrol.schemas import (
    PatrolCheckinWrite, PatrolElevatorExport, PatrolElevatorVoid, PatrolElevatorWrite,
    PatrolPointListQuery, PatrolPointWrite, PatrolRecordListQuery,
)
from app.modules.patrol.service import (
    PERM_POINT_CREATE,
    PERM_POINT_DELETE,
    PERM_POINT_LIST,
    PERM_POINT_UPDATE,
    PERM_RECORD_CREATE,
    PERM_RECORD_DELETE,
    PERM_RECORD_DETAIL,
    PERM_RECORD_LIST,
    PERM_RECORD_MINE,
    service, student_service,
)

def build_router(prefix, handler):
    router = APIRouter(prefix=prefix, tags=[prefix.rsplit("/", 1)[-1]])

    @router.post("/points/list")
    async def list_points(payload: PatrolPointListQuery, user: AuthenticatedUser = Depends(require_permissions([handler.permission(PERM_POINT_LIST)]))):
        return success_response(await handler.list_points(payload, user))


    @router.get("/points/options")
    async def point_options(user: AuthenticatedUser = Depends(require_permissions([handler.permission(PERM_RECORD_CREATE)]))):
        return success_response(await handler.active_points(user))


    @router.post("/points")
    async def create_point(payload: PatrolPointWrite, user: AuthenticatedUser = Depends(require_permissions([handler.permission(PERM_POINT_CREATE)]))):
        return success_response(await handler.create_point(payload, user))


    @router.put("/points/{point_id}")
    async def update_point(point_id: str, payload: PatrolPointWrite, user: AuthenticatedUser = Depends(require_permissions([handler.permission(PERM_POINT_UPDATE)]))):
        return success_response(await handler.update_point(point_id, payload, user))


    @router.delete("/points/{point_id}")
    async def delete_point(point_id: str, user: AuthenticatedUser = Depends(require_permissions([handler.permission(PERM_POINT_DELETE)]))):
        return success_response(await handler.delete_point(point_id, user))


    @router.post("/records/check-in")
    async def check_in(
        request: Request,
        payload: PatrolCheckinWrite,
        user: AuthenticatedUser = Depends(require_permissions([handler.permission(PERM_RECORD_CREATE)])),
    ):
        if payload.elevator is not None:
            raise AppException("请使用电梯日管控打卡入口")
        if not payload.device_info:
            payload.device_info = (request.headers.get("user-agent") or "")[:500] or None
        return success_response(await handler.check_in(payload, user))


    @router.post("/records/list")
    async def list_records(payload: PatrolRecordListQuery, user: AuthenticatedUser = Depends(require_permissions([handler.permission(PERM_RECORD_LIST)]))):
        return success_response(await handler.list_records(payload, user))


    @router.post("/records/mine")
    async def my_records(payload: PatrolRecordListQuery, user: AuthenticatedUser = Depends(require_permissions([handler.permission(PERM_RECORD_MINE)]))):
        return success_response(await handler.list_records(payload, user, mine=True))


    @router.get("/records/mine/{record_id}")
    async def my_record_detail(record_id: str, user: AuthenticatedUser = Depends(require_permissions([handler.permission(PERM_RECORD_MINE)]))):
        return success_response(await handler.record_detail(record_id, user, mine=True))


    @router.get("/records/{record_id}")
    async def record_detail(record_id: str, user: AuthenticatedUser = Depends(require_permissions([handler.permission(PERM_RECORD_DETAIL)]))):
        return success_response(await handler.record_detail(record_id, user))


    @router.delete("/records/{record_id}")
    async def delete_record(record_id: str, user: AuthenticatedUser = Depends(require_permissions([handler.permission(PERM_RECORD_DELETE)]))):
        return success_response(await handler.delete_record(record_id, user))

    return router


router = APIRouter()
router.include_router(build_router("/api/patrol", service))
router.include_router(build_router("/api/student_patrol", student_service))

elevator_router = APIRouter(prefix="/api/patrol", tags=["patrol"])


@elevator_router.post("/inspection-records/list")
async def list_inspections(
    payload: InspectionQuery,
    user: AuthenticatedUser = Depends(require_permissions([PERM_RECORD_LIST])),
):
    from .inspection_service import list_records
    return success_response(await list_records(user, payload))


@elevator_router.get("/inspection-records/filter-options")
async def inspection_filters(user: AuthenticatedUser = Depends(require_permissions([PERM_RECORD_LIST]))):
    from .inspection_service import filter_options
    return success_response(await filter_options(user))


@elevator_router.get("/elevators")
async def list_elevators(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=200),
    user: AuthenticatedUser = Depends(require_permissions([PERM_POINT_LIST])),
):
    return success_response(await elevator_service.list_devices(user, page, page_size))


@elevator_router.post("/elevators")
async def create_elevator(
    payload: PatrolElevatorWrite,
    user: AuthenticatedUser = Depends(require_permissions([PERM_POINT_CREATE])),
):
    return success_response(await elevator_service.save_device(user, payload))


@elevator_router.get("/elevators/manager-options")
async def elevator_manager_options(
    location_id: UUID,
    elevator_id: UUID | None = None,
    keyword: str = Query(default="", max_length=128),
    user: AuthenticatedUser = Depends(require_any_permissions([PERM_POINT_CREATE, PERM_POINT_UPDATE])),
):
    return success_response(await elevator_service.manager_options(user, location_id, elevator_id, keyword))


@elevator_router.get("/elevators/location-options")
async def elevator_location_options(
    elevator_id: UUID | None = None,
    user: AuthenticatedUser = Depends(require_any_permissions([PERM_POINT_CREATE, PERM_POINT_UPDATE])),
):
    return success_response(await elevator_service.location_options(user, elevator_id))


@elevator_router.put("/elevators/{elevator_id}")
async def update_elevator(
    elevator_id: UUID, payload: PatrolElevatorWrite,
    user: AuthenticatedUser = Depends(require_permissions([PERM_POINT_UPDATE])),
):
    return success_response(await elevator_service.save_device(user, payload, elevator_id))


@elevator_router.delete("/elevators/{elevator_id}")
async def delete_elevator(
    elevator_id: UUID,
    user: AuthenticatedUser = Depends(require_permissions([PERM_POINT_DELETE])),
):
    return success_response(await elevator_service.delete_device(user, elevator_id))


@elevator_router.post("/elevator-records/{record_id}/void")
async def void_elevator_record(
    record_id: UUID, payload: PatrolElevatorVoid,
    user: AuthenticatedUser = Depends(require_permissions([PERM_RECORD_DELETE])),
):
    return success_response(await elevator_service.void_record(user, record_id, payload.reason))


@elevator_router.post("/elevator-records/check-in")
async def check_in_elevator(
    request: Request, payload: PatrolCheckinWrite,
    user: AuthenticatedUser = Depends(require_permissions([PERM_RECORD_CREATE])),
):
    if payload.elevator is None:
        raise AppException("请填写电梯日管控检查项")
    if not payload.device_info:
        payload.device_info = (request.headers.get("user-agent") or "")[:500] or None
    return success_response(await service.check_in(payload, user))


@elevator_router.get("/elevator-records/point-options")
async def elevator_point_options(user: AuthenticatedUser = Depends(require_permissions([PERM_RECORD_CREATE]))):
    return success_response(await service.active_points(user, include_elevators=True))


@elevator_router.get("/elevator-records/mine/{record_id}")
async def my_elevator_detail(
    record_id: UUID, user: AuthenticatedUser = Depends(require_permissions([PERM_RECORD_MINE])),
):
    return success_response(await service.record_detail(str(record_id), user, mine=True, elevator_detail=True))


@elevator_router.post("/elevator-records/list")
async def list_elevator_and_patrol_records(
    payload: PatrolRecordListQuery,
    user: AuthenticatedUser = Depends(require_permissions([PERM_RECORD_LIST])),
):
    return success_response(await service.list_records(payload, user, include_elevators=True))


@elevator_router.post("/elevator-records/mine")
async def my_elevator_and_patrol_records(
    payload: PatrolRecordListQuery,
    user: AuthenticatedUser = Depends(require_permissions([PERM_RECORD_MINE])),
):
    return success_response(await service.list_records(payload, user, mine=True, include_elevators=True))


@elevator_router.get("/elevator-records/{record_id}")
async def elevator_detail(
    record_id: UUID, user: AuthenticatedUser = Depends(require_permissions([PERM_RECORD_DETAIL])),
):
    return success_response(await service.record_detail(str(record_id), user, elevator_detail=True))


@elevator_router.get("/elevator-reports/options")
async def elevator_export_options(
    user: AuthenticatedUser = Depends(require_permissions([PERM_RECORD_LIST, PERM_EXPORT])),
):
    return success_response(await elevator_service.export_options(user))


@elevator_router.post("/elevator-reports/monthly")
async def export_elevator_month(
    payload: PatrolElevatorExport,
    user: AuthenticatedUser = Depends(require_permissions([PERM_RECORD_LIST, PERM_EXPORT])),
):
    content = await elevator_service.export_month(user, payload)
    return Response(
        content,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": binary_attachment_disposition(f"电梯日管控记录本_{payload.month}", ".xlsx")},
    )


@elevator_router.post("/elevator-reports/safety-monthly")
async def export_elevator_safety_month(
    payload: PatrolElevatorExport,
    user: AuthenticatedUser = Depends(require_permissions([PERM_RECORD_LIST, PERM_EXPORT, "patrol_hazard:list"])),
):
    from .elevator_safety_report import export_safety_month
    content = await export_safety_month(user, payload)
    return Response(content, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": binary_attachment_disposition(f"电梯安全检查记录本_{payload.month}", ".xlsx")})


router.include_router(elevator_router)

from .elevator_cycle_api import router as cycle_router
router.include_router(cycle_router)
