from fastapi import APIRouter, Depends, File, Form, UploadFile

from app.auth.dependencies import require_any_permissions, require_permissions
from app.auth.schemas import AuthenticatedUser
from app.core.response import success_response

from .attachment_bridge import download_response
from .student_work_schemas import StudentWorkMobileQuery, StudentWorkQuery, StudentWorkScore, StudentWorkMobileCreate
from .student_work_service import (
    PERM_MANAGE,
    PERM_PUBLISH,
    PERM_VIEW,
    student_work_service as service,
)

router = APIRouter(prefix="/student-works")

VIEW = require_permissions([PERM_VIEW])
MANAGE = require_permissions([PERM_MANAGE])
PUBLISH = require_permissions([PERM_PUBLISH])


@router.get("/options")
async def options(user: AuthenticatedUser = Depends(require_any_permissions([PERM_VIEW, PERM_MANAGE, PERM_PUBLISH]))):
    return success_response(await service.options(user))


@router.get("")
async def list_works(query: StudentWorkQuery = Depends(), user: AuthenticatedUser = Depends(VIEW)):
    return success_response(await service.list_works(query, user))


@router.post("")
async def create_work(
    title: str = Form(...),
    student_id: str = Form(...),
    instructor_id: str = Form(...),
    description: str = Form(...),
    course_id: str | None = Form(None),
    offering_id: str | None = Form(None),
    cover: UploadFile = File(...),
    materials: list[UploadFile] = File(default=[]),
    user: AuthenticatedUser = Depends(MANAGE),
):
    payload = {
        "title": title,
        "student_id": student_id,
        "instructor_id": instructor_id,
        "description": description,
        "course_id": course_id,
        "offering_id": offering_id,
    }
    return success_response(await service.create(payload, cover, materials, user))


@router.get("/mobile/mine")
async def mobile_mine(query: StudentWorkMobileQuery = Depends(), user: AuthenticatedUser = Depends(VIEW)):
    return success_response(await service.mobile_mine(query, user))


@router.post("/mobile")
async def mobile_create(payload: StudentWorkMobileCreate, user: AuthenticatedUser = Depends(MANAGE)):
    return success_response(await service.create(payload.model_dump(), None, [], user,
        cover_file_id=payload.cover_file_id, material_file_ids=payload.material_file_ids))


@router.get("/mobile/{work_id}/media")
async def mobile_media(work_id: str, user: AuthenticatedUser = Depends(VIEW)):
    return success_response(await service.mobile_media(work_id, user))


@router.get("/{work_id}")
async def detail(work_id: str, user: AuthenticatedUser = Depends(VIEW)):
    return success_response(await service.detail(work_id, user))


@router.put("/{work_id}")
async def update_work(
    work_id: str,
    title: str | None = Form(None),
    student_id: str | None = Form(None),
    instructor_id: str | None = Form(None),
    description: str | None = Form(None),
    course_id: str | None = Form(None),
    offering_id: str | None = Form(None),
    cover: UploadFile | None = File(None),
    materials: list[UploadFile] | None = File(None),
    user: AuthenticatedUser = Depends(MANAGE),
):
    payload = {
        "title": title,
        "student_id": student_id,
        "instructor_id": instructor_id,
        "description": description,
        "course_id": course_id,
        "offering_id": offering_id,
    }
    payload = {key: value for key, value in payload.items() if value}
    return success_response(await service.update(work_id, payload, cover, materials, user))


@router.delete("/{work_id}")
async def delete_work(work_id: str, user: AuthenticatedUser = Depends(MANAGE)):
    return success_response(await service.delete(work_id, user))


@router.post("/{work_id}/score")
async def score_work(work_id: str, payload: StudentWorkScore, user: AuthenticatedUser = Depends(MANAGE)):
    return success_response(await service.score(work_id, payload, user))


@router.post("/{work_id}/publish")
async def publish_work(work_id: str, user: AuthenticatedUser = Depends(PUBLISH)):
    return success_response(await service.publish(work_id, user))


@router.post("/{work_id}/attachments")
async def add_attachments(
    work_id: str,
    files: list[UploadFile] = File(...),
    user: AuthenticatedUser = Depends(MANAGE),
):
    return success_response(await service.add_attachments(work_id, files, user))


@router.delete("/{work_id}/attachments/{attachment_id}")
async def remove_attachment(work_id: str, attachment_id: str, user: AuthenticatedUser = Depends(MANAGE)):
    return success_response(await service.remove_attachment(work_id, attachment_id, user))


@router.get("/{work_id}/attachments/{attachment_id}/download")
async def download_attachment(work_id: str, attachment_id: str, user: AuthenticatedUser = Depends(VIEW)):
    url, path, filename, content_type = await service.download(work_id, attachment_id, user)
    return download_response(url=url, path=path, filename=filename, content_type=content_type)


@router.get("/{work_id}/cover")
async def cover(work_id: str, user: AuthenticatedUser = Depends(VIEW)):
    url, path, filename, content_type = await service.cover(work_id, user)
    return download_response(url=url, path=path, filename=filename, content_type=content_type)


__all__ = ["router"]
