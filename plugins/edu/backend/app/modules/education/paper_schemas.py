from typing import Any, Literal
from uuid import UUID
from pydantic import BaseModel, Field, model_validator


class BlueprintRule(BaseModel):
    type: str
    count: int = Field(ge=0, le=100)
    score: float = Field(gt=0, le=100)


class PaperGenerateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    course_id: UUID
    exam_type: str = Field(default="期末考试", max_length=64)
    target_major: str = Field(default="", max_length=128)
    target_classes: list[str] = Field(default_factory=list)
    duration: int = Field(default=120, ge=1, le=600)
    total_score: float = Field(gt=0, le=1000)
    paper_count: int = Field(default=1, ge=1, le=10)
    chapter_ids: list[UUID] = Field(default_factory=list)
    difficulty_ratio: dict[str, int] = Field(default_factory=dict)
    exclude_recent_count: int = Field(default=0, ge=0, le=20)
    min_author_count: int = Field(default=1, ge=1, le=100)
    similarity_threshold: int = Field(default=90, ge=0, le=100)
    blueprint: list[BlueprintRule]

    @model_validator(mode="after")
    def score_matches(self):
        score = sum(item.count * item.score for item in self.blueprint)
        if abs(score - self.total_score) > 0.001:
            raise ValueError(f"题型蓝图合计 {score:g} 分，与试卷总分不一致")
        return self


class PaperStatusWrite(BaseModel):
    status: Literal["sealed", "delivered", "voided"]


class PaperLogWrite(BaseModel):
    action: Literal["preview_paper", "preview_answer", "download_paper", "download_answer", "print_paper", "print_answer"]
    paper_version: str | None = None
    detail: str | None = Field(default=None, max_length=1000)

