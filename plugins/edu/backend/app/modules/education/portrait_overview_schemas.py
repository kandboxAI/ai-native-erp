"""教师画像事实卡片响应白名单；不包含联系方式原文、人员敏感档案或 AI 内容。"""

from datetime import date
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field


class OverviewTeacher(BaseModel):
    id: UUID
    teacher_no: str
    full_name: str


class OverviewProfile(OverviewTeacher):
    department_name: str | None
    hire_date: date | None
    service_years: int | None
    employment_status_name: str | None
    is_active: bool
    title_name: str | None
    education_name: str | None
    teacher_type_name: str | None
    head_teacher_classes: list[str]
    courses: list[str]
    mobile_masked: str | None
    contact_status: Literal["ready", "missing", "restricted"]


class OverviewPeriod(BaseModel):
    term_name: str
    academic_year_no: str
    start_date: date
    end_date: date


class OverviewWeek(BaseModel):
    start_date: date
    end_date: date


class OverviewWorkload(BaseModel):
    status: Literal["ready", "partial", "unavailable"]
    periods: int | None
    previous_periods: int | None
    delta: int | None
    message: str


class OverviewWeekLesson(BaseModel):
    occurrence_key: str
    date: date
    start_time: str | None
    end_time: str | None
    course_name: str
    class_name: str
    room_name: str
    occurrence_code: str


class OverviewClassroom(BaseModel):
    status: Literal["ready", "empty", "hidden", "no_period"]
    average_score: float | None
    record_count: int | None


class OverviewPreparation(BaseModel):
    status: Literal["ready", "empty", "no_period"]
    rate: float | None
    submitted_count: int | None
    expected_count: int | None


class OverviewTraining(BaseModel):
    status: Literal["not_integrated"]
    hours: None
    annual_target: None


class PortraitOverview(BaseModel):
    profile: OverviewProfile
    period: OverviewPeriod | None
    week: OverviewWeek
    workload: OverviewWorkload
    week_lessons: list[OverviewWeekLesson] = Field(default_factory=list)
    classroom: OverviewClassroom
    preparation: OverviewPreparation
    monthly_preparation: OverviewPreparation | None = None
    training: OverviewTraining


class PortraitOverviewResult(BaseModel):
    code: int
    message: str
    data: PortraitOverview


class OverviewTeachers(BaseModel):
    items: list[OverviewTeacher]


class OverviewTeachersResult(BaseModel):
    code: int
    message: str
    data: OverviewTeachers
