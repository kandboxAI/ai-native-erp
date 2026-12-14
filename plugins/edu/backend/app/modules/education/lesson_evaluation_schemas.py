"""听评课的接口模型（字段名与数据库一致，snake_case）。"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator, model_validator

from app.db.pagination import PageParams

LessonEvaluationTaskStatus = Literal["draft", "pending_evaluation", "evaluating", "pending_review", "approved", "returned", "voided"]
LessonEvaluationAssignmentStatus = Literal["pending_evaluation", "evaluating", "pending_review", "approved", "returned", "voided"]


def _strip_or_none(value):
    if not isinstance(value, str):
        return value
    return value.strip() or None


class LessonEvaluationScoreItem(BaseModel):
    key: str = Field(..., min_length=1, max_length=64)
    label: str = Field(..., min_length=1, max_length=128)
    max_score: Decimal = Field(..., gt=0, le=100, decimal_places=1)
    description: str | None = Field(default=None, max_length=500)


class LessonEvaluationDimension(BaseModel):
    key: str = Field(..., min_length=1, max_length=64)
    label: str = Field(..., min_length=1, max_length=128)
    weight: Decimal = Field(..., gt=0, le=100, decimal_places=1)
    items: list[LessonEvaluationScoreItem] = Field(..., min_length=1, max_length=30)

    @model_validator(mode="after")
    def validate_item_total(self) -> "LessonEvaluationDimension":
        total = sum((item.max_score for item in self.items), Decimal("0"))
        if total != self.weight:
            raise ValueError(f"{self.label}评分项满分合计必须等于维度权重")
        if len({item.key for item in self.items}) != len(self.items):
            raise ValueError(f"{self.label}评分项编码不能重复")
        return self


class LessonEvaluationTemplateWrite(BaseModel):
    template_name: str = Field(..., min_length=2, max_length=128)
    description: str | None = Field(default=None, max_length=500)
    dimension_config: list[LessonEvaluationDimension] = Field(..., min_length=1, max_length=20)
    is_active: bool = True

    @field_validator("template_name", "description", mode="before")
    @classmethod
    def strip_text(cls, value):
        return value.strip() if isinstance(value, str) else value

    @model_validator(mode="after")
    def validate_template_total(self) -> "LessonEvaluationTemplateWrite":
        if len({dimension.key for dimension in self.dimension_config}) != len(self.dimension_config):
            raise ValueError("评分维度编码不能重复")
        item_keys = [item.key for dimension in self.dimension_config for item in dimension.items]
        if len(item_keys) != len(set(item_keys)):
            raise ValueError("评分项编码在整个模板中不能重复")
        total = sum((dimension.weight for dimension in self.dimension_config), Decimal("0"))
        if total != Decimal("100"):
            raise ValueError("评分维度权重合计必须为100")
        return self

    def dimension_json(self) -> list[dict]:
        return [
            {
                "key": dimension.key,
                "label": dimension.label,
                "weight": float(dimension.weight),
                "items": [
                    {"key": item.key, "label": item.label, "max_score": float(item.max_score), "description": item.description}
                    for item in dimension.items
                ],
            }
            for dimension in self.dimension_config
        ]


class LessonEvaluationTemplateListQuery(BaseModel):
    keyword: str | None = Field(default=None, max_length=128)
    is_active: bool | None = None


class LessonEvaluationTaskCreate(BaseModel):
    org_id: UUID | None = None
    evaluation_type_code: str = Field(..., min_length=1, max_length=64)
    schedule_entry_id: UUID
    scheduled_date: date
    teacher_id: UUID
    template_id: UUID
    evaluator_user_ids: list[UUID] = Field(..., min_length=1, max_length=30)
    deadline_at: datetime
    remark: str | None = Field(default=None, max_length=500)
    save_as_draft: bool = False

    _strip_remark = field_validator("remark", mode="before")(_strip_or_none)

    @field_validator("evaluator_user_ids")
    @classmethod
    def unique_evaluators(cls, values: list[UUID]) -> list[UUID]:
        if len(set(values)) != len(values):
            raise ValueError("评课人不能重复")
        return values


class LessonEvaluationTaskListQuery(PageParams):
    page_size: int = Field(default=20, ge=1, le=100)
    keyword: str | None = Field(default=None, max_length=128)
    evaluation_type_code: str | None = None
    status_code: LessonEvaluationTaskStatus | None = None
    teacher_id: UUID | None = None
    mine: Literal["all", "assigned", "taught"] = "all"

    @field_validator("keyword", "evaluation_type_code", "status_code", "teacher_id", mode="before")
    @classmethod
    def empty_to_none(cls, value):
        return None if value == "" else value


class LessonEvaluationScoreWrite(BaseModel):
    scores: dict[str, Decimal] = Field(default_factory=dict)
    highlights: str | None = Field(default=None, max_length=3000)
    issues: str | None = Field(default=None, max_length=3000)
    suggestions: str | None = Field(default=None, max_length=3000)

    _strip = field_validator("highlights", "issues", "suggestions", mode="before")(_strip_or_none)


class LessonEvaluationReview(BaseModel):
    approved: bool
    note: str | None = Field(default=None, max_length=1000)

    _strip = field_validator("note", mode="before")(_strip_or_none)


class LessonEvaluationVoid(BaseModel):
    reason: str = Field(..., min_length=2, max_length=1000)

    @field_validator("reason", mode="before")
    @classmethod
    def strip_reason(cls, value):
        return value.strip() if isinstance(value, str) else value


__all__ = [
    "LessonEvaluationAssignmentStatus",
    "LessonEvaluationDimension",
    "LessonEvaluationReview",
    "LessonEvaluationScoreItem",
    "LessonEvaluationScoreWrite",
    "LessonEvaluationTaskCreate",
    "LessonEvaluationTaskListQuery",
    "LessonEvaluationTaskStatus",
    "LessonEvaluationTemplateListQuery",
    "LessonEvaluationTemplateWrite",
    "LessonEvaluationVoid",
]
