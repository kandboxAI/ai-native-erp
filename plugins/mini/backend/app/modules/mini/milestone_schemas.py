from datetime import date
from typing import Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator


class MilestoneBody(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    title: str = Field(min_length=1, max_length=128)
    due_date: date
    acceptance_criteria: str = Field(min_length=1, max_length=2000)
    task_ids: list[UUID] = Field(max_length=500)
    updated_at: AwareDatetime | None = None


class MilestoneAction(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    action: Literal["submit", "accept", "reject"]
    updated_at: AwareDatetime
    note: str | None = Field(default=None, max_length=1000)

    @model_validator(mode="after")
    def require_reason(self):
        if self.action == "reject" and not self.note:
            raise ValueError("请填写退回原因")
        return self
