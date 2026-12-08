"""任课教师教学常规月度考核的录入与评分契约。"""

from datetime import date
from decimal import Decimal
from uuid import UUID
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

Score2 = Annotated[Decimal, Field(ge=0, le=2, decimal_places=2)]
Score3 = Annotated[Decimal, Field(ge=0, le=3, decimal_places=2)]
Score5 = Annotated[Decimal, Field(ge=0, le=5, decimal_places=2)]
Score10 = Annotated[Decimal, Field(ge=0, le=10, decimal_places=2)]
Count = Annotated[int, Field(ge=0, le=10000)]


class AssessmentScores(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ethics_score: Score5
    moral_education_score: Score5
    attendance_score: Score10
    planning_score: Score2
    preparation_score: Score5
    classroom_score: Score10
    assignment_score: Score5
    research_score: Score3
    feedback_score: Score10

    @property
    def total(self) -> Decimal:
        return sum(self.model_dump().values(), Decimal(0))


class AssessmentListQuery(BaseModel):
    evaluation_month: date | None = None
    teacher_id: UUID | None = None
    min_score: Annotated[Decimal, Field(ge=0, le=55)] | None = None
    max_score: Annotated[Decimal, Field(ge=0, le=55)] | None = None
    page: Annotated[int, Field(ge=1)] = 1
    page_size: Annotated[int, Field(ge=1, le=100)] = 20

    @model_validator(mode="after")
    def check_range(self):
        if self.min_score is not None and self.max_score is not None and self.min_score > self.max_score:
            raise ValueError("最低分不能高于最高分")
        return self


class EthicsEvidence(BaseModel):
    violations: Count = 0
    unfinished_assignments: Count = 0
    has_illegal_conduct: bool = False


class PlanningEvidence(BaseModel):
    late_or_unqualified: Count = 0
    missing_over_one_week: Count = 0


class PreparationEvidence(BaseModel):
    required_count: Count | None = None
    completed_count: Count | None = None
    missing_in_class: bool = False
    ghostwritten: bool = False
    poor_quality: bool = False
    progress_violations: Count = 0
    meets_a_requirements: bool = False

    @model_validator(mode="after")
    def check_counts(self):
        if (self.required_count is None) != (self.completed_count is None):
            raise ValueError("请同时填写规定教案数量和完成数量")
        if self.required_count == 0:
            raise ValueError("规定教案数量须大于 0；无适用教案时可由教务直接核分")
        return self


class ResearchEvidence(BaseModel):
    sharing_count: Count = 0
    sharing_points: Annotated[Decimal, Field(ge=0, decimal_places=2)] = Decimal(0)
    demonstration_count: Count = 0
    demonstration_points: Annotated[Decimal, Field(ge=0, decimal_places=2)] = Decimal(0)

    @model_validator(mode="after")
    def check_points(self):
        if not self.sharing_count <= self.sharing_points <= 2 * self.sharing_count:
            raise ValueError("先进经验推广每次须计 1 至 2 分，请核对次数和合计")
        if not Decimal("0.5") * self.demonstration_count <= self.demonstration_points <= self.demonstration_count:
            raise ValueError("示范课或探讨课每节须计 0.5 至 1 分，请核对节数和合计")
        return self


class AssessmentEvidence(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ethics: EthicsEvidence | None = None
    moral_education_violations: Count | None = None
    planning: PlanningEvidence | None = None
    preparation: PreparationEvidence | None = None
    assignment_grade: Literal["A", "B", "C", "D"] | None = None
    research: ResearchEvidence | None = None
    feedback_percentage: Annotated[Decimal, Field(ge=0, le=100, decimal_places=2)] | None = None


class AssessmentPreview(BaseModel):
    model_config = ConfigDict(extra="forbid")

    evaluation_month: date
    evidence: AssessmentEvidence = Field(default_factory=AssessmentEvidence)

    @field_validator("evaluation_month")
    @classmethod
    def month_start(cls, value: date) -> date:
        if value.day != 1:
            raise ValueError("考核月份须使用当月 1 日")
        return value


class AssessmentSave(AssessmentPreview):
    version_no: Annotated[int, Field(ge=0)]
    scores: AssessmentScores
    note: Annotated[str, Field(max_length=1000)] = ""
