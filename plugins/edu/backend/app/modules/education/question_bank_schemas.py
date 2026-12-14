from decimal import Decimal
from typing import Literal
from uuid import UUID
from pydantic import BaseModel, Field, field_validator
from app.framework.db.pagination import PageParams

QuestionType = Literal["single", "multiple", "judge", "fill", "short", "comprehensive"]
QuestionDifficulty = Literal["easy", "medium", "hard"]
QuestionStatus = Literal["draft", "pending", "approved", "rejected", "disabled"]

class CourseChapterWrite(BaseModel):
    chapter_no: str = Field(..., min_length=1, max_length=64)
    chapter_name: str = Field(..., min_length=1, max_length=128)
    sort_no: int = Field(default=0, ge=0, le=9999)
    is_active: bool = True
    @field_validator("chapter_no", "chapter_name", mode="before")
    @classmethod
    def strip_text(cls, value):
        return value.strip() if isinstance(value, str) else value

class QuestionWrite(BaseModel):
    course_id: UUID
    chapter_id: UUID | None = None
    question_type_code: QuestionType
    stem: str = Field(..., min_length=1, max_length=20000)
    options: list[str] = Field(default_factory=list, max_length=20)
    answer: list[str] = Field(default_factory=list, max_length=20)
    analysis: str | None = Field(default=None, max_length=20000)
    default_score: Decimal = Field(default=Decimal("0"), ge=0, le=9999)
    difficulty_code: QuestionDifficulty
    knowledge_point: str | None = Field(default=None, max_length=255)
    tags: list[str] = Field(default_factory=list, max_length=30)
    @field_validator("stem", mode="before")
    @classmethod
    def strip_stem(cls, value):
        return value.strip() if isinstance(value, str) else value
    @field_validator("analysis", "knowledge_point", mode="before")
    @classmethod
    def strip_optional(cls, value):
        return value.strip() or None if isinstance(value, str) else value
    @field_validator("options", "answer", "tags")
    @classmethod
    def clean_list(cls, values):
        return list(dict.fromkeys(item.strip() for item in values if item.strip()))

class QuestionListQuery(PageParams):
    page_size: int = Field(default=20, ge=1, le=100)
    keyword: str | None = Field(default=None, max_length=128)
    course_id: UUID | None = None
    chapter_id: UUID | None = None
    question_type_code: QuestionType | None = None
    difficulty_code: QuestionDifficulty | None = None
    status_code: QuestionStatus | None = None
    reviewed: bool = False
    mine: bool = False

class QuestionReview(BaseModel):
    approved: bool
    comment: str | None = Field(default=None, max_length=1000)
    @field_validator("comment", mode="before")
    @classmethod
    def strip_comment(cls, value):
        return value.strip() or None if isinstance(value, str) else value
