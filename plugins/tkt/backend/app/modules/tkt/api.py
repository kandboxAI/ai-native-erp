from uuid import UUID

from fastapi import APIRouter, Depends

from app.auth.dependencies import get_current_user, require_any_permissions, require_permissions
from app.auth.schemas import AuthenticatedUser
from app.core.response import success_response

from . import service
from .schemas import TicketAction, TicketAutomationCheck, TicketCommentCreate, TicketCreate, TicketListQuery, TicketTypeUpdate

router = APIRouter(prefix="/api/tkt", tags=["通用工单"])
READ = ["ticket:list", "ticket:create", "ticket:handle", "ticket:review"]


@router.get("/status")
async def plugin_status(user: AuthenticatedUser = Depends(require_any_permissions(READ))):
    return success_response({"plugin_key": "tkt", "status": "ready"})


@router.get("/options")
async def options(user: AuthenticatedUser = Depends(require_any_permissions(READ))):
    return success_response(await service.options(user))


@router.get("/tickets")
async def list_tickets(query: TicketListQuery = Depends(), user: AuthenticatedUser = Depends(require_any_permissions(READ))):
    return success_response(await service.list_tickets(query, user))


@router.post("/tickets")
async def create_ticket(body: TicketCreate, user: AuthenticatedUser = Depends(require_permissions(["ticket:create"]))):
    return success_response(await service.create(body, user))


@router.get("/tickets/{ticket_id}")
async def detail(ticket_id: UUID, user: AuthenticatedUser = Depends(require_any_permissions(READ))):
    return success_response(await service.detail(ticket_id, user))


@router.post("/tickets/{ticket_id}/actions")
async def action(ticket_id: UUID, body: TicketAction, user: AuthenticatedUser = Depends(get_current_user)):
    return success_response(await service.action(ticket_id, body, user))


@router.post("/tickets/{ticket_id}/comments")
async def comment(ticket_id: UUID, body: TicketCommentCreate, user: AuthenticatedUser = Depends(require_permissions(["ticket:comment"]))):
    return success_response(await service.add_comment(ticket_id, body, user))


@router.post("/tickets/{ticket_id}/automation-check")
async def automation_check(ticket_id: UUID, body: TicketAutomationCheck, user: AuthenticatedUser = Depends(require_permissions(["ticket:automation"]))):
    return success_response(await service.run_auto_check(ticket_id, body, user))


@router.get("/types")
async def list_types(user: AuthenticatedUser = Depends(require_permissions(["ticket:type:manage"]))):
    return success_response(await service.list_types(user))


@router.put("/types")
async def save_type(body: TicketTypeUpdate, user: AuthenticatedUser = Depends(require_permissions(["ticket:type:manage"]))):
    return success_response(await service.save_type(body, user))
