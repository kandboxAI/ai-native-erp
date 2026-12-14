from datetime import date
from typing import Literal

from pydantic import BaseModel, Field

from app.db.pagination import PageParams


class EmploymentQuery(PageParams):
    # 名单页在客户端做筛选/分组/统计，需要一次性取到整届名单，故放宽上限（全局默认仍是 100）
    page_size: int = Field(default=50, ge=1, le=500)
    keyword: str | None = Field(default=None, max_length=128)
    cohort: int | None = None
    major: str | None = Field(default=None, max_length=128)
    destination_type: str | None = None
    material_status: str | None = None
    class_id: str | None = None


class EmploymentUpsert(BaseModel):
    student_id: str
    cohort: int | None = None
    phone: str | None = Field(default=None, max_length=32)
    destination_type_code: str = Field(max_length=32)
    employer_or_school: str | None = Field(default=None, max_length=255)
    position_major: str | None = Field(default=None, max_length=128)
    industry: str | None = Field(default=None, max_length=64)
    region: str | None = Field(default=None, max_length=64)
    organization_type: str | None = Field(default=None, max_length=64)
    monthly_salary: float | None = None


class EmploymentReview(BaseModel):
    material_status_code: str = Field(pattern="^(approved|rejected)$")
    review_note: str | None = Field(default=None, max_length=500)


class FollowupCreate(BaseModel):
    student_id: str
    cohort: int | None = None
    followup_type_code: str = Field(max_length=32)
    method: str | None = Field(default=None, max_length=64)
    contact: str | None = Field(default=None, max_length=64)
    planned_at: date | None = None
    completed_at: date | None = None
    result: str | None = Field(default=None, max_length=500)
    issue: str | None = Field(default=None, max_length=500)
    rectification: str | None = Field(default=None, max_length=500)
    deadline: date | None = None
    status_code: str = "pending_visit"
    owner: str | None = Field(default=None, max_length=128)


class FollowupPatch(BaseModel):
    status_code: str | None = None
    return_reason: str | None = Field(default=None, max_length=500)
    result: str | None = Field(default=None, max_length=500)
    issue: str | None = Field(default=None, max_length=500)
    rectification: str | None = Field(default=None, max_length=500)
    deadline: date | None = None
    completed_at: date | None = None
    owner: str | None = Field(default=None, max_length=128)


class ExportCreate(BaseModel):
    scope: str | None = Field(default=None, max_length=128)
    cohort: int | None = None
    major: str | None = Field(default=None, max_length=128)
    class_id: str | None = None
    material_status: Literal["none", "submitted", "approved", "rejected"] | None = None
