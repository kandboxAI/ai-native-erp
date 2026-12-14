from typing import Annotated
from uuid import UUID
from fastapi import APIRouter, Depends, Query
from app.auth.dependencies import require_permissions
from app.auth.schemas import AuthenticatedUser
from app.core.response import success_response
from . import dormitory_duty_service as service
from .dormitory_duty_repository import VIEW, MANAGE
from .dormitory_duty_schemas import DutyQuery, DutySave

router = APIRouter(prefix='/dormitory/weekend-duties', tags=['查寝排班'])


@router.get('')
async def listing(query: Annotated[DutyQuery, Query()], user: AuthenticatedUser = Depends(require_permissions([VIEW]))):
    return success_response(await service.listing(query, user))


@router.get('/options')
async def options(org_id: UUID | None = None, user: AuthenticatedUser = Depends(require_permissions([VIEW, MANAGE]))):
    return success_response(await service.options(user, org_id))


@router.post('')
async def create(body: DutySave, user: AuthenticatedUser = Depends(require_permissions([VIEW, MANAGE]))):
    return success_response(await service.save(body, user))


@router.put('/{duty_id}')
async def update(duty_id: UUID, body: DutySave, user: AuthenticatedUser = Depends(require_permissions([VIEW, MANAGE]))):
    return success_response(await service.save(body, user, duty_id))
