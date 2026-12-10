from uuid import UUID
from fastapi import APIRouter, Depends, Query
from app.auth.dependencies import require_permissions
from app.auth.schemas import AuthenticatedUser
from app.core.response import success_response
from .status_schemas import StatusApplicationCreate
from .status_service import service

router = APIRouter(prefix="/status-applications", tags=["学籍变更"])


@router.get("")
async def list_applications(page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100), keyword: str = "", status_code: str = "", change_type_code: str = "", user: AuthenticatedUser = Depends(require_permissions(["registration_change:list"]))):
    return success_response(await service.list(user, page=page, page_size=page_size, keyword=keyword, status_code=status_code, change_type_code=change_type_code))


@router.get("/students")
async def students(keyword: str = Query("", max_length=128), user: AuthenticatedUser = Depends(require_permissions(["registration_change:list"]))):
    return success_response(await service.students(user, keyword))


@router.get("/{application_id}")
async def detail(application_id: UUID, user: AuthenticatedUser = Depends(require_permissions(["registration_change:detail"]))):
    return success_response(await service.detail(application_id, user))


@router.get("/students/{student_id}/guardians")
async def guardians(student_id: UUID, user: AuthenticatedUser = Depends(require_permissions(["registration_change:list"]))):
    return success_response(await service.guardians(user, student_id))


@router.post("")
async def create(body: StatusApplicationCreate, user: AuthenticatedUser = Depends(require_permissions(["registration_change:create"]))):
    return success_response(await service.create(body, user))


@router.post("/{application_id}/cancel")
async def cancel(application_id: UUID, user: AuthenticatedUser = Depends(require_permissions(["registration_change:cancel"]))):
    return success_response(await service.cancel(application_id, user))


@router.put("/{application_id}")
async def update(application_id: UUID, body: StatusApplicationCreate, user: AuthenticatedUser = Depends(require_permissions(["registration_change:update"]))):
    return success_response(await service.update(application_id, body, user))


@router.post("/{application_id}/execute")
async def execute(application_id: UUID, user: AuthenticatedUser = Depends(require_permissions(["registration_change:execute"]))):
    return success_response(await service.execute(application_id, user))
