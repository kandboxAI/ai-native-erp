"""日报直接汇报契约；员工与组织由服务端确定。"""
from datetime import date
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator, model_validator

from .project_task_schemas import task_choices


class DailyReportBody(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    report_date: date
    work_content: str = Field(min_length=1, max_length=10000)
    next_plan: str | None = Field(default=None, max_length=5000)
    blockers: str | None = Field(default=None, max_length=5000)


class LinkedTaskStatusBody(BaseModel):
    """日报侧栏只改关联任务的状态，不接收任务的其他字段。"""

    model_config = ConfigDict(extra="forbid")
    status_code: str

    @field_validator("status_code")
    @classmethod
    def known_status(cls, value):
        allowed = {item["value"] for item in task_choices("mini_project_task_status")}
        if value not in allowed:
            raise ValueError("任务状态无效")
        return value


class TaskFeedback(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    task_id: UUID
    updated_at: AwareDatetime
    status_code: Literal["in_progress", "blocked", "done"] | None = None
    progress_rate: int | None = Field(default=None, ge=0, le=100, strict=True)
    added_hours: Decimal = Field(default=Decimal(0), ge=0, le=24, decimal_places=2, allow_inf_nan=False)
    blocker: str = Field(default="", max_length=300)


class ReportConfirmation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    review_id: UUID
    updates: list[TaskFeedback] = Field(default_factory=list, max_length=60)

    @model_validator(mode="after")
    def validate_updates(self):
        if len({entry.task_id for entry in self.updates}) != len(self.updates):
            raise ValueError("同一任务只能同步一次")
        if sum(entry.added_hours for entry in self.updates) > 24:
            raise ValueError("当日新增工时合计不能超过 24 小时")
        return self
