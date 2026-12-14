"""新课表流程的严格HTTP契约；不接收客户端完整图或批准标志。"""
from datetime import date, datetime
from typing import Literal
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt


class Command(BaseModel):
    model_config=ConfigDict(extra='forbid')
    org_id: UUID


class FreezeBody(Command):
    plan_id: UUID
    expected_version_no: StrictInt=Field(gt=0)
    expected_updated_at: datetime
    school_timezone: str=Field(min_length=1,max_length=64)
    declare_new_origins: StrictBool=False


class CalendarException(BaseModel):
    model_config=ConfigDict(extra='forbid')
    occurrence_date: date
    action_code: Literal['cancelled','teaching_date']
    teaching_date: date | None=None
    reason: str=Field(min_length=1,max_length=2000)


class CalendarBody(Command):
    snapshot_id: UUID
    revision_no: StrictInt=Field(gt=0)
    exceptions: list[CalendarException]=Field(default_factory=list,max_length=366)
    explicitly_no_exceptions: StrictBool=False


class SubmitBody(Command):
    request_key: UUID
    snapshot_id: UUID
    calendar_id: UUID
    class_id: UUID
    class_major_id: UUID | None=None
    valid_from: date
    valid_to: date | None=None


class WithdrawalBody(Command):
    effective_on: date
    reason: str=Field(min_length=1,max_length=2000)


class ChangeBody(BaseModel):
    model_config=ConfigDict(extra='forbid')
    entry_id: UUID
    source_date: date
    change_kind_code: Literal['move','extra','substitute','self_study','cancelled']
    reason: str=Field(min_length=1,max_length=2000)
    target_date: date | None=None
    target_room_id: UUID | None=None
    target_slot_ids: tuple[UUID,...]=Field(default=(),max_length=200)
    replaced_teacher_id: UUID | None=None
    target_teacher_id: UUID | None=None
    teacher_role_code: Literal['lead','assistant'] | None=None


class ChangeSubmitBody(Command):
    source_request_id: UUID
    request_key: UUID
    changes: list[ChangeBody]=Field(min_length=1,max_length=2)


class RetryNoticeBody(Command):
    pass


class PublishBody(Command):
    plan_id: UUID
    request_key: UUID
    valid_from: date | None=None
    confirm_soft: StrictBool=False
    expected_calendar_revision: StrictInt | None=Field(default=None,ge=0)
    expected_updated_at: datetime | None=None

class TermCalendarBody(Command):
    term_id: UUID
    revision_no: StrictInt=Field(ge=0)
    school_timezone: str=Field(default='Asia/Shanghai',min_length=1,max_length=64)
    exceptions: list[CalendarException]=Field(default_factory=list,max_length=366)
