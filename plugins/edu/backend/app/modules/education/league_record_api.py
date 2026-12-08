from uuid import UUID
from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.auth.dependencies import require_permissions
from app.auth.schemas import AuthenticatedUser
from app.core.response import success_response

from . import league_record_service as service
from .league_record_repository import MANAGE, VIEW
from .league_record_schemas import LeagueRecordQuery, LeagueRecordSave

router = APIRouter(prefix="/league-records", tags=["团委工作记录"])


@router.get("")
async def records(query: Annotated[LeagueRecordQuery, Query()], user: AuthenticatedUser = Depends(require_permissions([VIEW]))):
    return success_response(await service.list_records(query, user))


@router.get("/students")
async def students(keyword: str = Query(default="", max_length=100), org_id: UUID | None = None,
                   user: AuthenticatedUser = Depends(require_permissions([VIEW, MANAGE]))):
    return success_response(await service.student_options(user, keyword, org_id))


@router.get("/{record_id}")
async def record(record_id: UUID, user: AuthenticatedUser = Depends(require_permissions([VIEW]))):
    return success_response(await service.detail(record_id, user))


@router.post("")
async def create(body: LeagueRecordSave, user: AuthenticatedUser = Depends(require_permissions([VIEW, MANAGE]))):
    return success_response(await service.save_record(body, user))


@router.put("/{record_id}")
async def update(record_id: UUID, body: LeagueRecordSave, user: AuthenticatedUser = Depends(require_permissions([VIEW, MANAGE]))):
    return success_response(await service.save_record(body, user, record_id))


@router.delete("/{record_id}")
async def delete(record_id: UUID, user: AuthenticatedUser = Depends(require_permissions([VIEW, MANAGE]))):
    return success_response(await service.delete_record(record_id, user))
