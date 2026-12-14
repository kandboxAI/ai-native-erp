from __future__ import annotations

from typing import Any
from datetime import date

from fastapi import APIRouter, Depends

from app.auth.dependencies import require_permissions
from app.auth.schemas import AuthenticatedUser
from app.core.response import success_response

from .lesson_evaluation_schemas import (
    LessonEvaluationReview,
    LessonEvaluationScoreWrite,
    LessonEvaluationTaskCreate,
    LessonEvaluationTaskListQuery,
    LessonEvaluationTemplateListQuery,
    LessonEvaluationTemplateWrite,
    LessonEvaluationVoid,
)
from .lesson_evaluation_service import lesson_evaluation_service


router = APIRouter(prefix="/lesson-evaluations")


@router.get("/options")
async def lesson_evaluation_options(
    on_date: date | None = None,
    current_user: AuthenticatedUser = Depends(
        require_permissions(["education:lesson-evaluation:view"])
    ),
) -> dict[str, Any]:
    return success_response(await lesson_evaluation_service.options(current_user,on_date))


@router.get("/templates")
async def list_lesson_evaluation_templates(
    params: LessonEvaluationTemplateListQuery = Depends(),
    current_user: AuthenticatedUser = Depends(
        require_permissions(["education:lesson-evaluation:template"])
    ),
) -> dict[str, Any]:
    return success_response(
        await lesson_evaluation_service.list_templates(params, current_user)
    )


@router.post("/templates")
async def create_lesson_evaluation_template(
    payload: LessonEvaluationTemplateWrite,
    current_user: AuthenticatedUser = Depends(
        require_permissions(["education:lesson-evaluation:template"])
    ),
) -> dict[str, Any]:
    return success_response(
        await lesson_evaluation_service.create_template(payload, current_user)
    )


@router.put("/templates/{template_id}")
async def update_lesson_evaluation_template(
    template_id: str,
    payload: LessonEvaluationTemplateWrite,
    current_user: AuthenticatedUser = Depends(
        require_permissions(["education:lesson-evaluation:template"])
    ),
) -> dict[str, Any]:
    return success_response(
        await lesson_evaluation_service.update_template(
            template_id, payload, current_user
        )
    )


@router.post("/templates/{template_id}/copy")
async def copy_lesson_evaluation_template(
    template_id: str,
    current_user: AuthenticatedUser = Depends(
        require_permissions(["education:lesson-evaluation:template"])
    ),
) -> dict[str, Any]:
    return success_response(
        await lesson_evaluation_service.copy_template(template_id, current_user)
    )


@router.delete("/templates/{template_id}")
async def delete_lesson_evaluation_template(
    template_id: str,
    current_user: AuthenticatedUser = Depends(
        require_permissions(["education:lesson-evaluation:template"])
    ),
) -> dict[str, Any]:
    return success_response(
        await lesson_evaluation_service.delete_template(template_id, current_user)
    )


@router.post("/tasks/list")
async def list_lesson_evaluation_tasks(
    payload: LessonEvaluationTaskListQuery,
    current_user: AuthenticatedUser = Depends(
        require_permissions(["education:lesson-evaluation:view"])
    ),
) -> dict[str, Any]:
    return success_response(
        await lesson_evaluation_service.list_tasks(payload, current_user)
    )


@router.post("/tasks")
async def create_lesson_evaluation_task(
    payload: LessonEvaluationTaskCreate,
    current_user: AuthenticatedUser = Depends(
        require_permissions(["education:lesson-evaluation:manage"])
    ),
) -> dict[str, Any]:
    return success_response(
        await lesson_evaluation_service.create_task(payload, current_user)
    )


@router.put("/tasks/{task_id}")
async def update_lesson_evaluation_task(
    task_id: str,
    payload: LessonEvaluationTaskCreate,
    current_user: AuthenticatedUser = Depends(
        require_permissions(["education:lesson-evaluation:manage"])
    ),
) -> dict[str, Any]:
    return success_response(
        await lesson_evaluation_service.update_task(task_id, payload, current_user)
    )


@router.post("/tasks/{task_id}/publish")
async def publish_lesson_evaluation_task(
    task_id: str,
    current_user: AuthenticatedUser = Depends(
        require_permissions(["education:lesson-evaluation:manage"])
    ),
) -> dict[str, Any]:
    return success_response(
        await lesson_evaluation_service.publish_task(task_id, current_user)
    )


@router.post("/tasks/{task_id}/void")
async def void_lesson_evaluation_task(
    task_id: str,
    payload: LessonEvaluationVoid,
    current_user: AuthenticatedUser = Depends(
        require_permissions(["education:lesson-evaluation:manage"])
    ),
) -> dict[str, Any]:
    return success_response(
        await lesson_evaluation_service.void_task(task_id, payload, current_user)
    )


@router.delete("/tasks/{task_id}")
async def delete_lesson_evaluation_task(
    task_id: str,
    current_user: AuthenticatedUser = Depends(
        require_permissions(["education:lesson-evaluation:manage"])
    ),
) -> dict[str, Any]:
    return success_response(
        await lesson_evaluation_service.delete_task(task_id, current_user)
    )


@router.get("/tasks/{task_id}")
async def lesson_evaluation_task_detail(
    task_id: str,
    current_user: AuthenticatedUser = Depends(
        require_permissions(["education:lesson-evaluation:view"])
    ),
) -> dict[str, Any]:
    return success_response(
        await lesson_evaluation_service.detail(task_id, current_user)
    )


@router.post("/assignments/{assignment_id}/save")
async def save_lesson_evaluation_score(
    assignment_id: str,
    payload: LessonEvaluationScoreWrite,
    current_user: AuthenticatedUser = Depends(
        require_permissions(["education:lesson-evaluation:score"])
    ),
) -> dict[str, Any]:
    return success_response(
        await lesson_evaluation_service.save_score(
            assignment_id, payload, current_user
        )
    )


@router.post("/assignments/{assignment_id}/submit")
async def submit_lesson_evaluation_score(
    assignment_id: str,
    payload: LessonEvaluationScoreWrite,
    current_user: AuthenticatedUser = Depends(
        require_permissions(["education:lesson-evaluation:score"])
    ),
) -> dict[str, Any]:
    return success_response(
        await lesson_evaluation_service.submit_score(
            assignment_id, payload, current_user
        )
    )


@router.post("/assignments/{assignment_id}/review")
async def review_lesson_evaluation_score(
    assignment_id: str,
    payload: LessonEvaluationReview,
    current_user: AuthenticatedUser = Depends(
        require_permissions(["education:lesson-evaluation:approve"])
    ),
) -> dict[str, Any]:
    return success_response(
        await lesson_evaluation_service.review(assignment_id, payload, current_user)
    )


__all__ = ["router"]
