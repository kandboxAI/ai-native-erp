from uuid import UUID

from fastapi import APIRouter, Depends, Query

from app.auth.dependencies import require_permissions, require_any_permissions
from app.auth.schemas import AuthenticatedUser
from app.core.response import success_response
from app.core.exceptions import AppException
from app.framework.db.session import get_session_context

from .family_notice import close_contact, list_receipts, resend_notice
from .family_notice_schemas import ContactResult

router = APIRouter(prefix="/family-notices", tags=["家校通知"])
read_authorized = require_any_permissions(["notification_center:list", "education:safety-notice:view", "education:safety-notice:publish", "education:safety-notice:manage"])


@router.get("/{notification_id}/reading-details")
async def safety_receipts(notification_id: UUID, user=Depends(read_authorized)):
    from .family_notice_repository import receipt
    from .notification_family_scenes import SAFETY_NOTICE_SCENE
    from .safety_notice_service import receipt_detail
    async with get_session_context() as session:
        row = await receipt(session, user, notification_id)
        if row is None or row[1] != SAFETY_NOTICE_SCENE:
            raise AppException("放假通知不存在或不在授权范围内", 404)
        return success_response({**await receipt_detail(session, notification_id), "title": row[0].title, "content": row[0].content})


@router.get("")
async def receipts(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    scene_key: str | None = Query(None, max_length=128),
    user: AuthenticatedUser = Depends(read_authorized),
):
    async with get_session_context() as session:
        data = await list_receipts(session, user, page, page_size, scene_key)
    return success_response(data)


@router.post("/{notification_id}/resend")
async def resend(notification_id: UUID, user: AuthenticatedUser = Depends(require_permissions(["notification_center:list", "notification_center:publish"]))):
    async with get_session_context() as session:
        data = await resend_notice(session, user, notification_id)
        await session.commit()
    return success_response(data)


@router.post("/tasks/{task_id}/close")
async def close_task(task_id: UUID, payload: ContactResult, user: AuthenticatedUser = Depends(require_permissions(["notification_center:list"]))):
    async with get_session_context() as session:
        data = await close_contact(session, user, task_id, payload.note)
        await session.commit()
    return success_response(data)
