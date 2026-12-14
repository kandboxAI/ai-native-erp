"""满意度调查的接口模型（字段名与数据库一致，snake_case）。"""

from __future__ import annotations

import re
from datetime import date, datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator, model_validator

from app.db.pagination import PageParams

SurveyStatus = Literal["draft", "published", "closed", "cancelled"]
IdentityMode = Literal["real_name", "anonymous"]
SatisfactionRating = Literal["very_satisfied", "satisfied", "dissatisfied", "very_dissatisfied"]

RATING_LABELS: dict[str, str] = {
    "very_satisfied": "非常满意",
    "satisfied": "满意",
    "dissatisfied": "不满意",
    "very_dissatisfied": "非常不满意",
}
_MONTH = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")


def month_start(value) -> date | None:
    """接受 YYYY-MM、YYYY-MM-DD 或 date，统一为当月第一天。"""
    if value in (None, ""):
        return None
    if isinstance(value, datetime):
        value = value.date()
    if isinstance(value, date):
        return value.replace(day=1)
    text = str(value).strip()
    if _MONTH.match(text):
        year, month = map(int, text.split("-"))
        return date(year, month, 1)
    return date.fromisoformat(text[:10]).replace(day=1)


class SurveyItemWrite(BaseModel):
    course_id: UUID
    teacher_id: UUID
    sort_no: int = Field(default=0, ge=0, le=9999)


class SurveyCreate(BaseModel):
    month_start_date: date
    class_id: UUID
    deadline_at: datetime
    title: str | None = Field(default=None, max_length=160)
    items: list[SurveyItemWrite] = Field(default_factory=list)

    @field_validator("month_start_date", mode="before")
    @classmethod
    def normalize_month(cls, value):
        try:
            return month_start(value)
        except ValueError as exc:
            raise ValueError("调查月份格式应为 YYYY-MM") from exc

    @field_validator("items")
    @classmethod
    def validate_items(cls, value: list[SurveyItemWrite]):
        keys = [(item.course_id, item.teacher_id) for item in value]
        if len(keys) != len(set(keys)):
            raise ValueError("同一课程与同一教师只能添加一次，请删除重复项")
        return value


class SurveyListQuery(PageParams):
    page_size: int = Field(default=20, ge=1, le=200)
    month_start_date: date | None = None
    class_id: UUID | None = None
    major_id: UUID | None = None
    teacher_id: UUID | None = None
    status_code: SurveyStatus | None = None
    keyword: str | None = Field(default=None, max_length=128)

    @field_validator("month_start_date", mode="before")
    @classmethod
    def normalize_month(cls, value):
        return month_start(value)

    @field_validator("class_id", "major_id", "teacher_id", "status_code", "keyword", mode="before")
    @classmethod
    def empty_to_none(cls, value):
        return None if value == "" else value


class AnswerCreate(BaseModel):
    item_id: UUID
    rating_code: SatisfactionRating
    explanation: str | None = Field(default=None, max_length=1000)

    @model_validator(mode="after")
    def validate_negative_explanation(self):
        if self.rating_code in {"dissatisfied", "very_dissatisfied"} and not (self.explanation or "").strip():
            raise ValueError("选择不满意或非常不满意时必须填写说明")
        return self


class SubmissionCreate(BaseModel):
    identity_mode_code: IdentityMode
    answers: list[AnswerCreate]

    @field_validator("answers")
    @classmethod
    def validate_answers(cls, value: list[AnswerCreate]):
        ids = [item.item_id for item in value]
        if len(ids) != len(set(ids)):
            raise ValueError("同一课程教师不能重复评价")
        return value


__all__ = [
    "AnswerCreate",
    "IdentityMode",
    "RATING_LABELS",
    "SatisfactionRating",
    "SubmissionCreate",
    "SurveyCreate",
    "SurveyItemWrite",
    "SurveyListQuery",
    "SurveyStatus",
    "month_start",
]
