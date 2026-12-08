"""复用学生考勤路由，PC 与手机端使用相同核验契约。"""

from uuid import UUID

from fastapi import APIRouter, Depends

from app.auth.dependencies import require_any_permissions, require_permissions
from app.auth.schemas import AuthenticatedUser
from app.core.response import success_response

from .attendance_review_schemas import ReviewAction, ReviewQuery
from .attendance_review_service import attendance_review_service

router = APIRouter(prefix="/attendance/reviews", tags=["缺勤核验"])


@router.get("/options")
async def review_options(user: AuthenticatedUser = Depends(require_permissions(["attendance:review:list"]))):
    return success_response(await attendance_review_service.options(user))


@router.get("")
async def list_reviews(params: ReviewQuery = Depends(), user: AuthenticatedUser = Depends(require_permissions(["attendance:review:list"]))):
    return success_response(await attendance_review_service.list(user, params))


@router.get("/{review_id}")
async def review_detail(review_id: UUID, user: AuthenticatedUser = Depends(require_permissions(["attendance:review:list"]))):
    return success_response(await attendance_review_service.detail(review_id, user))


@router.post("/{review_id}/actions")
async def review_action(review_id: UUID, body: ReviewAction, user: AuthenticatedUser = Depends(require_any_permissions([
    "attendance:review:handle", "attendance:review:assign", "attendance:review:reopen",
]))):
    return success_response(await attendance_review_service.act(review_id, user, body))


@router.post("/{review_id}/notify-parent")
async def notify_parent(review_id: UUID, user: AuthenticatedUser = Depends(require_permissions(["attendance:review:handle"]))):
    return success_response(await attendance_review_service.notify_parent(review_id, user))
