from __future__ import annotations

import re
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

from app.db.pagination import PageParams


class LedgerMonthQuery(BaseModel):
    month: str = Field(..., description="月份，格式 YYYY-MM")
    warehouse_id: UUID | None = None
    fluctuation_threshold: Decimal = Field(default=Decimal("0.30"), ge=Decimal("0.05"), le=Decimal("2"))

    @field_validator("month")
    @classmethod
    def validate_month(cls, value: str) -> str:
        if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", value):
            raise ValueError("月份格式应为 YYYY-MM")
        return value


class LedgerListQuery(PageParams):
    month: str = Field(..., description="月份，格式 YYYY-MM")
    warehouse_id: UUID | None = None
    document_status: Literal["complete", "pending"] | None = None

    @field_validator("month")
    @classmethod
    def validate_month(cls, value: str) -> str:
        if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", value):
            raise ValueError("月份格式应为 YYYY-MM")
        return value


class LedgerDocumentWrite(BaseModel):
    invoice_file_ids: list[UUID] = Field(default_factory=list, max_length=6)
    quality_certificate_file_ids: list[UUID] = Field(default_factory=list, max_length=6)
    quarantine_certificate_file_ids: list[UUID] = Field(default_factory=list, max_length=6)
