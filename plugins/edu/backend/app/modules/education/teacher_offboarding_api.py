from fastapi import APIRouter, Depends

from app.auth.dependencies import require_any_permissions, require_permissions
from app.auth.schemas import AuthenticatedUser
from app.core.response import success_response

from .teacher_offboarding_schemas import OffboardingApplication, OffboardingCreate, OffboardingQuery, OffboardingUpdate, OffboardingAssetReconcile, LegacyAssetExclusion
from .teacher_offboarding_service import (
    PERM_APPLY,
    PERM_MANAGE,
    PERM_VIEW,
    teacher_offboarding_service as service,
)

router = APIRouter(prefix="/teacher-offboardings")

VIEW = require_permissions([PERM_VIEW])
PAGE_READ = require_any_permissions([PERM_VIEW, PERM_APPLY])
MANAGE = require_permissions([PERM_MANAGE])
APPLY = require_permissions([PERM_APPLY])


@router.get("/options")
async def options(user: AuthenticatedUser = Depends(PAGE_READ)):
    return success_response(await service.options(user))


@router.get("")
async def list_offboardings(query: OffboardingQuery = Depends(), user: AuthenticatedUser = Depends(PAGE_READ)):
    return success_response(await service.list_offboardings(query, user))


@router.post("")
async def create_offboarding(payload: OffboardingCreate, user: AuthenticatedUser = Depends(MANAGE)):
    return success_response(await service.create(payload, user))


@router.get("/my-application")
async def my_application(user: AuthenticatedUser = Depends(APPLY)):
    return success_response(await service.application_options(user))


@router.post("/my-application")
async def apply_for_offboarding(payload: OffboardingApplication, user: AuthenticatedUser = Depends(APPLY)):
    return success_response(await service.apply(payload, user))


@router.get("/{offboarding_id}")
async def detail(offboarding_id: str, user: AuthenticatedUser = Depends(PAGE_READ)):
    return success_response(await service.detail(offboarding_id, user))


@router.put("/{offboarding_id}")
async def update_offboarding(
    offboarding_id: str, payload: OffboardingUpdate, user: AuthenticatedUser = Depends(MANAGE)
):
    return success_response(await service.update(offboarding_id, payload, user))


@router.post("/{offboarding_id}/submit")
async def submit_offboarding(offboarding_id: str, user: AuthenticatedUser = Depends(MANAGE)):
    """三类交接办理完毕后显式提交，进入"待接收"。"""
    return success_response(await service.submit(offboarding_id, user))


@router.get("/{offboarding_id}/assets/options")
async def asset_options(offboarding_id: str, user: AuthenticatedUser = Depends(MANAGE)):
    return success_response(await service.asset_options(offboarding_id, user))


@router.post("/{offboarding_id}/assets/reconcile")
async def reconcile_assets(offboarding_id: str, payload: OffboardingAssetReconcile, user: AuthenticatedUser = Depends(MANAGE)):
    return success_response(await service.reconcile_assets(offboarding_id, payload, user))


@router.post("/{offboarding_id}/assets/confirm-none")
async def confirm_no_assets(offboarding_id: str, user: AuthenticatedUser = Depends(MANAGE)):
    return success_response(await service.confirm_no_assets(offboarding_id, user))


@router.post("/{offboarding_id}/assets/legacy/{item_id}/exclude")
async def exclude_legacy_asset(offboarding_id: str, item_id: str, payload: LegacyAssetExclusion, user: AuthenticatedUser = Depends(MANAGE)):
    return success_response(await service.exclude_legacy_asset(offboarding_id, item_id, payload, user))


@router.post("/{offboarding_id}/withdraw")
async def withdraw_offboarding(offboarding_id: str, user: AuthenticatedUser = Depends(MANAGE)):
    """撤回提交，交接单恢复为"交接中"可继续编辑。"""
    return success_response(await service.withdraw(offboarding_id, user))


@router.post("/{offboarding_id}/receive")
async def receive_offboarding(offboarding_id: str, user: AuthenticatedUser = Depends(VIEW)):
    """指定接任教师确认业务数据接收；真实固定资产仍通过资产交接单逐项接收。"""
    return success_response(await service.receive(offboarding_id, user))


@router.delete("/{offboarding_id}")
async def delete_offboarding(offboarding_id: str, user: AuthenticatedUser = Depends(MANAGE)):
    return success_response(await service.delete(offboarding_id, user))


__all__ = ["router"]
