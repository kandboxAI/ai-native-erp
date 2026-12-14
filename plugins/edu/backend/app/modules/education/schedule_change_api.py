from __future__ import annotations

from datetime import date
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from app.auth.dependencies import get_current_user, require_permissions, require_any_permissions
from app.auth.schemas import AuthenticatedUser
from app.core.response import success_response

from .schedule_change_service import schedule_change_service


router = APIRouter(prefix="/schedule-changes")


@router.get("/options")
async def schedule_change_options(
    on_date: date | None = None,
    current_user: AuthenticatedUser = Depends(
        require_permissions(["education:schedule-change:view"])
    ),
) -> dict[str, Any]:
    return success_response(await schedule_change_service.options(current_user,on_date))


@router.post("/list")
async def list_schedule_changes(
    payload: dict[str, Any],
    current_user: AuthenticatedUser = Depends(
        require_permissions(["education:schedule-change:view"])
    ),
) -> dict[str, Any]:
    return success_response(
        await schedule_change_service.list_admin(payload, current_user)
    )


@router.post("")
async def create_schedule_change(
    payload: dict[str, Any],
    current_user: AuthenticatedUser = Depends(
        require_permissions(["education:schedule-change:apply"])
    ),
) -> dict[str, Any]:
    return success_response(await schedule_change_service.create(payload, current_user))


@router.get("/{change_id}")
async def schedule_change_detail(
    change_id: str,
    org_id: UUID | None = None,
    current_user: AuthenticatedUser = Depends(
        require_permissions(["education:schedule-change:view"])
    ),
) -> dict[str, Any]:
    return success_response(
        await schedule_change_service.detail(change_id, current_user, org_id=org_id)
    )


@router.get("/substitutes/recommend")
async def recommend_substitutes(entry_id: UUID, on_date: date, org_id: UUID | None = None,
    change_id: UUID | None = None, current_user: AuthenticatedUser = Depends(require_any_permissions([
        "education:schedule-change:apply", "education:schedule-change:approve"]))):
    return success_response(await schedule_change_service.recommend_substitutes(entry_id, on_date,
        current_user, org_id=org_id, change_id=change_id))


@router.post("/{change_id}/review")
async def review_schedule_change(
    change_id: str,
    payload: dict[str, Any],
    org_id: UUID | None = None,
    current_user: AuthenticatedUser = Depends(
        require_permissions(["education:schedule-change:approve"])
    ),
) -> dict[str, Any]:
    return success_response(
        await schedule_change_service.review(change_id, payload, current_user, org_id=org_id)
    )


@router.get("/mobile/options")
async def mobile_schedule_change_options(
    org_no: str | None = Query(default=None, max_length=64),
    on_date: date | None = None,
    current_user: AuthenticatedUser = Depends(get_current_user),
) -> dict[str, Any]:
    return success_response(await schedule_change_service.mobile_options(org_no, current_user,on_date))


@router.get("/mobile/mine")
async def mobile_schedule_changes(
    org_no: str | None = Query(default=None, max_length=64),
    current_user: AuthenticatedUser = Depends(require_permissions(["education:schedule-change:view"])),
) -> dict[str, Any]:
    return success_response(await schedule_change_service.mobile_list(org_no, current_user))


@router.post("/mobile/apply")
async def mobile_create_schedule_change(
    payload: dict[str, Any],
    org_no: str | None = Query(default=None, max_length=64),
    current_user: AuthenticatedUser = Depends(require_permissions(["education:schedule-change:apply"])),
) -> dict[str, Any]:
    return success_response(await schedule_change_service.mobile_create(payload, org_no, current_user))


@router.post("/{change_id}/confirm")
@router.post("/mobile/{change_id}/confirm")
async def confirm_schedule_change(
    change_id: str,
    payload: dict[str, Any],
    org_no: str | None = Query(default=None, max_length=64),
    org_id: UUID | None = None,
    current_user: AuthenticatedUser = Depends(require_permissions(["education:schedule-change:apply"])),
) -> dict[str, Any]:
    return success_response(await schedule_change_service.counterpart_decide(change_id, payload, org_no, current_user, org_id=org_id))


@router.post("/mobile/{change_id}/withdraw")
async def mobile_withdraw_schedule_change(
    change_id: str,
    payload: dict[str, Any],
    org_no: str | None = Query(default=None, max_length=64),
    current_user: AuthenticatedUser = Depends(get_current_user),
) -> dict[str, Any]:
    return success_response(await schedule_change_service.withdraw_mobile(change_id, payload, org_no, current_user))


@router.get("/mobile/effective")
async def mobile_effective_schedule_changes(
    view: str = Query(pattern="^(class|teacher)$"),
    resource_no: str = Query(min_length=1, max_length=64),
    org_no: str | None = Query(default=None, max_length=64),
    start_date: date | None = None,
    end_date: date | None = None,
    current_user: AuthenticatedUser = Depends(get_current_user),
) -> dict[str, Any]:
    return success_response(
        await schedule_change_service.effective_changes(
            view=view,
            resource_no=resource_no,
            org_no=org_no,
            current_user=current_user,
            start_date=start_date,
            end_date=end_date,
        )
    )


__all__ = ["router"]
