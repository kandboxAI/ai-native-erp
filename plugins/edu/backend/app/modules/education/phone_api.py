from uuid import UUID
from fastapi import APIRouter, Depends, Query
from app.auth.dependencies import require_permissions
from app.auth.schemas import AuthenticatedUser
from app.core.response import success_response
from .phone_schemas import PhoneQuery, PhoneScan, PhoneMineQuery, PhoneWindows, PhoneMissingReason
from .phone_service import phone_service

router = APIRouter(prefix="/phone", tags=["手机收发"])


@router.get("/options")
async def options(keyword: str = Query("", max_length=128), user: AuthenticatedUser = Depends(require_permissions(["phone:list"]))):
    return success_response(await phone_service.options(user, keyword))


@router.get("/batches")
async def batches(params: PhoneQuery = Depends(), user: AuthenticatedUser = Depends(require_permissions(["phone:list"]))):
    return success_response(await phone_service.list(params, user))


@router.get("/batches/{batch_id}")
async def detail(batch_id: UUID, user: AuthenticatedUser = Depends(require_permissions(["phone:detail"]))):
    return success_response(await phone_service.detail(batch_id, user))


@router.put("/batches/{batch_id}/records/{student_id}/reason")
async def update_missing_reason(
    batch_id: UUID,
    student_id: UUID,
    body: PhoneMissingReason,
    user: AuthenticatedUser = Depends(require_permissions(["phone:detail"])),
):
    return success_response(await phone_service.update_missing_reason(batch_id, student_id, body.reason, user))


@router.get("/classes/{class_id}/code")
async def class_code(class_id: UUID, user: AuthenticatedUser = Depends(require_permissions(["phone:list"]))):
    return success_response(await phone_service.class_code(class_id, user))


@router.put("/classes/{class_id}/windows")
async def update_windows(class_id: UUID, body: PhoneWindows, user: AuthenticatedUser = Depends(require_permissions(["phone:list", "system_setting:update"]))):
    return success_response(await phone_service.update_windows(class_id, body, user))


@router.post("/scan")
async def scan(body: PhoneScan, user: AuthenticatedUser = Depends(require_permissions(["phone:submit"]))):
    return success_response(await phone_service.scan(body, user))


@router.get("/mine")
async def mine(params: PhoneMineQuery = Depends(), user: AuthenticatedUser = Depends(require_permissions(["phone:submit"]))):
    """登录账号绑定学生本人的收发记录，无学生ID查询参数。"""
    return success_response(await phone_service.mine(params, user))
