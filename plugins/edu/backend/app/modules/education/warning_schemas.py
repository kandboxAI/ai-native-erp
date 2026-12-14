"""PC 与手机共用的预警帮扶请求契约。"""
from datetime import date
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator, model_validator


class WarningQuery(BaseModel):
    keyword: str = Field(default="", max_length=64)
    status: str = Field(default="", max_length=64)
    level: str = Field(default="", max_length=8)
    category: str = Field(default="", max_length=16)
    class_id: UUID | None = None
    assignee_user_id: UUID | None = None
    only_mine: bool = False
    only_overdue: bool = False
    only_unassigned: bool = False
    only_active: bool = False
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=20, ge=1, le=500)


class WarningAction(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    action: Literal["assign", "verify", "follow", "review", "close", "exception_close", "invalidate", "rejudge", "complete_measure"]
    note: str = Field(default="", max_length=2000)
    visitor: str = Field(default="", max_length=128)
    notify_parent: bool = False
    parent_message: str = Field(default="", max_length=1000)
    assignee_user_id: UUID | None = None
    measure_id: UUID | None = None
    is_goal_met: bool = False
    review_before_close: bool = False
    kind_code: Literal["talk", "parent", "tutoring", "homework", "review", "other"] = "other"
    resolutions: list["ScoreResolution"] = Field(default_factory=list, max_length=50)


class ScoreResolution(BaseModel):
    basis_id: UUID
    score_id: UUID


class HelpMeasureSave(BaseModel):
    content: str = Field(min_length=1, max_length=1000)
    executor_user_id: UUID
    due_date: date
    is_required: bool = True

    @field_validator("content")
    @classmethod
    def nonblank(cls, value):
        if not value.strip():
            raise ValueError("措施内容不能为空")
        return value.strip()


class HelpPlanSave(BaseModel):
    goal: str = Field(min_length=1, max_length=2000)
    criteria: str = Field(min_length=1, max_length=2000)
    start_date: date
    review_date: date
    measures: list[HelpMeasureSave] = Field(default_factory=list, max_length=30)

    @field_validator("goal", "criteria")
    @classmethod
    def nonblank(cls, value):
        if not value.strip():
            raise ValueError("目标和达标条件不能为空")
        return value.strip()

    @model_validator(mode="after")
    def dates(self):
        if self.review_date < self.start_date:
            raise ValueError("复查日期不能早于计划开始日期")
        if any(item.due_date < self.start_date or item.due_date > self.review_date for item in self.measures):
            raise ValueError("措施完成日期须在计划周期内")
        return self


class WarningRuleSave(BaseModel):
    name: Literal["absence_streak", "failing_score", "homework_overdue"]
    enabled: bool = True
    org_id: UUID | None = None
    threshold_value: Decimal | None = Field(default=None, gt=0, le=100)
    recovery_days: int = Field(default=5, ge=1, le=60)
    response_hours: int = Field(default=24, ge=1, le=720)
    review_days: int = Field(default=14, ge=1, le=180)

    @model_validator(mode="after")
    def integer_days(self):
        if self.name != "failing_score" and self.threshold_value is not None and self.threshold_value != int(self.threshold_value):
            raise ValueError("缺勤和作业阈值必须为整数天")
        return self
