"""项目任务的完整保存契约；时间必须包含时区，工时按小时登记。"""
from decimal import Decimal
from typing import Annotated
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator, model_validator

from .dictionary_specs import DICTIONARIES


def task_choices(dict_code: str) -> list[dict]:
    spec = next(item for item in DICTIONARIES if item["dict_code"] == dict_code)
    return [{"value": key, "label": label} for key, label in spec["items"]]


Hours = Annotated[Decimal, Field(ge=0, max_digits=10, decimal_places=2, allow_inf_nan=False)]


class TaskComment(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    content: str = Field(min_length=1, max_length=2000)


class SubtaskCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    title: str = Field(min_length=1, max_length=200)


class SubtaskCompletion(BaseModel):
    model_config = ConfigDict(extra="forbid")
    is_done: bool = Field(strict=True)


class ScheduleShift(BaseModel):
    model_config = ConfigDict(extra="forbid")
    days: int = Field(strict=True, ge=-3660, le=3660)
    updated_at: AwareDatetime

    @field_validator("days")
    @classmethod
    def nonzero(cls, days):
        if not days:
            raise ValueError("请选择新的计划日期")
        return days


class TaskMove(BaseModel):
    model_config = ConfigDict(extra="forbid")
    parent_task_id: UUID | None
    before_task_id: UUID | None = None
    revision: str = Field(min_length=64, max_length=64)


class ProjectTaskBody(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    task_name: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=10000)
    status_code: str = "todo"
    priority_code: str = "normal"
    assignee_employee_id: UUID | None = None
    planned_start_at: AwareDatetime | None = None
    planned_end_at: AwareDatetime | None = None
    estimated_hours: Hours = Decimal("0")
    progress_rate: int | None = Field(default=None, ge=0, le=100, strict=True)
    actual_hours: Hours = Decimal("0")
    tags: list[Annotated[str, Field(min_length=1, max_length=32)]] = Field(default_factory=list, max_length=20)
    participant_employee_ids: list[UUID] = Field(default_factory=list, max_length=100)

    @field_validator("participant_employee_ids")
    @classmethod
    def unique_participants(cls, value):
        return list(dict.fromkeys(value))

    @field_validator("status_code", "priority_code")
    @classmethod
    def valid_choice(cls, value, info):
        code = "mini_project_task_status" if info.field_name == "status_code" else "mini_project_task_priority"
        if value not in {item["value"] for item in task_choices(code)}:
            raise ValueError("任务状态或优先级无效")
        return value

    @field_validator("tags", mode="before")
    @classmethod
    def normalize_tags(cls, value):
        if isinstance(value, list) and all(isinstance(item, str) for item in value):
            return list(dict.fromkeys(item.strip() for item in value))
        return value

    @model_validator(mode="after")
    def ordered_plan(self):
        if self.planned_start_at and self.planned_end_at and self.planned_end_at < self.planned_start_at:
            raise ValueError("计划完成时间不能早于计划开始时间")
        return self


class ProjectTaskPatch(BaseModel):
    """列表局部修改；服务层与锁定后的当前值合并，再校验完整任务。"""

    model_config = ConfigDict(extra="forbid")
    status_code: str | None = None
    priority_code: str | None = None
    assignee_employee_id: UUID | None = None
    planned_start_at: AwareDatetime | None = None
    planned_end_at: AwareDatetime | None = None
    estimated_hours: Hours | None = None
    progress_rate: int | None = Field(default=None, ge=0, le=100, strict=True)
    actual_hours: Hours | None = None
    tags: list[Annotated[str, Field(min_length=1, max_length=32)]] | None = Field(default=None, max_length=20)
    participant_employee_ids: list[UUID] | None = Field(default=None, max_length=100)

    @model_validator(mode="after")
    def valid_update(self):
        if not self.model_fields_set:
            raise ValueError("请选择需要修改的任务字段")
        nullable = {"assignee_employee_id", "planned_start_at", "planned_end_at"}
        if any(getattr(self, name) is None for name in self.model_fields_set - nullable):
            raise ValueError("状态、优先级、工时、标签及参与者不能为 null；清空列表请传空数组")
        return self
