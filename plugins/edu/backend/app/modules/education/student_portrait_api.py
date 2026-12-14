from uuid import UUID

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field

from app.auth.dependencies import require_permissions
from app.auth.schemas import AuthenticatedUser
from app.core.exceptions import AppException
from app.core.response import success_response
from app.framework.harness_context import is_model_request

from .student_portrait_service import student_portrait_service
from . import student_portrait_mobile as mobile
from .student_portrait_repository import MOBILE_PORTRAIT_PERMISSION

router = APIRouter(tags=["学生画像"])


def require_mobile_reader(user: AuthenticatedUser = Depends(require_permissions([MOBILE_PORTRAIT_PERMISSION]))):
    if is_model_request():
        raise AppException("学生画像仅供授权用户查看", 403)
    return user


mobile_reader = Depends(require_mobile_reader)


class StudentPortraitGenerate(BaseModel):
    student_id: UUID


class StudentPortraitEdit(StudentPortraitGenerate):
    base_portrait_id: UUID
    text: str = Field(min_length=1, max_length=20000)


@router.get('/student-portraits/profile')
async def portrait_profile(student_id: UUID, user: AuthenticatedUser = Depends(require_permissions(['student:list']))):
    from .student_portrait_scope_service import portrait_profile as read
    return success_response(await read(user, student_id))


@router.get("/student-portraits/mobile/students")
async def mobile_portrait_students(keyword: str = Query("", max_length=100), page: int = Query(1, ge=1),
                                   page_size: int = Query(20, ge=1, le=100), user: AuthenticatedUser = mobile_reader):
    return success_response(await mobile.students(user, keyword, page, page_size))


@router.get("/student-portraits/mobile/students/{student_id}")
async def mobile_portrait_detail(student_id: UUID, user: AuthenticatedUser = mobile_reader):
    return success_response(await mobile.detail(user, student_id))


@router.get("/student-portraits/mobile/students/{student_id}/history")
async def mobile_portrait_history(student_id: UUID, page: int = Query(1, ge=1),
                                  page_size: int = Query(20, ge=1, le=100), user: AuthenticatedUser = mobile_reader):
    return success_response(await mobile.history(user, student_id, page, page_size))


@router.get("/student-portraits/mobile/students/{student_id}/revisions/{portrait_id}")
async def mobile_portrait_revision(student_id: UUID, portrait_id: UUID, user: AuthenticatedUser = mobile_reader):
    return success_response(await mobile.revision(user, student_id, portrait_id))


@router.get("/student-portraits/history")
async def portrait_history(student_id: UUID, page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100),
                           user: AuthenticatedUser = Depends(require_permissions(["student:list"]))):
    return success_response(await student_portrait_service.history(user, str(student_id), page, page_size))


@router.get("/student-portraits/revisions/{portrait_id}")
async def portrait_revision(portrait_id: UUID, student_id: UUID,
                            user: AuthenticatedUser = Depends(require_permissions(["student:list"]))):
    return success_response(await student_portrait_service.revision(user, str(student_id), portrait_id))


@router.get("/student-portraits/latest")
async def latest_student_portrait(
    student_id: UUID = Query(...),
    user: AuthenticatedUser = Depends(require_permissions(["student:list"])),
):
    return success_response(await student_portrait_service.latest(user, str(student_id)))


@router.post("/student-portraits/generate")
async def generate_student_portrait(
    payload: StudentPortraitGenerate,
    user: AuthenticatedUser = Depends(require_permissions(["student:list", "student:update"])),
):
    return success_response(await student_portrait_service.generate(user, str(payload.student_id)))


@router.post("/student-portraits/edit")
async def edit_student_portrait(
    payload: StudentPortraitEdit,
    user: AuthenticatedUser = Depends(require_permissions(["student:list", "student:update"])),
):
    return success_response(await student_portrait_service.edit(
        user, payload.student_id, payload.base_portrait_id, payload.text,
    ))


@router.post("/student-portraits/revisions/{portrait_id}/send-to-guardians")
async def send_student_portrait(
    portrait_id: UUID,
    payload: StudentPortraitGenerate,
    user: AuthenticatedUser = Depends(require_permissions(["student:list", "student:update", "notification_center:publish"])),
):
    return success_response(await student_portrait_service.send_to_guardians(user, payload.student_id, portrait_id))
