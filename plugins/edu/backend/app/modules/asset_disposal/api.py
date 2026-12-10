from uuid import UUID
from typing import Literal

from fastapi import APIRouter, Depends

from app.auth.dependencies import require_any_permissions, require_permissions
from app.auth.schemas import AuthenticatedUser
from app.core.response import success_response

from .schemas import DisposalComplete, DisposalCreate, DisposalQuery, DisposalUpdate, DisposalVoid, METHOD_OPTIONS, RepairToDisposal, STATUS_OPTIONS, CATEGORY_OPTIONS
from .service import service

router = APIRouter(prefix="/api/asset-disposals", tags=["asset_disposal"])

@router.get("/options")
async def options(user: AuthenticatedUser = Depends(require_permissions(["asset_disposal:list"]))):
    return success_response({"categories": CATEGORY_OPTIONS, "statuses": STATUS_OPTIONS, "methods": METHOD_OPTIONS})


@router.get("/assignee-options")
async def assignee_options(
    org_id: UUID | None = None, keyword: str = "", purpose: Literal["receiver", "handler"] = "receiver",
    permission_key: Literal["asset_disposal:create", "asset_disposal:complete"] = "asset_disposal:create",
    user: AuthenticatedUser = Depends(require_any_permissions(["asset_disposal:create", "asset_disposal:complete"])),
):
    return success_response(await service.assignee_options(org_id, user, permission_key, keyword[:128], receiver=purpose == "receiver"))

@router.get("")
async def listing(query: DisposalQuery = Depends(), user: AuthenticatedUser = Depends(require_permissions(["asset_disposal:list"]))):
    return success_response(await service.list(query,user))

@router.get("/summary")
async def summary(user: AuthenticatedUser = Depends(require_permissions(["asset_disposal:list"]))):
    return success_response(await service.summary(user))

@router.get("/{row_id}")
async def detail(row_id: UUID, user: AuthenticatedUser = Depends(require_permissions(["asset_disposal:detail"]))):
    return success_response(await service.detail(row_id,user))

@router.post("")
async def create(body: DisposalCreate, user: AuthenticatedUser = Depends(require_permissions(["asset_disposal:create"]))):
    return success_response(await service.create(body,user))

@router.post("/from-repair/{repair_id}")
async def from_repair(repair_id: UUID, body: RepairToDisposal, user: AuthenticatedUser = Depends(require_permissions(["asset_disposal:create","repair_order:handle"]))):
    return success_response(await service.from_repair(repair_id,body,user))

@router.put("/{row_id}")
async def update(row_id: UUID, body: DisposalUpdate, user: AuthenticatedUser = Depends(require_permissions(["asset_disposal:update"]))):
    return success_response(await service.update(row_id,body,user))

@router.post("/{row_id}/complete")
async def complete(row_id: UUID, body: DisposalComplete, user: AuthenticatedUser = Depends(require_permissions(["asset_disposal:complete"]))):
    return success_response(await service.complete(row_id,body,user))

@router.post("/{row_id}/void")
async def void(row_id: UUID, body: DisposalVoid, user: AuthenticatedUser = Depends(require_permissions(["asset_disposal:void"]))):
    return success_response(await service.void(row_id,body,user))
