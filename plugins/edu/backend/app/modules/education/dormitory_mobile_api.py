from uuid import UUID
from fastapi import APIRouter, Depends, Query
from app.auth.dependencies import get_current_user
from app.auth.schemas import AuthenticatedUser
from app.core.response import success_response
from .dormitory_mobile_schemas import MobileCheckSave
from .dormitory_mobile_service import service

router = APIRouter(prefix='/api/education/dormitory/mobile', tags=['小程序查寝'])


@router.get('/context')
async def context(user: AuthenticatedUser = Depends(get_current_user)):
    return success_response(await service.contexts(user))


@router.get('/rooms')
async def rooms(building: str | None = Query(default=None, max_length=128), class_id: UUID | None = None,
                duty_id: UUID | None = None,
                user: AuthenticatedUser = Depends(get_current_user)):
    return success_response(await service.rooms(user, building, class_id, duty_id=duty_id))


@router.get('/rooms/{room_id}')
async def detail(room_id: UUID, class_id: UUID | None = None, duty_id: UUID | None = None, user: AuthenticatedUser = Depends(get_current_user)):
    return success_response(await service.rooms(user, class_id=class_id, room_id=room_id, duty_id=duty_id))


@router.post('/checks')
async def save(body: MobileCheckSave, user: AuthenticatedUser = Depends(get_current_user)):
    return success_response(await service.save(user, body))
