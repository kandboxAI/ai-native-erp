from datetime import date, datetime
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

from app.db.pagination import PageParams


class LessonPlanTaskQuery(PageParams):
    status_code: str | None = None
    month: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}$")


class LessonPlanTaskCreate(BaseModel):
    month: str = Field(pattern=r"^\d{4}-\d{2}$")
    deadline_at: datetime
    teacher_ids: list[UUID] = Field(default_factory=list, max_length=1000)

    @field_validator("teacher_ids")
    @classmethod
    def unique_teachers(cls, value):
        return list(dict.fromkeys(value))

    def month_date(self) -> date:
        return date.fromisoformat(self.month + "-01")


class LessonPlanTaskUpdate(LessonPlanTaskCreate):
    pass


class LessonPlanRequirementQuery(PageParams):
    teacher_id: UUID | None = None
    status_code: str | None = None


class LessonPlanSubmissionCreate(BaseModel):
    attachment_ids: list[UUID] = Field(min_length=1, max_length=10)
    note: str = Field(default="", max_length=2000)


class LessonPlanReject(BaseModel):
    reason: str = Field(min_length=1, max_length=1000)
