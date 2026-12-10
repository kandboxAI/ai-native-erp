from fastapi import APIRouter, Depends
from app.auth.dependencies import get_current_user
from app.auth.schemas import AuthenticatedUser
from app.core.response import success_response
from .mobile_context_service import current_context

router = APIRouter(prefix="/mobile")


@router.get("/context")
async def context(user: AuthenticatedUser = Depends(get_current_user)):
    """仅本人和有效监护关联的教育身份；外层路由校验 edu 租户启用状态。"""
    return success_response(await current_context(user))
