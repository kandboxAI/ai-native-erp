from datetime import date as Date
from uuid import UUID
from fastapi import APIRouter, Depends, Query
from app.auth.dependencies import get_current_user, require_permissions
from app.auth.schemas import AuthenticatedUser
from app.core.response import success_response
from .schemas import BoardQuery, PunchSave, ReviewTaskQuery, ReviewTaskHandle
from .service import service
from . import review_service

router = APIRouter(prefix="/api/duty_eight", tags=["duty_eight"])


@router.get("/teacher/review-tasks")
async def review_tasks(params: ReviewTaskQuery = Query(), user: AuthenticatedUser = Depends(get_current_user)):
    return success_response(await review_service.list_tasks(user, params))


@router.post("/teacher/review-tasks/{task_id}/handle")
async def handle_review_task(task_id: UUID, body: ReviewTaskHandle,
                             user: AuthenticatedUser = Depends(get_current_user)):
    return success_response(await review_service.handle_task(user, task_id, body))


@router.get("/teacher/options")
async def options(user: AuthenticatedUser = Depends(get_current_user)):
    return success_response(await service.options(user))


@router.get("/teacher/board")
async def teacher_board(class_id: UUID, user: AuthenticatedUser = Depends(get_current_user)):
    return success_response(await service.detail(user, class_id, teacher=True))


@router.post("/teacher/punches")
async def punch(body: PunchSave, user: AuthenticatedUser = Depends(get_current_user)):
    return success_response(await service.save(user, body))


@router.get("")
async def list_boards(params: BoardQuery = Query(), user: AuthenticatedUser = Depends(require_permissions(["duty_eight:list"]))):
    return success_response(await service.list(user, params))


@router.get("/board")
async def board(class_id: UUID, teacher_id: UUID, date: Date | None = None,
                user: AuthenticatedUser = Depends(require_permissions(["duty_eight:detail"]))):
    return success_response(await service.detail(user, class_id, teacher_id, date))
