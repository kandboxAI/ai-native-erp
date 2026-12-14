from datetime import datetime
from decimal import Decimal
from typing import Annotated
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator, model_validator
from app.db.pagination import PageParams
from app.framework.datetime_local import parse_datetime_input


class WorkLogBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    teacher_id: UUID
    punched_at: datetime
    location: str | None = Field(default=None, max_length=255)
    description: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=5000)]
    photo_ids: list[UUID] = Field(default_factory=list, max_length=6)
    expected_updated_at: datetime | None = None

    @field_validator("punched_at", "expected_updated_at", mode="before")
    @classmethod
    def timezone(cls, value):
        return parse_datetime_input(value) if value is not None else None

    @field_validator("photo_ids")
    @classmethod
    def unique_photos(cls, value):
        if len(set(value)) != len(value):
            raise ValueError("照片不能重复")
        return value


class WorkLogQuery(PageParams):
    teacher_id: UUID


class SettlementBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    month: str = Field(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")
    base_per_student: Decimal = Field(default=Decimal("800.00"), ge=0, le=1000000, max_digits=18, decimal_places=2)
    reduction_factor: Decimal = Field(default=Decimal("0.2000"), ge=0, le=100, max_digits=8, decimal_places=4)
    adjustment_amount: Decimal = Field(default=Decimal("0.00"), ge=-1000000000, le=1000000000, decimal_places=2)
    remark: str | None = Field(default=None, max_length=2000)
    expected_updated_at: datetime | None = None

    @model_validator(mode="after")
    def adjustment_reason(self):
        if self.adjustment_amount and not (self.remark or "").strip():
            raise ValueError("填写人工调整额时，请填写核算说明")
        if not 1900 <= int(self.month[:4]) <= 9998:
            raise ValueError("核算月份应在 1900 至 9998 年之间")
        return self


class SettlementSubmit(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_updated_at: datetime


class SettlementExportQuery(BaseModel):
    model_config = ConfigDict(extra="forbid")
    month: str = Field(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")

    @field_validator("month")
    @classmethod
    def valid_year(cls, value):
        if not 1900 <= int(value[:4]) <= 9998:
            raise ValueError("核算月份应在1900至9998年之间")
        return value
