from __future__ import annotations

from datetime import date
from typing import Annotated, Literal
from uuid import UUID
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, StringConstraints

from app.auth.dependencies import require_permissions
from app.auth.schemas import AuthenticatedUser
from app.core.response import success_response

from .league_repository import DRAFT_PERMISSION, MOBILE_DRAFT_PERMISSION
from .league_service import LeagueFeeReminderPayload, league_service
from .league_fee_service import LeagueFeeSetting
from . import league_workflow

router = APIRouter()


@router.get("/league/fee-settings")
async def league_fee_settings(user: AuthenticatedUser = Depends(require_permissions(["student_league:register"]))):
    from .league_fee_service import get_setting, NOTICE_TITLE, NOTICE_CONTENT
    return success_response({**(await get_setting()).model_dump(mode="json"),
                             "notice_title": NOTICE_TITLE, "notice_content": NOTICE_CONTENT})


@router.put("/league/fee-settings")
async def update_league_fee_settings(body: LeagueFeeSetting, user: AuthenticatedUser = Depends(require_permissions(["student_league:register"]))):
    from .league_fee_service import save_setting
    await save_setting(body, user)
    return success_response(body.model_dump())


class LeagueAdvance(BaseModel):
    join_date: date | None = None
    student_ids: list[UUID] = Field(min_length=1, max_length=200)
    status_code: Literal["volunteer_received", "joined"]

class LeagueCertificateMonth(BaseModel):
    received_on: date | None = None


@router.put("/league/certificate/{student_id}")
async def save_certificate_month(
    student_id: UUID, body: LeagueCertificateMonth,
    user: AuthenticatedUser = Depends(require_permissions(["student:list", "student:update", "student_league:register"])),
):
    await league_service.save_certificate_month(student_id, body.received_on, user)
    return success_response({"received_on": body.received_on.replace(day=1) if body.received_on else None})


class LeagueDraft(BaseModel):
    content: Annotated[str, StringConstraints(strip_whitespace=True, max_length=20000)]


DraftKind = Literal["application", "volunteer"]


@router.post("/league/mobile/{student_id}/{kind}/generate")
async def generate_own_league_draft(student_id: UUID, kind: DraftKind,
    user: AuthenticatedUser = Depends(require_permissions([MOBILE_DRAFT_PERMISSION]))):
    from .league_generation_service import request
    return success_response(await request(student_id, kind, user))


@router.post("/league/mobile/{student_id}/application")
async def submit_league_application(
    student_id: UUID,
    user: AuthenticatedUser = Depends(require_permissions([MOBILE_DRAFT_PERMISSION])),
):
    return success_response(await league_workflow.submit(student_id, user))


@router.post("/league/mobile/{student_id}/volunteer")
async def confirm_league_volunteer(
    student_id: UUID,
    user: AuthenticatedUser = Depends(require_permissions([MOBILE_DRAFT_PERMISSION])),
):
    return success_response(await league_workflow.confirm_volunteer(student_id, user))


@router.get("/league/materials/{student_id}")
async def league_materials(student_id: UUID, user: AuthenticatedUser = Depends(require_permissions(["student_league:register"]))):
    return success_response(await league_workflow.materials(student_id, user))


@router.get("/league/mobile/drafts")
async def mobile_league_drafts(user: AuthenticatedUser = Depends(require_permissions([MOBILE_DRAFT_PERMISSION]))):
    return success_response(await league_service.mobile_drafts(user))


@router.get("/league/drafts/{student_id}/{kind}")
async def league_draft(
    student_id: UUID, kind: DraftKind,
    user: AuthenticatedUser = Depends(require_permissions(["student:list", "student:update", DRAFT_PERMISSION])),
):
    return success_response(await league_service.draft(student_id, f"{kind}_draft", user))


@router.put("/league/drafts/{student_id}/{kind}")
async def save_league_draft(
    student_id: UUID, kind: DraftKind, body: LeagueDraft,
    user: AuthenticatedUser = Depends(require_permissions(["student:list", "student:update", DRAFT_PERMISSION])),
):
    await league_service.save_draft(student_id, f"{kind}_draft", body.content, user)
    return success_response({"content": body.content})


@router.post("/league/drafts/{student_id}/{kind}/generate")
async def generate_league_draft(student_id: UUID, kind: DraftKind,
    user: AuthenticatedUser = Depends(require_permissions(["student:list", "student:update", DRAFT_PERMISSION]))):
    return success_response(await league_service.generate_draft(student_id, kind, user))


@router.get("/league/progress")
async def league_progress(user: AuthenticatedUser = Depends(require_permissions(["student:list"]))):
    return success_response(await league_service.progress(user))


@router.post("/league/progress")
async def advance_league(
    body: LeagueAdvance,
    user: AuthenticatedUser = Depends(require_permissions(["student:list", "student:update"])),
):
    return success_response(await league_service.advance(body.student_ids, body.status_code, user, join_date=body.join_date))


@router.post("/league/notice")
async def remind_league_fees(
    payload: LeagueFeeReminderPayload,
    current_user: AuthenticatedUser = Depends(require_permissions(["student:list"])),
):
    result = await league_service.remind_fees(payload, current_user)
    return success_response(result.model_dump())
