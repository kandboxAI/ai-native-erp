from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from app.auth.dependencies import require_any_permissions, require_permissions
from app.auth.schemas import AuthenticatedUser
from app.core.response import success_response
from app.core.exceptions import AppException

from . import elevator_cycle_service as service
from .elevator_cycle_schemas import (
    CycleAction, CycleQuery, CycleWrite, HazardAction, HazardQuery, HazardSourceWrite, HazardWrite,
)
from .elevator_cycle_spec import PERM_HAZARD_CREATE, PERM_HAZARD_LIST

router = APIRouter(prefix="/api/patrol", tags=["patrol"])


@router.post("/elevator-cycles/list")
async def cycles(payload: CycleQuery, user: AuthenticatedUser = Depends(require_any_permissions(["patrol_record:list", "patrol_record:mine"]))):
    return success_response(await service.list_cycles(user, payload))


@router.get("/elevator-cycles/{row_id}")
async def cycle_detail(row_id: UUID, mine: bool = False, user: AuthenticatedUser = Depends(require_any_permissions(["patrol_record:list", "patrol_record:mine"]))):
    return success_response(await service.cycle_detail(user, row_id, mine=mine))


@router.post("/elevator-cycles")
async def create_cycle(payload: CycleWrite, user: AuthenticatedUser = Depends(require_permissions(["patrol_record:create"]))):
    return success_response(await service.save_cycle(user, payload))


@router.put("/elevator-cycles/{row_id}")
async def save_cycle(row_id: UUID, payload: CycleWrite, user: AuthenticatedUser = Depends(require_permissions(["patrol_record:create"]))):
    return success_response(await service.save_cycle(user, payload, row_id))


@router.post("/elevator-cycles/{row_id}/submit")
async def submit_cycle(row_id: UUID, user: AuthenticatedUser = Depends(require_permissions(["patrol_record:create"]))):
    raise AppException("周月巡查已改为直接登记，请更新客户端后重新填写并保存", status_code=410)


@router.post("/elevator-cycles/{row_id}/action")
async def act_cycle(row_id: UUID, payload: CycleAction, user: AuthenticatedUser = Depends(require_permissions(["patrol_record:delete"]))):
    return success_response(await service.act_cycle(user, row_id, payload))


@router.get("/elevator-hazards/source-options")
async def sources(elevator_id: UUID, inspection_type_code: Literal["daily", "weekly", "monthly"],
                  page: int = Query(default=1, ge=1), page_size: int = Query(default=50, ge=1, le=100),
                  user: AuthenticatedUser = Depends(require_permissions([PERM_HAZARD_CREATE, "patrol_record:list"]))):
    return success_response(await service.source_options(user, elevator_id, inspection_type_code, page, page_size))


@router.get("/elevator-hazards/elevator-options")
async def hazard_elevators(user: AuthenticatedUser = Depends(require_permissions([PERM_HAZARD_CREATE, "patrol_record:list"]))):
    return success_response(await service.hazard_elevator_options(user))


@router.get("/elevator-hazards/assignee-options")
async def assignees(elevator_id: UUID, keyword: str = Query(default="", max_length=128),
                    user: AuthenticatedUser = Depends(require_permissions([PERM_HAZARD_CREATE]))):
    raise AppException("当前隐患仅登记发现情况，整改责任人在线下填写", status_code=410)


@router.post("/elevator-hazards/list")
async def hazards(payload: HazardQuery, user: AuthenticatedUser = Depends(require_permissions([PERM_HAZARD_LIST]))):
    return success_response(await service.list_hazards(user, payload))


@router.get("/elevator-hazards/filter-options")
async def hazard_filters(keyword: str = Query(default="", max_length=128),
                         user: AuthenticatedUser = Depends(require_permissions([PERM_HAZARD_LIST]))):
    return success_response(await service.hazard_filter_options(user))


@router.get("/elevator-hazards/{row_id}")
async def hazard_detail(row_id: UUID, user: AuthenticatedUser = Depends(require_permissions([PERM_HAZARD_LIST]))):
    return success_response(await service.hazard_detail(user, row_id))


@router.post("/elevator-hazards")
async def create_hazard(payload: HazardWrite, user: AuthenticatedUser = Depends(require_permissions([PERM_HAZARD_CREATE]))):
    return success_response(await service.create_hazard(user, payload))


@router.post("/elevator-hazards/{row_id}/sources")
async def link_hazard(row_id: UUID, payload: HazardSourceWrite, user: AuthenticatedUser = Depends(require_permissions([PERM_HAZARD_CREATE]))):
    return success_response(await service.link_hazard(user, row_id, payload))


@router.post("/elevator-hazards/{row_id}/action")
async def act_hazard(row_id: UUID, payload: HazardAction, user: AuthenticatedUser = Depends(require_any_permissions([PERM_HAZARD_LIST, PERM_HAZARD_CREATE]))):
    return success_response(await service.act_hazard(user, row_id, payload))
