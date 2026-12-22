from datetime import date
from typing import Literal
from uuid import UUID
from fastapi import APIRouter, Depends, Query, Response
from app.auth.dependencies import require_permissions
from app.core.response import success_response
from . import service, statement_service as statements
from .schemas import Arrival, Inspection, OrderInput

router = APIRouter(prefix="/api/pur", tags=["采购管理"])
view = Depends(require_permissions([service.VIEW]))
manage = Depends(require_permissions([service.VIEW, service.MANAGE]))


@router.get("/demands")
async def demands(keyword: str = Query("", max_length=128), user=view):
    return success_response(await service.listing(user, keyword))


@router.get("/options")
async def options(keyword: str = Query("", max_length=128), user=manage):
    return success_response(await service.options(user, keyword))


@router.get("/demands/{identifier}/items")
async def demand_items(identifier: UUID, keyword: str | None = Query(None, max_length=256), user=manage):
    return success_response(await service.demand_items(identifier, user, keyword))


@router.get("/demands/{identifier}/drawings")
async def drawings(identifier: UUID, user=view):
    return success_response(await service.drawings(identifier, user))


@router.get("/demands/{identifier}/drawings/zip", response_class=Response)
async def demand_drawing_package(identifier: UUID, user=view):
    return Response(await service.demand_drawing_package(identifier, user), media_type="application/zip")


@router.post("/demands/{identifier}/start")
async def start(identifier: UUID, user=manage):
    await service.start(identifier, user)
    return success_response(None)


@router.get("/orders/{order_id}/drawings", response_class=Response)
async def drawing_package(order_id: UUID, user=view):
    return Response(await service.drawing_package(order_id, user), media_type="application/zip")


@router.post("/orders")
async def purchase(body: OrderInput, user=manage):
    return success_response(await service.purchase(body, user))


@router.post("/demands/{identifier}/receipts")
async def receive(identifier: UUID, body: Arrival, user=manage):
    await service.receive(identifier, body, user)
    return success_response(None)


@router.post("/demands/{identifier}/inspections")
async def inspect(identifier: UUID, body: Inspection, user=Depends(require_permissions([service.VIEW, service.INSPECT]))):
    await service.receive(identifier, body, user, inspection=True)
    return success_response(None)


@router.get("/statements/options")
async def statement_options(user=view):
    return success_response(await statements.options(user))


@router.get("/statements/policy")
async def statement_policy(org_id: UUID, supplier_id: UUID, user=view):
    return success_response(await statements.policy(user, org_id, supplier_id))


@router.post("/statements/policy")
async def update_policy(body: statements.Policy, user=manage):
    return success_response(await statements.policy(user, body.org_id, body.supplier_id, body))


@router.get("/tracking")
async def tracking(org_id: UUID, supplier_id: UUID | None = None, start: date | None = None,
                   end: date | None = None, user=view):
    return success_response(await statements.tracking(user, org_id, supplier_id, start, end))


@router.get("/statements")
async def list_statements(query: statements.Period = Query(), user=view):
    return success_response(await statements.listing(user, query))


profile = Depends(require_permissions([service.VIEW, service.MANAGE, statements.PROFILE]))


@router.get("/buyers")
async def buyer_list(org_id: UUID, user=Depends(require_permissions([service.VIEW, statements.PROFILE]))):
    return success_response(await statements.buyers(user, org_id))


@router.post("/buyers")
async def save_buyer(body: statements.BuyerInput, user=profile):
    return success_response(await statements.update_buyer(user, body))


@router.get("/sellers")
async def seller_list(org_id: UUID, user=Depends(require_permissions([service.VIEW, statements.PROFILE]))):
    return success_response(await statements.sellers(user, org_id))


@router.get("/sellers/master")
async def seller_master(org_id: UUID, supplier_id: UUID, user=profile):
    return success_response(await statements.supplier_party(user, org_id, supplier_id))


@router.post("/statements/profiles")
async def save_profiles(body: statements.ProfileInput, user=profile):
    return success_response(await statements.update_profiles(user, body))


@router.get("/statements/profiles")
async def statement_profiles(org_id: UUID, supplier_id: UUID, user=profile):
    return success_response(await statements.party_options(user, org_id, supplier_id))


@router.post("/statements")
async def create_statement(body: statements.Create, user=profile):
    return success_response(await statements.create(user, body))


@router.get("/statements/{identifier}")
async def statement_detail(identifier: UUID, user=view):
    return success_response(await statements.document(user, identifier))


@router.post("/statements/{identifier}/{action}")
async def statement_action(identifier: UUID, action: Literal["confirm","void"], user=manage):
    return success_response(await statements.document(user, identifier, action))
