from datetime import date
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class BatchEnrollmentBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    application_ids: list[UUID] = Field(min_length=1, max_length=200)
    enrollment_date: date


class BatchEnrollmentConfirm(BatchEnrollmentBody):
    preview_key: str = Field(pattern=r"^[0-9a-f]{64}$")


class EnrollmentItemResult(BaseModel):
    application_id: UUID
    student_id: UUID
    student_no: str
    class_id: UUID
    offer_id: UUID
    bed_id: UUID | None = None
    guardian_id: UUID | None = None


class BatchEnrollmentResult(BaseModel):
    count: int
    items: list[EnrollmentItemResult]
