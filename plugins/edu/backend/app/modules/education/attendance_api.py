from uuid import UUID
from fastapi import APIRouter, Depends, Query
from app.auth.dependencies import require_permissions
from app.auth.schemas import AuthenticatedUser
from app.core.response import success_response
from .attendance_schemas import AttendanceQuery, AttendanceCorrection
from .attendance_service import attendance_service

router = APIRouter(prefix="/attendance", tags=["学生考勤"])


@router.get("/options")
async def options(keyword: str = Query("", max_length=128), user: AuthenticatedUser = Depends(require_permissions(["attendance:list"]))):
    return success_response(await attendance_service.options(user, keyword))


@router.get("/sessions")
async def sessions(params: AttendanceQuery = Depends(), user: AuthenticatedUser = Depends(require_permissions(["attendance:list"]))):
    return success_response(await attendance_service.list(params, user))


@router.get("/sessions/{session_id}")
async def detail(session_id: UUID, user: AuthenticatedUser = Depends(require_permissions(["attendance:detail"]))):
    return success_response(await attendance_service.detail(session_id, user))


@router.get("/records")
async def records(params: AttendanceQuery = Depends(), abnormal: bool = True, user: AuthenticatedUser = Depends(require_permissions(["attendance:list"]))):
    return success_response(await attendance_service.list(params, user, records=True, abnormal=abnormal))


@router.get("/summary")
async def summary(params: AttendanceQuery = Depends(), user: AuthenticatedUser = Depends(require_permissions(["attendance:list"]))):
    return success_response(await attendance_service.summary(params, user))


@router.put("/records/{record_id}")
async def correct(record_id: UUID, body: AttendanceCorrection, user: AuthenticatedUser = Depends(require_permissions(["attendance:update"]))):
    return success_response(await attendance_service.correct(record_id, body.model_dump(exclude_unset=True), user))


@router.post("/records/{record_id}/notify-parent")
async def notify_parent(record_id: UUID, user: AuthenticatedUser = Depends(require_permissions(["attendance:update"]))):
    return success_response(await attendance_service.notify_parent(record_id, user))


@router.delete("/records/{record_id}")
async def clear(record_id: UUID, user: AuthenticatedUser = Depends(require_permissions(["attendance:delete"]))):
    # 保留点名结果，取消缺勤即改为出勤，保证统计分母不丢失。
    return success_response(await attendance_service.correct(record_id, {"attendance_status_code": "present"}, user, clear=True))
