"""学生离校资产核查请求协议。"""

from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, model_validator

from app.db.pagination import PageParams


class ExitAssetCheckQuery(PageParams):
    org_id: UUID | None = None
    keyword: str | None = Field(default=None, max_length=128)
    status_code: str | None = None
    student_id: UUID | None = None
    has_dormitory_assignment: bool | None = None


class ExitAssetCheckLineInput(BaseModel):
    id: UUID | None = None
    source_code: Literal["template", "inventory_lend", "manual", "dorm_shared"]
    source_id: UUID | None = None
    category_code: str = Field(min_length=1, max_length=64)
    item_name_snapshot: str = Field(min_length=1, max_length=200)
    item_no_snapshot: str | None = Field(default=None, max_length=64)
    specification_snapshot: str | None = Field(default=None, max_length=255)
    quantity: Decimal = Field(default=Decimal("1"), gt=0)
    unit_name_snapshot: str = Field(default="件", min_length=1, max_length=32)
    result_code: Literal["pending", "returned", "normal", "damaged", "missing", "waived"] = "pending"
    is_blocking: bool = False
    note: str | None = Field(default=None, max_length=1000)

    @model_validator(mode="after")
    def validate_source(self):
        if self.source_code == "inventory_lend" and self.source_id is None:
            raise ValueError("库存借用核查项必须关联借出明细")
        if self.source_code != "inventory_lend" and self.source_id is not None:
            raise ValueError("只有库存借用核查项可以提交来源记录")
        return self


class ExitAssetCheckInspection(BaseModel):
    expected_version: int = Field(ge=1)
    result_code: Literal["passed", "passed_with_record", "rectification_required"]
    inspection_note: str | None = Field(default=None, max_length=2000)
    lines: list[ExitAssetCheckLineInput] = Field(min_length=1, max_length=200)
    photo_ids: list[UUID] = Field(default_factory=list, max_length=6)
