from datetime import date, datetime
from uuid import UUID
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from app.db.pagination import PageParams


class HomeworkTaskQuery(PageParams):
    keyword: str | None = Field(default=None, max_length=128)
    status_code: str | None = None


class HomeworkTaskCreate(BaseModel):
    teacher_id: UUID | None = None
    offering_id: UUID
    lesson_date: date | None = None
    lesson_key: str | None = Field(default=None,min_length=1,max_length=128)

    @model_validator(mode='after')
    def lesson_selection(self):
        if (self.lesson_date is None)!=(self.lesson_key is None):raise ValueError('请选择完整的历史课次')
        return self
    title: str = Field(min_length=1, max_length=160)
    description: str = Field(min_length=1, max_length=5000)
    deadline_at: datetime
    correction_enabled: bool = False
    correction_hours: int = Field(default=48, ge=1, le=720)


class HomeworkRecipientQuery(PageParams):
    keyword: str | None = Field(default=None, max_length=128)
    status_code: str | None = None
    is_sampled: bool | None = None


class HomeworkSubmissionCreate(BaseModel):
    attachment_ids: list[UUID] = Field(min_length=1, max_length=10)
    note: str = Field(default="", max_length=2000)
    upload_to_knowledge: bool = Field(default=False, description="本次勾选后，将附件归档到作业班级绑定的知识库")


class HomeworkReview(BaseModel):
    comment: str = Field(min_length=1, max_length=2000)
    score_level_code: str | None = Field(default=None, max_length=32)


class HomeworkSample(BaseModel):
    is_sampled: bool = True


class HomeworkPolicyCreate(BaseModel):
    correction_hours: int = Field(default=48, ge=1, le=720)


class HomeworkReturn(BaseModel):
    reason: str = Field(min_length=1, max_length=2000)
    deadline_at: datetime | None = None

    @field_validator("reason")
    @classmethod
    def nonempty_reason(cls, value):
        if not value.strip():
            raise ValueError("请填写退回原因")
        return value.strip()


class HomeworkStatisticsQuery(PageParams):
    group_by: Literal["task", "class", "course"] = "task"
    class_id: UUID | None = None
    course_id: UUID | None = None
