from typing import Any
from fastapi import APIRouter, Depends
from app.auth.dependencies import require_permissions
from app.auth.schemas import AuthenticatedUser
from app.core.response import success_response
from .fee_notification_schemas import FeeReminderPayload
from .fee_notification_service import remind_fees as remind_fees_service
router = APIRouter(prefix="/api/notification_center", tags=["education"])

@router.post("/fee-reminders")
async def remind_fees(
    payload: FeeReminderPayload,
    current_user: AuthenticatedUser = Depends(require_permissions(["notification_center:fee_remind"])),
) -> dict[str, Any]:
    result = await remind_fees_service(payload, current_user)
    return success_response(result.model_dump(mode="json"))
