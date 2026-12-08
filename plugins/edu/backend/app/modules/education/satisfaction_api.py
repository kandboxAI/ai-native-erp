from __future__ import annotations

from typing import Any
from urllib.parse import quote

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response

from app.auth.dependencies import get_current_user, require_permissions
from app.auth.schemas import AuthenticatedUser
from app.core.response import success_response

from .satisfaction_excel import XLSX_MEDIA_TYPE, build_satisfaction_export
from .satisfaction_schemas import SubmissionCreate, SurveyCreate, SurveyListQuery
from .satisfaction_service import PERM_EXPORT, PERM_MANAGE, PERM_RESPOND, PERM_VIEW, satisfaction_service


router = APIRouter(prefix="/satisfaction")


@router.get("/options")
async def options(
    current_user: AuthenticatedUser = Depends(
        require_permissions([PERM_MANAGE])
    ),
) -> dict[str, Any]:
    return success_response(await satisfaction_service.options(current_user))


@router.get("/offering-items")
async def offering_items(
    class_id: str,
    current_user: AuthenticatedUser = Depends(
        require_permissions([PERM_MANAGE])
    ),
) -> dict[str, Any]:
    return success_response(await satisfaction_service.offering_items(class_id, current_user))


@router.post("/list")
async def list_surveys(
    payload: SurveyListQuery,
    current_user: AuthenticatedUser = Depends(
        require_permissions([PERM_MANAGE])
    ),
) -> dict[str, Any]:
    return success_response(await satisfaction_service.list(payload, current_user))


@router.post("")
async def create_survey(
    payload: SurveyCreate,
    current_user: AuthenticatedUser = Depends(
        require_permissions([PERM_MANAGE])
    ),
) -> dict[str, Any]:
    return success_response(await satisfaction_service.create(payload, current_user))


@router.put("/{survey_id}")
async def update_survey(
    survey_id: str,
    payload: SurveyCreate,
    current_user: AuthenticatedUser = Depends(
        require_permissions([PERM_MANAGE])
    ),
) -> dict[str, Any]:
    return success_response(
        await satisfaction_service.update(survey_id, payload, current_user)
    )


@router.delete("/{survey_id}")
async def delete_survey(
    survey_id: str,
    force: bool = Query(default=False),
    current_user: AuthenticatedUser = Depends(
        require_permissions([PERM_MANAGE])
    ),
) -> dict[str, Any]:
    return success_response(
        await satisfaction_service.delete(survey_id, current_user, force=force),
        message="删除成功",
    )


@router.get("/teacher/mine")
async def teacher_summary(
    current_user: AuthenticatedUser = Depends(
        require_permissions([PERM_VIEW])
    ),
) -> dict[str, Any]:
    return success_response(await satisfaction_service.teacher_summary(current_user))


@router.get("/mobile/list")
async def mobile_list(
    class_no: str | None = Query(default=None, max_length=64),
    current_user: AuthenticatedUser = Depends(require_permissions([PERM_RESPOND])),
) -> dict[str, Any]:
    return success_response(
        await satisfaction_service.mobile_list(class_no, current_user)
    )


@router.get("/mobile/{survey_id}")
async def mobile_detail(
    survey_id: str,
    class_no: str | None = Query(default=None, max_length=64),
    current_user: AuthenticatedUser = Depends(require_permissions([PERM_RESPOND])),
) -> dict[str, Any]:
    return success_response(
        await satisfaction_service.mobile_detail(survey_id, class_no, current_user)
    )


@router.post("/mobile/{survey_id}/submit")
async def mobile_submit(
    survey_id: str,
    payload: SubmissionCreate,
    class_no: str | None = Query(default=None, max_length=64),
    current_user: AuthenticatedUser = Depends(require_permissions([PERM_RESPOND])),
) -> dict[str, Any]:
    return success_response(
        await satisfaction_service.submit(survey_id, class_no, payload, current_user)
    )


@router.get("/{survey_id}/export")
async def export_survey(
    survey_id: str,
    current_user: AuthenticatedUser = Depends(
        require_permissions([PERM_EXPORT])
    ),
) -> Response:
    data = await satisfaction_service.export_bundle(survey_id, current_user)
    filename = quote(f"{data['month']}-{data['class_name']}-教师满意度调查.xlsx")
    return Response(
        content=build_satisfaction_export(data),
        media_type=XLSX_MEDIA_TYPE,
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{filename}"},
    )


@router.get("/{survey_id}")
async def detail(
    survey_id: str,
    current_user: AuthenticatedUser = Depends(
        require_permissions([PERM_MANAGE])
    ),
) -> dict[str, Any]:
    return success_response(await satisfaction_service.detail(survey_id, current_user))


@router.post("/{survey_id}/publish")
async def publish(
    survey_id: str,
    current_user: AuthenticatedUser = Depends(
        require_permissions([PERM_MANAGE])
    ),
) -> dict[str, Any]:
    return success_response(await satisfaction_service.publish(survey_id, current_user))


@router.post("/{survey_id}/close")
async def close(
    survey_id: str,
    current_user: AuthenticatedUser = Depends(
        require_permissions([PERM_MANAGE])
    ),
) -> dict[str, Any]:
    return success_response(await satisfaction_service.close(survey_id, current_user))


@router.post("/{survey_id}/remind")
async def remind(
    survey_id: str,
    current_user: AuthenticatedUser = Depends(
        require_permissions([PERM_MANAGE])
    ),
) -> dict[str, Any]:
    return success_response(await satisfaction_service.remind(survey_id, current_user))


__all__ = ["router"]
