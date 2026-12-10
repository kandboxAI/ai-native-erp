"""考试与成绩的接口模型（字段名与数据库一致，snake_case）。"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator, model_validator

from app.db.pagination import PageParams

ScoreSheetStatus = Literal["draft", "pending_review", "published", "returned", "withdrawn"]


def _empty_to_none(value):
    return None if value == "" else value


def _strip_or_none(value):
    if not isinstance(value, str):
        return value
    return value.strip() or None


class ExamWrite(BaseModel):
    term_id: UUID
    exam_type_code: str = Field(..., min_length=1, max_length=64)
    exam_name: str = Field(..., min_length=1, max_length=128)
    start_date: date | None = None
    end_date: date | None = None
    scope_code: str = Field(default="school", max_length=64)

    @field_validator("exam_name", mode="before")
    @classmethod
    def strip_name(cls, value):
        return value.strip() if isinstance(value, str) else value

    @model_validator(mode="after")
    def validate_dates(self) -> "ExamWrite":
        if self.start_date and self.end_date and self.end_date < self.start_date:
            raise ValueError("结束日期不能早于开始日期")
        return self


class ExamListQuery(BaseModel):
    term_id: UUID | None = None
    exam_type_code: str | None = None

    @field_validator("term_id", "exam_type_code", mode="before")
    @classmethod
    def empty_filter_to_none(cls, value):
        return _empty_to_none(value)


class ScoreSheetListQuery(PageParams):
    keyword: str | None = Field(default=None, max_length=128)
    status_code: ScoreSheetStatus | None = None
    term_id: UUID | None = None
    exam_id: UUID | None = None
    class_id: UUID | None = None
    course_id: UUID | None = None
    exam_type_code: str | None = Field(default=None, max_length=64)

    @field_validator("keyword", "status_code", "term_id", "exam_id", "class_id", "course_id", "exam_type_code", mode="before")
    @classmethod
    def empty_filter_to_none(cls, value):
        return _empty_to_none(value)


class ScoreSheetCreate(BaseModel):
    exam_id: UUID
    offering_id: UUID
    full_score: Decimal = Field(default=Decimal("100"), gt=0, le=1000, decimal_places=1)


class ScoreItemValueWrite(BaseModel):
    """一名学生一项分项的得分。"""

    item_config_id: UUID
    item_value: Decimal | None = Field(default=None, ge=0, decimal_places=1)
    remark: str | None = Field(default=None, max_length=500)


class ScoreItemWrite(BaseModel):
    can_use_in_portrait: bool | None = None
    student_id: UUID
    # 有分项配置时由服务端按占比加权合成，前端不必传；无分项配置时才直接录入总成绩。
    score_value: Decimal | None = Field(default=None, ge=0, decimal_places=1)
    items: list[ScoreItemValueWrite] = Field(default_factory=list, description="各分项得分；仅分项配置生效时使用")
    is_absent: bool = False
    is_makeup: bool = False
    remark: str | None = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def absent_has_no_score(self) -> "ScoreItemWrite":
        if self.is_absent:
            self.score_value = None
            # 缺考时各分项得分一并清空，避免出现「缺考但卷面98 分」的自相矛盾数据
            self.items = [
                ScoreItemValueWrite(item_config_id=item.item_config_id, item_value=None, remark=item.remark)
                for item in self.items
            ]
        return self


class ScoresWrite(BaseModel):
    scores: list[ScoreItemWrite] = Field(default_factory=list)
    reason: str | None = Field(default=None, max_length=1000)

    _strip_reason = field_validator("reason", mode="before")(_strip_or_none)


# ═══════════════════════════════════════════════════════════════════════════
# 分项配置（需求 6：卷面/课堂表现等构成类型与占比，教师可自由设定）
# ═══════════════════════════════════════════════════════════════════════════


class ScoreItemConfigItem(BaseModel):
    item_code: str = Field(..., min_length=1, max_length=64, description="分项类型；字典 edu_score_item_type")
    item_name: str = Field(..., min_length=1, max_length=128, description="分项名称")
    weight_ratio: Decimal = Field(..., gt=0, le=100, decimal_places=2, description="占比（%），同一成绩单合计 100")
    full_score: Decimal = Field(..., gt=0, le=1000, decimal_places=1, description="该分项满分")
    sort_no: int = Field(default=0, ge=0, le=999, description="录入顺序")
    is_required: bool = Field(default=True, description="是否必录")
    remark: str | None = Field(default=None, max_length=500)

    _strip_name = field_validator("item_name", mode="before")(_strip_or_none)
    _strip_remark = field_validator("remark", mode="before")(_strip_or_none)


class ScoreItemConfigWrite(BaseModel):
    """保存本成绩单的完整分项配置，空列表表示直接录入总成绩。"""

    items: list[ScoreItemConfigItem] = Field(max_length=20)

    @model_validator(mode="after")
    def weights_sum_to_100(self) -> "ScoreItemConfigWrite":
        if not self.items:
            # 允许清空（教师改为「不分项，直接录总成绩」）
            return self
        codes = [item.item_code for item in self.items]
        if len(codes) != len(set(codes)):
            raise ValueError("同一成绩单内分项类型不能重复")
        total = sum((Decimal(item.weight_ratio) for item in self.items), Decimal("0"))
        if total != Decimal("100"):
            raise ValueError(f"各分项占比合计必须为 100，当前为 {total.normalize()}")
        return self


class ScoreCorrection(BaseModel):
    can_use_in_portrait: bool | None = None
    """发布后修改单个成绩：必须填写原因，写入成绩修改历史。"""

    score_id: UUID
    score_value: Decimal | None = Field(default=None, ge=0, decimal_places=1)
    items: list[ScoreItemValueWrite] = Field(default_factory=list, description="分项得分；改动会重算总成绩")
    is_absent: bool = False
    reason: str = Field(..., min_length=2, max_length=1000)

    @model_validator(mode="after")
    def absent_clears_score(self) -> "ScoreCorrection":
        if self.is_absent:
            self.score_value = None
            self.items = [
                ScoreItemValueWrite(item_config_id=item.item_config_id, item_value=None, remark=item.remark)
                for item in self.items
            ]
        return self

    _strip_reason = field_validator("reason", mode="before")(lambda value: value.strip() if isinstance(value, str) else value)


class ScoreSheetReview(BaseModel):
    reason: str | None = Field(default=None, max_length=1000)

    _strip_reason = field_validator("reason", mode="before")(_strip_or_none)


class ScoreLevelRuleItem(BaseModel):
    level_code: str = Field(..., min_length=1, max_length=64)
    level_label: str | None = Field(default=None, max_length=128)
    min_score: Decimal = Field(..., ge=0, le=100, decimal_places=1)
    max_score: Decimal = Field(..., ge=0, le=100, decimal_places=1)


class ScoreLevelRulesWrite(BaseModel):
    rules: list[ScoreLevelRuleItem] = Field(..., min_length=1, max_length=20)
    valid_from: date | None = None

    @model_validator(mode="after")
    def validate_codes(self) -> "ScoreLevelRulesWrite":
        codes = [item.level_code for item in self.rules]
        if len(codes) != len(set(codes)):
            raise ValueError("等级不能重复")
        return self


__all__ = [
    "ExamListQuery",
    "ExamWrite",
    "ScoreCorrection",
    "ScoreItemConfigItem",
    "ScoreItemConfigWrite",
    "ScoreItemValueWrite",
    "ScoreItemWrite",
    "ScoreLevelRuleItem",
    "ScoreLevelRulesWrite",
    "ScoreSheetCreate",
    "ScoreSheetListQuery",
    "ScoreSheetReview",
    "ScoreSheetStatus",
    "ScoresWrite",
]
