from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, Field, StringConstraints, field_serializer, field_validator, model_validator

from app.framework.datetime_local import format_display_datetime, to_local_datetime

InsuranceType = Literal["student", "family", "campus"]
INSURANCE_TYPES = {"student": "学平险", "family": "家责险", "campus": "校责险"}
INSURANCE_FLAGS = {key: f"insurance_{key}" for key in INSURANCE_TYPES}


class PolicyInput(BaseModel):
    org_id: UUID
    insurer_name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]
    policy_no: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
    type_codes: set[InsuranceType] = Field(min_length=1)
    effective_at: datetime
    expiry_at: datetime
    remark: str | None = Field(default=None, max_length=500)
    attachment_ids: list[UUID] = Field(default_factory=list, max_length=1)

    @field_validator("effective_at", "expiry_at")
    @classmethod
    def normalize_moment(cls, value: datetime) -> datetime:
        return to_local_datetime(value).replace(second=0, microsecond=0)

    @model_validator(mode="after")
    def validate_period(self):
        if self.expiry_at < self.effective_at:
            raise ValueError("保障截止时间不能早于生效时间")
        return self


class PolicyParseResult(BaseModel):
    insurer_name: str | None = None
    policy_no: str | None = None
    effective_at: datetime | None = None
    expiry_at: datetime | None = None

    @field_serializer("effective_at", "expiry_at", when_used="json")
    def serialize_moment(self, value: datetime | None) -> str | None:
        return format_display_datetime(value)


class InsurancePurchaseNoticeInput(BaseModel):
    class_ids: set[UUID] = Field(min_length=1)
    insurance_year: int = Field(ge=2000, le=2200)
    insurance_type_code: InsuranceType
    closes_at: datetime
    purchase_instructions: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]


class InsuranceWaiverInput(BaseModel):
    statement_key: Annotated[str, StringConstraints(min_length=1, max_length=50)]


class PolicyImportInput(BaseModel):
    insurance_year: int = Field(ge=2000, le=2200)
    type_codes: set[InsuranceType] = Field(min_length=1)
