from fastapi import APIRouter, Depends, Request
from app.auth.dependencies import require_permissions
from app.auth.schemas import AuthenticatedUser
from app.core.response import success_response
from .paper_schemas import PaperGenerateRequest, PaperLogWrite, PaperStatusWrite
from .paper_service import paper_service as service

router = APIRouter(prefix="/question-bank/papers")
def permission(code): return Depends(require_permissions([code]))

@router.post("/generate")
async def generate(payload: PaperGenerateRequest, user: AuthenticatedUser = permission("education:create")): return success_response(await service.generate(payload, user))
@router.get("")
async def tasks(keyword: str | None = None, status: str | None = None, user: AuthenticatedUser = permission("education:list")): return success_response(await service.list_tasks(keyword, status, user))
@router.post("/{task_id}/status")
async def status(task_id: str, payload: PaperStatusWrite, user: AuthenticatedUser = permission("education:update")): return success_response(await service.change_status(task_id, payload, user))
@router.post("/{task_id}/logs")
async def log(task_id: str, payload: PaperLogWrite, request: Request, user: AuthenticatedUser = permission("education:export")): return success_response(await service.record_log(task_id, payload, user, request.client.host if request.client else None))
@router.get("/logs/all")
async def logs(user: AuthenticatedUser = permission("education:export")): return success_response(await service.list_logs(user))

__all__ = ["router"]
