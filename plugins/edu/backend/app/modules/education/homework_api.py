from fastapi import APIRouter, Depends
from datetime import date
from uuid import UUID

from app.auth.dependencies import require_any_permissions, require_permissions
from app.auth.schemas import AuthenticatedUser
from app.db.pagination import PageParams
from app.core.response import success_response

from .homework_schemas import (
    HomeworkRecipientQuery,
    HomeworkReview,
    HomeworkSample,
    HomeworkSubmissionCreate,
    HomeworkTaskCreate,
    HomeworkTaskQuery,
    HomeworkPolicyCreate, HomeworkReturn, HomeworkStatisticsQuery,
)
from .homework_service import homework_service as service

router = APIRouter(prefix="/homework-collection")

@router.get('/lesson-options')
async def lesson_options(day:date|None=None,teacher_id:UUID|None=None,user:AuthenticatedUser=Depends(require_permissions(['homework_collection:manage']))):
    return success_response(await service.lesson_options(user,day,teacher_id))


@router.get("/options")
async def options(user: AuthenticatedUser = Depends(require_any_permissions(["homework_collection:list", "homework_collection:manage", "homework_collection:submit"]))):
    return success_response(await service.options(user))


@router.get("/tasks")
async def tasks(query: HomeworkTaskQuery = Depends(), user: AuthenticatedUser = Depends(require_permissions(["homework_collection:list"]))):
    return success_response(await service.list_tasks(query, user))


@router.post("/tasks")
async def create_task(payload: HomeworkTaskCreate, user: AuthenticatedUser = Depends(require_permissions(["homework_collection:manage"]))):
    return success_response(await service.create_task(payload, user))


@router.post("/tasks/{task_id}/close")
async def close_task(task_id: str, user: AuthenticatedUser = Depends(require_permissions(["homework_collection:manage"]))):
    return success_response(await service.close_task(task_id, user))


@router.get("/tasks/{task_id}")
async def detail(task_id: str, user: AuthenticatedUser = Depends(require_permissions(["homework_collection:list"]))):
    return success_response(await service.detail(task_id, user))


@router.get("/tasks/{task_id}/recipients")
async def recipients(task_id: str, query: HomeworkRecipientQuery = Depends(), user: AuthenticatedUser = Depends(require_permissions(["homework_collection:list"]))):
    return success_response(await service.recipients(task_id, query, user))


@router.post("/recipients/{recipient_id}/submissions")
async def submit(
    recipient_id: str,
    payload: HomeworkSubmissionCreate,
    user: AuthenticatedUser = Depends(require_permissions(["homework_collection:submit"])),
):
    return success_response(await service.submit(recipient_id, payload, user))


@router.post("/submissions/{submission_id}/review")
async def review(submission_id: str, payload: HomeworkReview, user: AuthenticatedUser = Depends(require_permissions(["homework_collection:review"]))):
    return success_response(await service.review(submission_id, payload, user))


@router.put("/recipients/{recipient_id}/sampled")
async def sampled(recipient_id: str, payload: HomeworkSample, user: AuthenticatedUser = Depends(require_permissions(["homework_collection:review"]))):
    return success_response(await service.set_sampled(recipient_id, payload.is_sampled, user))


@router.post("/tasks/{task_id}/correction-policy")
async def enable_corrections(task_id: str, payload: HomeworkPolicyCreate, user: AuthenticatedUser = Depends(require_permissions(["homework_collection:manage"]))):
    return success_response(await service.enable_corrections(task_id, payload, user))


@router.post("/submissions/{submission_id}/return")
async def return_for_correction(submission_id: str, payload: HomeworkReturn, user: AuthenticatedUser = Depends(require_permissions(["homework_collection:review"]))):
    return success_response(await service.return_for_correction(submission_id, payload, user))


@router.get("/recipients/{recipient_id}/history")
async def history(recipient_id: str, query: PageParams = Depends(), user: AuthenticatedUser = Depends(require_permissions(["homework_collection:list"]))):
    return success_response(await service.history(recipient_id, query, user))


@router.post("/corrections/{correction_id}/retry-notice")
async def retry_notice(correction_id: str, user: AuthenticatedUser = Depends(require_permissions(["homework_collection:review"]))):
    return success_response(await service.retry_correction_notice(correction_id, user))


@router.get("/statistics")
async def statistics(query: HomeworkStatisticsQuery = Depends(), user: AuthenticatedUser = Depends(require_any_permissions(["homework_collection:review", "homework_collection:manage"]))):
    return success_response(await service.statistics(query, user))


__all__ = ["router"]
