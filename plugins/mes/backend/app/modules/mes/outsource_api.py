from uuid import UUID
from fastapi import APIRouter, Depends, Response
from app.auth.dependencies import require_permissions
from app.core.response import success_response
from . import outsource_service as service

router = APIRouter(prefix="/outsourcing")
view = Depends(require_permissions(["pur:order:list"]))
manage = Depends(require_permissions(["pur:order:list", "pur:order:manage"]))


@router.get("")
async def listing(user=view):
    return success_response(await service.listing(user))


@router.post("/{identifier}")
async def place(identifier: UUID, body: service.OrderInput, user=manage):
    return success_response(await service.place(identifier, body, user))


@router.post("/{identifier}/cancel")
async def cancel(identifier: UUID, body: service.CancelInput, user=manage):
    return success_response(await service.cancel(identifier, body, user))


@router.get("/{identifier}/drawings", response_class=Response)
async def drawings(identifier: UUID, user=view):
    return Response(await service.drawings(identifier, user), media_type="application/zip")


@router.get("/{identifier}/drawings/files")
async def drawing_files(identifier: UUID, user=view):
    return success_response(await service.drawings(identifier, user, preview=True))
