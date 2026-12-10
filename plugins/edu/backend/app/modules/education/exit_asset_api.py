"""学生离校资产核查接口。"""

from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends

from app.auth.dependencies import require_permissions
from app.auth.schemas import AuthenticatedUser
from app.core.response import paginated_response, success_response

from .exit_asset_schemas import (
    ExitAssetCheckInspection,
    ExitAssetCheckLineInput,
    ExitAssetCheckQuery,
)
from .exit_asset_service import exit_asset_check_service

router = APIRouter(prefix="/student-exit-asset-checks", tags=["student-exit-asset-check"])


@router.get("")
async def list_checks(
    query: ExitAssetCheckQuery = Depends(),
    user: AuthenticatedUser = Depends(
        require_permissions(["student:exit:asset_check:view"])
    ),
) -> dict[str, Any]:
    return paginated_response(**await exit_asset_check_service.list(query, user))


@router.get("/{check_id}")
async def check_detail(
    check_id: UUID,
    user: AuthenticatedUser = Depends(
        require_permissions(["student:exit:asset_check:view"])
    ),
) -> dict[str, Any]:
    return success_response(await exit_asset_check_service.detail(check_id, user))


@router.post("/{check_id}/manual-lines")
async def add_manual_line(
    check_id: UUID,
    body: ExitAssetCheckLineInput,
    user: AuthenticatedUser = Depends(
        require_permissions(["student:exit:asset_check:inspect"])
    ),
) -> dict[str, Any]:
    return success_response(await exit_asset_check_service.add_manual_line(check_id, body, user))


@router.post("/{check_id}/inspect")
async def inspect(
    check_id: UUID,
    body: ExitAssetCheckInspection,
    user: AuthenticatedUser = Depends(
        require_permissions(["student:exit:asset_check:inspect"])
    ),
) -> dict[str, Any]:
    return success_response(await exit_asset_check_service.inspect(check_id, body, user))
