"""周月检查及整改动作；字段不接受额外输入。"""
from datetime import date
from uuid import UUID
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, field_validator

class Input(BaseModel):
    model_config = ConfigDict(extra='forbid')

class CheckCreate(Input):
    org_id: UUID
    period: Literal['week', 'month']
    day: date

class RectificationCreate(Input):
    item_id: UUID
    owner_user_id: UUID | None = None
    reviewer_user_id: UUID
    due_date: date | None = None
    reason: str = Field(min_length=1, max_length=2000)

    @field_validator('reason')
    @classmethod
    def required(cls, value):
        if not value.strip():
            raise ValueError('请填写确认缺项及整改要求')
        return value.strip()

class RectificationAction(Input):
    action: Literal['submit', 'close', 'return', 'reopen']
    expected_version_no: int = Field(ge=1)
    note: str = Field(min_length=1, max_length=4000)
    due_date: date | None = None
    attachment_ids: list[UUID] = Field(default_factory=list, max_length=10)

    @field_validator('note')
    @classmethod
    def required(cls, value):
        if not value.strip():
            raise ValueError('请填写处理说明或复核意见')
        return value.strip()
