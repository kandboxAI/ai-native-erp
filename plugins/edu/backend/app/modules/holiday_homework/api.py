from datetime import date
from typing import Literal
from uuid import UUID
from fastapi import APIRouter, Depends
from app.auth.dependencies import get_current_user, require_permissions
from app.auth.schemas import AuthenticatedUser
from app.core.response import success_response
from app.core.exceptions import AppException
from .schemas import BatchSave, SubmissionSave
from .service import service

router = APIRouter(prefix="/api/holiday_homework", tags=["holiday_homework"])


@router.get("/options")
async def options(action: Literal["list", "create", "update"] = "list", user: AuthenticatedUser = Depends(get_current_user)):
    if f"holiday_homework:{action}" not in user.permissions: raise AppException("无权访问假期作业选项", 403)
    return success_response(await service.options(user, action))


@router.get("/batches")
async def batches(user: AuthenticatedUser = Depends(require_permissions(["holiday_homework:list"]))):
    return success_response(await service.batches(user))


@router.post("/batches")
async def create(body: BatchSave, user: AuthenticatedUser = Depends(require_permissions(["holiday_homework:create"]))):
    return success_response(await service.save(user, body))


@router.put("/batches/{batch_id}")
async def update(batch_id: UUID, body: BatchSave, user: AuthenticatedUser = Depends(require_permissions(["holiday_homework:update"]))):
    return success_response(await service.save(user, body, batch_id))


@router.get("/batches/{batch_id}/tracking")
async def tracking(batch_id: UUID, class_id: UUID | None = None, user: AuthenticatedUser = Depends(require_permissions(["holiday_homework:list"]))):
    return success_response(await service.board(user, batch_id, class_id))


@router.get("/batches/{batch_id}/students/{student_id}/record")
async def record(batch_id: UUID, student_id: UUID, day: date, user: AuthenticatedUser = Depends(require_permissions(["holiday_homework:detail"]))):
    return success_response(await service.detail(user, batch_id, student_id, day))


@router.post("/batches/{batch_id}/submissions")
async def submit(batch_id: UUID, body: SubmissionSave, user: AuthenticatedUser = Depends(require_permissions(["holiday_homework:submit"]))):
    return success_response(await service.submit(user, batch_id, body))


@router.get("/family/batches")
async def family_batches(user: AuthenticatedUser = Depends(get_current_user)):
    return success_response(await service.family_batches(user))


@router.get("/family/batches/{batch_id}/tracking")
async def family_tracking(batch_id: UUID, user: AuthenticatedUser = Depends(get_current_user)):
    return success_response(await service.board(user, batch_id, mobile=True))


@router.get("/family/batches/{batch_id}/students/{student_id}/record")
async def family_record(batch_id: UUID, student_id: UUID, day: date, user: AuthenticatedUser = Depends(get_current_user)):
    return success_response(await service.detail(user, batch_id, student_id, day, mobile=True))


@router.post("/family/batches/{batch_id}/submissions")
async def family_submit(batch_id: UUID, body: SubmissionSave, user: AuthenticatedUser = Depends(get_current_user)):
    return success_response(await service.submit(user, batch_id, body, mobile=True))


@router.get("/teacher/batches")
async def teacher_batches(user: AuthenticatedUser = Depends(get_current_user)):
    return success_response(await service.batches(user, teacher=True))


@router.get("/teacher/batches/{batch_id}/tracking")
async def teacher_tracking(batch_id: UUID, class_id: UUID | None = None, user: AuthenticatedUser = Depends(get_current_user)):
    return success_response(await service.board(user, batch_id, class_id, teacher=True))


@router.get("/teacher/batches/{batch_id}/students/{student_id}/record")
async def teacher_record(batch_id: UUID, student_id: UUID, day: date, user: AuthenticatedUser = Depends(get_current_user)):
    return success_response(await service.detail(user, batch_id, student_id, day, teacher=True))
