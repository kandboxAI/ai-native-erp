"""通用工单 API 协议。"""

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

from app.db.pagination import PageParams


class TicketListQuery(PageParams):
    status_code: str | None = Field(default=None, max_length=32)
    ticket_type_code: str | None = Field(default=None, max_length=64)
    priority_code: str | None = Field(default=None, max_length=32)
    owner_user_id: UUID | None = None
    mine: bool = False


class TicketCreate(BaseModel):
    org_id: UUID | None = None
    ticket_type_code: str = Field(default="service_request", min_length=1, max_length=64)
    title: str = Field(min_length=1, max_length=256)
    description: str | None = Field(default=None, max_length=20000)
    priority_code: Literal["urgent", "high", "normal", "low"] = "normal"
    category_code: str | None = Field(default=None, max_length=64)
    source_code: str = Field(default="manual", max_length=64)
    requester_user_id: UUID | None = None
    owner_user_id: UUID
    reviewer_user_id: UUID | None = None
    collaborator_user_ids: list[UUID] = Field(default_factory=list, max_length=20)
    due_at: datetime | None = None
    source_plugin_key: str | None = Field(default=None, max_length=64)
    source_object_type_code: str | None = Field(default=None, max_length=128)
    source_object_id: UUID | None = None
    related_object_type_code: str | None = Field(default=None, max_length=128)
    related_object_id: UUID | None = None
    related_object_no_snapshot: str | None = Field(default=None, max_length=128)
    related_object_name_snapshot: str | None = Field(default=None, max_length=256)
    location_text: str | None = Field(default=None, max_length=512)
    contact_name: str | None = Field(default=None, max_length=128)
    contact_phone: str | None = Field(default=None, max_length=64)
    flex_form: dict[str, Any] = Field(default_factory=dict)

    @field_validator("title")
    @classmethod
    def trim_title(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("工单标题不能为空")
        return value


class TicketAction(BaseModel):
    action: Literal["accept", "start", "submit", "approve", "reject", "cancel", "reopen"]
    note: str | None = Field(default=None, max_length=4000)
    version_no: int | None = Field(default=None, ge=1)


class TicketCommentCreate(BaseModel):
    content: str = Field(min_length=1, max_length=10000)
    visibility_code: Literal["internal", "requester"] = "internal"

    @field_validator("content")
    @classmethod
    def trim_content(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("评论内容不能为空")
        return value


class TicketAutomationCheck(BaseModel):
    todo_type_key: Literal["ticket.handling", "ticket.review"] | None = None
    trigger_code: Literal["manual", "event", "schedule"] = "manual"


class TicketTypeUpdate(BaseModel):
    type_code: str = Field(min_length=1, max_length=64)
    type_name: str = Field(min_length=1, max_length=128)
    description: str | None = Field(default=None, max_length=4000)
    automation_policy_key: Literal["advisory", "auto_complete", "human_required"] = "human_required"
    field_schema: dict[str, Any] = Field(default_factory=dict)
