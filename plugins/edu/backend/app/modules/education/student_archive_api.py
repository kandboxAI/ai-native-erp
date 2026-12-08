"""学生档案离校联办端点。"""
from typing import Literal
from decimal import Decimal
from uuid import UUID
from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field
from app.auth.dependencies import get_current_user
from app.auth.schemas import AuthenticatedUser
from app.core.response import success_response
from .student_archive_schemas import ExitCreate
from .student_archive_service import service

router = APIRouter(prefix="/student-exits", tags=["student-archive"])

class Confirmation(BaseModel):
    department: str = Field(max_length=64)
    approved: bool = True
    note: str | None = Field(default=None, max_length=1000)
    is_refund_required: bool | None = None

@router.post("")
async def apply_exit(payload: ExitCreate, user: AuthenticatedUser = Depends(get_current_user)):
    return success_response(await service.apply(payload, user))

@router.post("/{exit_id}/confirm", deprecated=True)
async def confirm_exit(exit_id: UUID, payload: Confirmation, user: AuthenticatedUser = Depends(get_current_user)):
    return success_response(await service.process(exit_id, "confirm", user, payload.department, payload.note, payload.approved, payload.is_refund_required))


class ExitRefundCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    request_key: UUID
    payment_id: UUID
    bill_line_id: UUID | None = None
    amount: Decimal = Field(gt=0, max_digits=18, decimal_places=2)
    refund_method_code: str | None = Field(default=None, max_length=64)
    reason: str = Field(min_length=1, max_length=1000)


@router.get("/{exit_id}/finance")
async def exit_finance(exit_id: UUID, user: AuthenticatedUser = Depends(get_current_user)):
    from .exit_finance_service import service as finance
    return success_response(await finance.detail(exit_id, user))


@router.post("/{exit_id}/refunds")
async def create_exit_refund(exit_id: UUID, payload: ExitRefundCreate, user: AuthenticatedUser = Depends(get_current_user)):
    from .exit_finance_service import service as finance
    return success_response(await finance.create(exit_id, payload, user))

@router.post("/{exit_id}/complete")
async def complete_exit(exit_id: UUID, user: AuthenticatedUser = Depends(get_current_user)):
    return success_response(await service.process(exit_id, "complete", user))


@router.put("/{exit_id}")
async def update_exit(exit_id: UUID, payload: ExitCreate, user: AuthenticatedUser = Depends(get_current_user)):
    return success_response(await service.update(exit_id, payload, user))


class ExitStart(BaseModel):
    starter_choices: dict[str, list[UUID]] | None = None


@router.post("/{exit_id}/prepare")
async def prepare_exit(exit_id: UUID, payload: ExitStart | None = None, user: AuthenticatedUser = Depends(get_current_user)):
    return success_response(await service.prepare(exit_id, user, payload.starter_choices if payload else None))

@router.post("/{exit_id}/cancel")
async def cancel_exit(exit_id: UUID, user: AuthenticatedUser = Depends(get_current_user)):
    return success_response(await service.process(exit_id, "cancel", user))

class FeeReminderRequest(BaseModel):
    student_id: UUID
    line_ids: list[UUID] = Field(min_length=1, max_length=100)
    mode: Literal["self", "all"] = "self"

@router.post("/fee-reminders/send")
async def remind_fees(payload: FeeReminderRequest, user: AuthenticatedUser = Depends(get_current_user)):
    return success_response(await service.remind(payload, user))
