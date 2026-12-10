from app.framework.crud.router import build_crud_router
from uuid import UUID

from fastapi import Depends, Query
from app.auth.dependencies import require_permissions
from app.auth.schemas import AuthenticatedUser
from app.core.response import success_response

from .catalog import MANAGE_TEACHERS
from .schemas import TeacherAccountLink, TeacherCreate, TeacherListQuery, TeacherUpdate
from .service import service

router = build_crud_router(
    module_name="admission_teacher", service=service,
    create_model=TeacherCreate, update_model=TeacherUpdate,
    tags=["招生老师"], list_model=TeacherListQuery,
)


@router.get("/options")
async def options(current_user: AuthenticatedUser = Depends(require_permissions(["admission_teacher:list"]))):
    return success_response(await service.options(current_user))


@router.get("/account-options")
async def account_options(org_id: UUID, keyword: str = Query("", max_length=100),
                          current_user: AuthenticatedUser = Depends(require_permissions([MANAGE_TEACHERS]))):
    return success_response(await service.account_options(current_user, org_id, keyword))


@router.post("/{item_id}/account")
async def bind_account(item_id: UUID, body: TeacherAccountLink,
                       current_user: AuthenticatedUser = Depends(require_permissions(["admission_teacher:update", MANAGE_TEACHERS]))):
    item = await service.bind_account(item_id, body, current_user)
    return success_response(item.model_dump(mode="json"))
