from datetime import datetime, date
from typing import Literal
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from app.framework.datetime_local import local_now, to_local_datetime

INCIDENT_TYPES = ["打架", "欺凌", "人身伤害", "治安事件", "其他"]
HAZARD_TYPES = ["设施隐患", "消防隐患", "秩序隐患", "其他"]
STATUSES = ["已上报", "处置中", "待验收", "已处置"]
NEXT_STATUS = dict(zip(STATUSES, STATUSES[1:]))


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class IncidentCreate(Input):
    can_use_in_portrait: bool | None = None
    class_id: UUID
    student_ids: list[UUID] = Field(min_length=1, max_length=100)
    happened_at: datetime
    category: Literal["打架", "欺凌", "人身伤害", "治安事件", "其他"]
    title: str = Field(min_length=1, max_length=200)
    location: str = Field(min_length=1, max_length=255)
    description: str = Field(min_length=1, max_length=10000)
    photo_ids: list[UUID] = Field(default_factory=list, max_length=6, description="照片：先经 /api/files 直传，提交文件 ID")

    @field_validator("happened_at")
    @classmethod
    def happened(cls, value):
        value = to_local_datetime(value)
        if value > local_now():
            raise ValueError("发生时间不能晚于当前时间")
        return value

    @field_validator("student_ids")
    @classmethod
    def distinct_students(cls, value):
        if len(value) != len(set(value)):
            raise ValueError("涉及学生不能重复选择")
        return value


class HazardCreate(IncidentCreate):
    class_id: UUID | None = None
    student_ids: list[UUID] = Field(default_factory=list, max_length=100)
    category: Literal["设施隐患", "消防隐患", "秩序隐患", "其他"]

    @model_validator(mode="after")
    def require_student_class(self):
        if self.student_ids and self.class_id is None:
            raise ValueError("关联学生时请选择班级")
        return self


class IncidentProcess(Input):
    can_use_in_portrait: bool | None = None
    to_status: Literal["处置中", "待验收", "已处置"]
    expected_version: int = Field(ge=1)
    note: str = Field(min_length=1, max_length=5000)
    parent_contacted: bool = False
    result: str = Field(default="", max_length=5000)

    @model_validator(mode="after")
    def requirements(self):
        if self.to_status == "已处置" and not self.result:
            raise ValueError("请填写处置结果")
        if self.to_status != "已处置" and self.result:
            raise ValueError("处置结果仅在验收时填写")
        return self


class IncidentQuery(BaseModel):
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=20, ge=1, le=100)
    keyword: str = Field(default="", max_length=128)
    class_id: UUID | None = None
    category: Literal["打架", "欺凌", "人身伤害", "治安事件", "其他"] | None = None
    status: Literal["已上报", "处置中", "待验收", "已处置"] | None = None
    open_only: bool = False
    date_from: date | None = None
    date_to: date | None = None

    @model_validator(mode="after")
    def dates(self):
        if self.date_from and self.date_to and self.date_from > self.date_to:
            raise ValueError("开始日期不能晚于结束日期")
        return self


class HazardQuery(IncidentQuery):
    category: Literal["设施隐患", "消防隐患", "秩序隐患", "其他"] | None = None
