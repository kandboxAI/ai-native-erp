from urllib.parse import quote

from fastapi import APIRouter, Depends, File, UploadFile
from fastapi.responses import Response

from app.auth.dependencies import require_permissions, require_any_permissions
from app.auth.schemas import AuthenticatedUser
from app.core.response import success_response

from .attachment_bridge import download_response
from .employment_schemas import (
    EmploymentQuery,
    EmploymentReview,
    EmploymentUpsert,
    ExportCreate,
    FollowupCreate,
    FollowupPatch,
)
from .employment_service import (
    PERM_EXPORT,
    PERM_MANAGE,
    PERM_REGISTER,
    PERM_REVIEW,
    PERM_RECTIFY,
    PERM_VIEW,
    employment_service as service,
)

router = APIRouter(prefix="/employment-statistics")

VIEW = require_permissions([PERM_VIEW])
MANAGE = require_permissions([PERM_MANAGE])
REGISTER = require_any_permissions([PERM_MANAGE, PERM_REGISTER])
REVIEW = require_permissions([PERM_REVIEW])
EXPORT = require_permissions([PERM_EXPORT])


@router.get("/options")
async def options(cohort: int | None = None, user: AuthenticatedUser = Depends(VIEW)):
    return success_response(await service.options(user, cohort))


@router.get("/stats")
async def stats(cohort: int | None = None, user: AuthenticatedUser = Depends(MANAGE)):
    return success_response(await service.stats(user, cohort))


@router.get("/students")
async def list_students(query: EmploymentQuery = Depends(), user: AuthenticatedUser = Depends(VIEW)):
    return success_response(await service.list_students(query, user))


@router.post("/students")
async def upsert_student(payload: EmploymentUpsert, user: AuthenticatedUser = Depends(REGISTER)):
    return success_response(await service.upsert_student(payload, user))


@router.post("/students/{employment_id}/review")
async def review_material(employment_id: str, payload: EmploymentReview, user: AuthenticatedUser = Depends(REVIEW)):
    return success_response(await service.review_material(employment_id, payload, user))


@router.post("/students/{employment_id}/evidence")
async def add_evidence(
    employment_id: str,
    files: list[UploadFile] = File(...),
    user: AuthenticatedUser = Depends(REGISTER),
):
    return success_response(await service.add_evidence(employment_id, files, user))


@router.delete("/students/{employment_id}/evidence/{evidence_id}")
async def delete_evidence(employment_id: str, evidence_id: str, user: AuthenticatedUser = Depends(REGISTER)):
    return success_response(await service.delete_evidence(employment_id, evidence_id, user))


@router.get("/students/{employment_id}/evidence/{evidence_id}/download")
async def download_evidence(employment_id: str, evidence_id: str, user: AuthenticatedUser = Depends(VIEW)):
    url, path, filename, content_type = await service.download_evidence(employment_id, evidence_id, user)
    return download_response(url=url, path=path, filename=filename, content_type=content_type)


@router.get("/followups")
async def list_followups(user: AuthenticatedUser = Depends(VIEW)):
    return success_response(await service.list_followups(user))


@router.get("/followups/{followup_id}/destination")
async def followup_destination(followup_id: str, user: AuthenticatedUser = Depends(VIEW)):
    return success_response(await service.followup_destination(followup_id, user))


@router.post("/followups")
async def create_followup(payload: FollowupCreate, user: AuthenticatedUser = Depends(MANAGE)):
    return success_response(await service.create_followup(payload, user))


@router.patch("/followups/{followup_id}")
async def patch_followup(followup_id: str, payload: FollowupPatch, user: AuthenticatedUser = Depends(require_any_permissions([PERM_MANAGE,PERM_REVIEW,PERM_RECTIFY]))):
    return success_response(await service.patch_followup(followup_id, payload, user))


@router.get("/exports")
async def list_exports(user: AuthenticatedUser = Depends(VIEW)):
    return success_response(await service.list_exports(user))


@router.post("/exports")
async def create_export(payload: ExportCreate, user: AuthenticatedUser = Depends(EXPORT)):
    content, filename, _record = await service.create_export(payload, user)
    return Response(
        content=content,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename)}"},
    )


__all__ = ["router"]
