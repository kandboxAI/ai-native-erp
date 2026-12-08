"""学籍对比接口。"""

from json import JSONDecodeError
from uuid import UUID

from fastapi import APIRouter, Depends, Request

from app.auth.dependencies import require_permissions
from app.auth.schemas import AuthenticatedUser
from app.core.exceptions import AppException
from app.core.response import success_response

from . import registration_compare_service as service
from .registration_compare_repository import PERMISSION

router = APIRouter(prefix="/registration-comparison", tags=["registration-comparison"])
require_comparison = require_permissions([PERMISSION, "student:list"])


@router.get("/organizations")
async def organizations(user: AuthenticatedUser = Depends(require_comparison)):
    return success_response(await service.organizations(user))


@router.get("/{org_id}")
async def latest(org_id: UUID, user: AuthenticatedUser = Depends(require_comparison)):
    return success_response(await service.latest(user, org_id))


@router.post("")
async def compare(request: Request, user: AuthenticatedUser = Depends(require_comparison)):
    if len(await request.body()) > 5 * 1024 * 1024:
        raise AppException("名单数据超过 5 MB", 413)
    try:
        payload = await request.json()
    except (JSONDecodeError, UnicodeError):
        raise AppException("名单格式无效") from None
    return success_response(await service.run(user, payload))
