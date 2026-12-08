from uuid import UUID
from typing import Literal
from fastapi import APIRouter, Depends, Query
from app.auth.dependencies import require_permissions
from app.auth.schemas import AuthenticatedUser
from app.core.response import success_response
from .teaching_check_schemas import CheckCreate, RectificationCreate, RectificationAction
from .teaching_check_service import service

router = APIRouter(prefix='/teaching-checks')

def require(key):
    return require_permissions(['education:teaching-check:' + key])

@router.get('/options')
async def options(org_id: UUID | None = None, user: AuthenticatedUser = Depends(require('view'))):
    return success_response(await service.options(user, org_id))

@router.get('/batches')
async def batches(org_id: UUID, page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100),
    year_month: str | None = Query(None, pattern=r'^\d{4}-(0[1-9]|1[0-2])$'),
    period: Literal['week', 'month'] | None = None, user: AuthenticatedUser = Depends(require('stats'))):
    return success_response(await service.batches(user, org_id, page, page_size, year_month=year_month, period=period))

@router.post('/batches')
async def generate(payload: CheckCreate, user: AuthenticatedUser = Depends(require('manage'))):
    return success_response(await service.generate(user, payload))

@router.get('/batches/{id}')
async def batch(id: UUID, user: AuthenticatedUser = Depends(require('stats'))):
    return success_response(await service.detail(user, id))

@router.get('/sources/{id}/items')
async def items(id: UUID, page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100), missing_only: bool = True, user: AuthenticatedUser = Depends(require('stats'))):
    return success_response(await service.items(user, id, page, page_size, missing_only))

@router.get('/tasks')
async def tasks(org_id: UUID, page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100), status: str = Query('', max_length=20), user: AuthenticatedUser = Depends(require('view'))):
    return success_response(await service.tasks(user, org_id, page, page_size, status))

@router.post('/tasks')
async def create_task(payload: RectificationCreate, user: AuthenticatedUser = Depends(require('manage'))):
    return success_response(await service.create_task(user, payload))

@router.get('/tasks/{id}')
async def task(id: UUID, user: AuthenticatedUser = Depends(require('view'))):
    return success_response(await service.task(user, id))

@router.post('/tasks/{id}/actions')
async def action(id: UUID, payload: RectificationAction, user: AuthenticatedUser = Depends(require('view'))):
    return success_response(await service.action(user, id, payload))


@router.delete('/batches/{id}')
async def delete_batch(id: UUID, user: AuthenticatedUser = Depends(require('manage'))):
    return success_response(await service.delete_batch(user, id))
