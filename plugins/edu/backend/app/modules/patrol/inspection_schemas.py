"""管理端统一巡查查询契约；不改变小程序既有接口。"""
from datetime import date
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator


class InspectionQuery(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=20, ge=1, le=200)
    keyword: str | None = Field(default=None, max_length=128)
    inspector_name: str | None = Field(default=None, max_length=128)
    inspection_kind: Literal["ordinary", "daily", "weekly", "monthly"] | None = None
    location_id: UUID | None = None
    elevator_id: UUID | None = None
    result_code: Literal["normal", "abnormal", "pending"] | None = None
    status_code: Literal["recorded", "incomplete", "voided"] | None = None
    date_from: date | None = None
    date_to: date | None = None

    @model_validator(mode="after")
    def date_range(self):
        if self.date_from and self.date_to and self.date_to < self.date_from:
            raise ValueError("结束日期不能早于开始日期")
        return self
