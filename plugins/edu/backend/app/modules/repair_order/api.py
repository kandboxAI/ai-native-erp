from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends

from app.auth.dependencies import require_any_permissions, require_permissions
from app.auth.schemas import AuthenticatedUser
from app.core.response import paginated_response, success_response

from .schemas import (
    CATEGORY_OPTIONS,
    STATUS_OPTIONS,
    URGENCY_OPTIONS,
    RepairAcceptBody,
    RepairCancelBody,
    RepairDecisionBody,
    RepairOrderSubmit,
    RepairAssetQuery,
    RepairOrderListQuery,
    RepairOutsourceBody,
    RepairProgressCreate,
    RepairRejectBody,
    RepairSubmitAcceptanceBody,
)
from .service import service
from .integration import source_options

router = APIRouter(prefix="/api/repair_order", tags=["repair_order"])


@router.get("/options")
async def options(
    _: AuthenticatedUser = Depends(require_any_permissions(["repair_order:create", "repair_order:list"])),
) -> dict[str, Any]:
    return success_response({"categories": CATEGORY_OPTIONS, "urgencies": URGENCY_OPTIONS, "statuses": STATUS_OPTIONS, "sources": source_options()})


@router.get("/mine")
async def mine(
    params: RepairOrderListQuery = Depends(),
    user: AuthenticatedUser = Depends(require_permissions(["repair_order:create"])),
) -> dict[str, Any]:
    return paginated_response(**await service.list(params, user, mine=True))


@router.get("/form-context")
async def form_context(
    user: AuthenticatedUser = Depends(require_permissions(["repair_order:create"])),
) -> dict[str, Any]:
    return success_response(await service.form_context(user))


@router.get("/asset-options")
async def asset_options(
    params: RepairAssetQuery = Depends(),
    user: AuthenticatedUser = Depends(require_permissions(["repair_order:create"])),
) -> dict[str, Any]:
    return paginated_response(**await service.asset_options(params, user))


@router.get("/list")
async def list_orders(
    params: RepairOrderListQuery = Depends(),
    user: AuthenticatedUser = Depends(require_permissions(["repair_order:list"])),
) -> dict[str, Any]:
    return paginated_response(**await service.list(params, user, mine=False))


@router.get("/summary")
async def summary(
    user: AuthenticatedUser = Depends(require_permissions(["repair_order:list"])),
) -> dict[str, Any]:
    return success_response(await service.summary(user))


@router.get("/detail/{order_id}")
async def detail(
    order_id: UUID,
    user: AuthenticatedUser = Depends(require_any_permissions(["repair_order:create", "repair_order:detail"])),
) -> dict[str, Any]:
    return success_response((await service.detail(order_id, user)).model_dump(mode="json"))


@router.post("/create")
async def create(
    body: RepairOrderSubmit,
    user: AuthenticatedUser = Depends(require_permissions(["repair_order:create"])),
) -> dict[str, Any]:
    return success_response((await service.create(body.model_dump(), user)).model_dump(mode="json"))


@router.post("/cancel/{order_id}")
async def cancel(
    order_id: UUID,
    body: RepairCancelBody,
    user: AuthenticatedUser = Depends(require_permissions(["repair_order:create"])),
) -> dict[str, Any]:
    return success_response((await service.cancel(order_id, body.reason, user)).model_dump(mode="json"))


@router.post("/accept/{order_id}")
async def accept(
    order_id: UUID,
    body: RepairAcceptBody,
    user: AuthenticatedUser = Depends(require_permissions(["repair_order:handle"])),
) -> dict[str, Any]:
    return success_response((await service.accept(order_id, body.model_dump(), user)).model_dump(mode="json"))


@router.post("/progress/{order_id}")
async def progress(
    order_id: UUID,
    body: RepairProgressCreate,
    user: AuthenticatedUser = Depends(require_permissions(["repair_order:handle"])),
) -> dict[str, Any]:
    return success_response((await service.add_progress(order_id, body.model_dump(), user)).model_dump(mode="json"))


@router.post("/outsource/{order_id}")
async def outsource(
    order_id: UUID,
    body: RepairOutsourceBody,
    user: AuthenticatedUser = Depends(require_permissions(["repair_order:handle"])),
) -> dict[str, Any]:
    return success_response((await service.outsource(order_id, body.model_dump(), user)).model_dump(mode="json"))


@router.post("/submit-acceptance/{order_id}")
async def submit_acceptance(
    order_id: UUID,
    body: RepairSubmitAcceptanceBody,
    user: AuthenticatedUser = Depends(require_permissions(["repair_order:handle"])),
) -> dict[str, Any]:
    return success_response((await service.submit_acceptance(order_id, body.model_dump(), user)).model_dump(mode="json"))


@router.post("/reporter-accept/{order_id}")
async def reporter_accept(
    order_id: UUID,
    body: RepairDecisionBody,
    user: AuthenticatedUser = Depends(require_permissions(["repair_order:accept"])),
) -> dict[str, Any]:
    return success_response((await service.reporter_decision(order_id, body.model_dump(), user, approved=True)).model_dump(mode="json"))


@router.post("/reporter-reject/{order_id}")
async def reporter_reject(
    order_id: UUID,
    body: RepairDecisionBody,
    user: AuthenticatedUser = Depends(require_permissions(["repair_order:accept"])),
) -> dict[str, Any]:
    return success_response((await service.reporter_decision(order_id, body.model_dump(), user, approved=False)).model_dump(mode="json"))


@router.post("/reject/{order_id}")
async def reject(
    order_id: UUID,
    body: RepairRejectBody,
    user: AuthenticatedUser = Depends(require_permissions(["repair_order:handle"])),
) -> dict[str, Any]:
    return success_response((await service.reject_order(order_id, body.model_dump(), user)).model_dump(mode="json"))

