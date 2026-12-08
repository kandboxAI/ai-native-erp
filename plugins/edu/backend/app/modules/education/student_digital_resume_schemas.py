"""学生数字简历接口载荷。"""

from datetime import date
from typing import Literal
from urllib.parse import urlsplit
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


EvidenceType = Literal["project", "growth"]
ReviewDecision = Literal["approve", "return", "reject"]
ResumePurpose = Literal["resume", "application"]
ResumeSourceType = Literal[
    "project", "growth", "student_work", "homework", "certificate",
    "honor", "skill", "campus_role", "internship",
]


class EvidenceCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    evidence_type_code: EvidenceType
    title: str = Field(min_length=1, max_length=160)
    summary: str = Field(min_length=1, max_length=5000)
    contribution: str = Field(min_length=1, max_length=3000)
    result: str | None = Field(default=None, max_length=3000)
    activity_start_date: date
    activity_end_date: date
    participants: list[str] = Field(min_length=1, max_length=20)
    capability_tags: list[str] = Field(min_length=1, max_length=20)
    ai_used: bool = False
    ai_usage_summary: str | None = Field(default=None, max_length=1000)
    ai_session_ref: str | None = Field(default=None, max_length=128, pattern=r"^[A-Za-z0-9._:-]+$")
    attachment_ids: list[UUID] = Field(default_factory=list, max_length=10)
    evidence_links: list[str] = Field(default_factory=list, max_length=10)

    @field_validator("title", "summary", "contribution")
    @classmethod
    def trim_required_text(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("此项不能为空")
        return value

    @field_validator("participants", "capability_tags")
    @classmethod
    def trim_required_items(cls, values: list[str]) -> list[str]:
        normalized = list(dict.fromkeys(value.strip() for value in values if value.strip()))
        if not normalized:
            raise ValueError("该项至少填写一项有效内容")
        return normalized

    @model_validator(mode="after")
    def validate_activity_period(self):
        if self.activity_end_date < self.activity_start_date:
            raise ValueError("结束日期不能早于开始日期")
        return self

    @field_validator("evidence_links")
    @classmethod
    def validate_evidence_links(cls, values: list[str]) -> list[str]:
        return [_validate_evidence_link(value) for value in values]


class EvidenceUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    evidence_type_code: EvidenceType | None = None
    title: str | None = Field(default=None, min_length=1, max_length=160)
    summary: str | None = Field(default=None, min_length=1, max_length=5000)
    contribution: str | None = Field(default=None, min_length=1, max_length=3000)
    result: str | None = Field(default=None, max_length=3000)
    activity_start_date: date | None = None
    activity_end_date: date | None = None
    participants: list[str] | None = Field(default=None, min_length=1, max_length=20)
    capability_tags: list[str] | None = Field(default=None, min_length=1, max_length=20)
    ai_used: bool | None = None
    ai_usage_summary: str | None = Field(default=None, max_length=1000)
    attachment_ids: list[UUID] | None = Field(default=None, max_length=10)
    evidence_links: list[str] | None = Field(default=None, max_length=10)

    @field_validator("title", "summary", "contribution")
    @classmethod
    def trim_optional_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if not value:
            raise ValueError("此项不能为空")
        return value

    @field_validator("participants", "capability_tags")
    @classmethod
    def trim_optional_items(cls, values: list[str] | None) -> list[str] | None:
        if values is None:
            return None
        normalized = list(dict.fromkeys(value.strip() for value in values if value.strip()))
        if not normalized:
            raise ValueError("该项至少填写一项有效内容")
        return normalized

    @model_validator(mode="after")
    def validate_activity_period(self):
        if (
            self.activity_start_date
            and self.activity_end_date
            and self.activity_end_date < self.activity_start_date
        ):
            raise ValueError("结束日期不能早于开始日期")
        return self

    @field_validator("evidence_links")
    @classmethod
    def validate_evidence_links(cls, values: list[str] | None) -> list[str] | None:
        if values is None:
            return None
        return [_validate_evidence_link(value) for value in values]


def _validate_evidence_link(value: str) -> str:
    value = value.strip()
    parsed = urlsplit(value)
    if parsed.scheme and parsed.netloc:
        try:
            parsed.port
        except ValueError as error:
            raise ValueError("佐证链接必须是有效的 HTTP 或 HTTPS 地址") from error
    if (
        len(value) > 2048
        or any(character.isspace() for character in value)
        or "\\" in value
        or parsed.scheme.lower() not in {"http", "https"}
        or not parsed.hostname
        or parsed.username is not None
        or parsed.password is not None
    ):
        raise ValueError("佐证链接必须是有效的 HTTP 或 HTTPS 地址")
    return value


class EvidenceReview(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: ReviewDecision
    feedback: str = Field(default="", max_length=1000)

    @model_validator(mode="after")
    def require_feedback_for_negative_decisions(self):
        if self.decision != "approve" and not self.feedback.strip():
            raise ValueError("退回或不通过时必须填写核验意见")
        return self


class ResumeConsentUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_type_code: ResumeSourceType
    source_id: UUID
    purpose_code: ResumePurpose = "resume"
    is_granted: bool


class ResumeGenerationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    destination_code: Literal[
        "academic_transfer",
        "vocational_admission",
        "manufacturing",
        "new_media",
        "entrepreneurship",
    ]
    target_position: str = Field(min_length=1, max_length=160)
    job_description: str = Field(default="", max_length=5000)

    @field_validator("target_position")
    @classmethod
    def trim_target_position(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("请填写目标专业或岗位")
        return value

    @field_validator("job_description")
    @classmethod
    def trim_job_description(cls, value: str) -> str:
        return value.strip()


class VideoResumeGenerationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    destination_code: Literal[
        "academic_transfer",
        "vocational_admission",
        "manufacturing",
        "new_media",
        "entrepreneurship",
    ]
    target_position: str = Field(default="", max_length=160)

    @field_validator("target_position")
    @classmethod
    def trim_target_position(cls, value: str) -> str:
        return value.strip()


class ArchivePreviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    session_id: UUID


class DesktopArchiveSettingRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    session_ref: str = Field(min_length=1, max_length=128, pattern=r"^[A-Za-z0-9._:-]+$")
    enabled: bool | None = None


class DesktopArchiveContextTurn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: str = Field(min_length=1, max_length=2000)
    answer: str = Field(min_length=1, max_length=2000)


class DesktopArchiveRunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    session_ref: str = Field(min_length=1, max_length=128, pattern=r"^[A-Za-z0-9._:-]+$")
    turn_ref: str = Field(min_length=1, max_length=128, pattern=r"^[A-Za-z0-9._:-]+$")
    question: str = Field(min_length=1, max_length=5000)
    answer: str = Field(max_length=5000)
    context: list[DesktopArchiveContextTurn] = Field(default_factory=list, max_length=7)
