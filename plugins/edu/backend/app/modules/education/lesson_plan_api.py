from fastapi import APIRouter, Depends

from app.auth.dependencies import require_any_permissions, require_permissions
from app.auth.schemas import AuthenticatedUser
from app.core.response import success_response

from .lesson_plan_schemas import (
    LessonPlanReject,
    LessonPlanRequirementQuery,
    LessonPlanSubmissionCreate,
    LessonPlanTaskCreate,
    LessonPlanTaskQuery,
    LessonPlanTaskUpdate,
)
from .lesson_plan_service import lesson_plan_service as service

router = APIRouter(prefix="/lesson-plan-check")


@router.get("/options")
async def options(user: AuthenticatedUser = Depends(require_any_permissions(["lesson_plan:list", "lesson_plan:manage"]))):
    return success_response(await service.options(user))


@router.get("/tasks")
async def tasks(query: LessonPlanTaskQuery = Depends(), user: AuthenticatedUser = Depends(require_permissions(["lesson_plan:list"]))):
    return success_response(await service.list_tasks(query, user))


@router.post("/tasks")
async def create_task(payload: LessonPlanTaskCreate, user: AuthenticatedUser = Depends(require_permissions(["lesson_plan:manage"]))):
    return success_response(await service.create_task(payload, user))


@router.put("/tasks/{task_id}")
async def update_task(
    task_id: str,
    payload: LessonPlanTaskUpdate,
    user: AuthenticatedUser = Depends(require_permissions(["lesson_plan:manage"])),
):
    return success_response(await service.update_task(task_id, payload, user))


@router.delete("/tasks/{task_id}")
async def delete_task(
    task_id: str,
    user: AuthenticatedUser = Depends(require_permissions(["lesson_plan:manage"])),
):
    return success_response(await service.delete_task(task_id, user))


@router.post("/tasks/{task_id}/publish")
async def publish_task(task_id: str, user: AuthenticatedUser = Depends(require_permissions(["lesson_plan:manage"]))):
    return success_response(await service.publish(task_id, user))


@router.get("/tasks/{task_id}")
async def task_detail(task_id: str, user: AuthenticatedUser = Depends(require_permissions(["lesson_plan:list"]))):
    return success_response(await service.detail(task_id, user))


@router.get("/tasks/{task_id}/requirements")
async def requirements(task_id: str, query: LessonPlanRequirementQuery = Depends(), user: AuthenticatedUser = Depends(require_permissions(["lesson_plan:list"]))):
    return success_response(await service.requirements(task_id, query, user))


@router.post("/requirements/{requirement_id}/submissions")
async def submit(
    requirement_id: str,
    payload: LessonPlanSubmissionCreate,
    user: AuthenticatedUser = Depends(require_permissions(["lesson_plan:submit"])),
):
    return success_response(await service.submit(requirement_id, payload, user))


@router.post("/submissions/{submission_id}/reject")
async def reject(submission_id: str, payload: LessonPlanReject, user: AuthenticatedUser = Depends(require_permissions(["lesson_plan:review"]))):
    return success_response(await service.reject(submission_id, payload.reason, user))


__all__ = ["router"]
