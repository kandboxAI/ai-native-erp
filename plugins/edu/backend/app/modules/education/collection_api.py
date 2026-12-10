from uuid import UUID
from fastapi import APIRouter, Depends, Query
from app.auth.dependencies import require_permissions
from app.auth.schemas import AuthenticatedUser
from app.core.response import success_response
from .collection_repository import VIEW, MANAGE, REVIEW
from .collection_schemas import CollectionSubmit, CollectionAction, CollectionPost, CollectionReminder
from .collection_service import service

router = APIRouter(prefix="/fee/collections", tags=["班主任收款预录"])


@router.get("/options")
async def options(class_id: UUID | None = None, write: bool = False, fee_item_id: UUID | None = None,
    period_key: str | None = Query(default=None, min_length=64, max_length=64, pattern="^[0-9a-f]{64}$"),
    issue_key: UUID | None = None,
    user: AuthenticatedUser = Depends(require_permissions([VIEW]))):
    if (write or issue_key) and MANAGE not in user.permissions:
        from app.core.exceptions import AppException
        raise AppException("没有登记名单权限", 403)
    return success_response(await service.options(user, class_id, write=write or bool(issue_key),
        fee_item_id=fee_item_id, period_key=period_key, issue_key=issue_key))


@router.get("")
async def list_batches(status_code: str | None = None, page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100),
    user: AuthenticatedUser = Depends(require_permissions([VIEW]))):
    return success_response(await service.list(user, status_code, page, page_size))


@router.get("/{batch_id}")
async def detail(batch_id: UUID, user: AuthenticatedUser = Depends(require_permissions([VIEW]))):
    return success_response(await service.detail(batch_id, user))


@router.post("/submit")
async def create_and_submit(body: CollectionSubmit, user: AuthenticatedUser = Depends(require_permissions([VIEW, MANAGE]))):
    return success_response(await service.submit(body, user))


@router.post("/remind")
async def remind(body: CollectionReminder, user: AuthenticatedUser = Depends(require_permissions([VIEW, MANAGE]))):
    return success_response(await service.remind(body, user))


@router.put("/{batch_id}/submit")
async def update_and_submit(batch_id: UUID, body: CollectionSubmit, user: AuthenticatedUser = Depends(require_permissions([VIEW, MANAGE]))):
    return success_response(await service.submit(body, user, batch_id))


@router.post("/{batch_id}/return")
async def return_batch(batch_id: UUID, body: CollectionAction, user: AuthenticatedUser = Depends(require_permissions([REVIEW]))):
    return success_response(await service.return_batch(batch_id, body, user))


@router.post("/{batch_id}/post")
async def post(batch_id: UUID, body: CollectionPost, user: AuthenticatedUser = Depends(require_permissions([REVIEW, "ar_payment:manage"]))):
    return success_response(await service.post(batch_id, body, user))
