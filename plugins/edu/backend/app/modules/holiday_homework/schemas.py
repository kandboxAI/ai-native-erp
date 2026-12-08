from datetime import date as Date
from uuid import UUID
from typing import Literal
from pydantic import Field, model_validator
from app.modules.class_log.schemas import Input


class BatchSave(Input):
    academic_year: str = Field(min_length=1, max_length=64)
    academic_term: str = Field(min_length=1, max_length=128)
    kind: Literal["winter", "summer"]
    start_date: Date
    end_date: Date
    class_ids: list[UUID] = Field(min_length=1, max_length=100)
    deadline: str = Field(pattern=r"^(?:[01]\d|2[0-3]):[0-5]\d$")
    alert_days: int = Field(default=2, ge=1, le=30)
    assignment: str = Field(default="", max_length=5000)
    attachment_ids: list[UUID] | None = Field(default=None, max_length=6)
    expected_version: int | None = Field(default=None, ge=1)

    @model_validator(mode="after")
    def dates(self):
        if self.start_date > self.end_date:
            raise ValueError("作业开始日期不能晚于结束日期")
        if (self.end_date-self.start_date).days > 180:
            raise ValueError("单次假期作业不能超过181天")
        if len(set(self.class_ids)) != len(self.class_ids):
            raise ValueError("布置班级不能重复")
        return self


class SubmissionSave(Input):
    student_id: UUID
    date: Date
    photo_ids: list[UUID] = Field(min_length=1, max_length=6, description="作业照片：先经 /api/files 直传，提交文件 ID")
    note: str = Field(default="", max_length=5000)
    expected_version: int | None = Field(default=None, ge=1)
