from datetime import date
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

from app.db.pagination import PageParams

CATEGORY_OPTIONS = [
    {"value": "teaching", "label": "教学设备"},
    {"value": "office", "label": "办公设备"},
    {"value": "it", "label": "信息化设备"},
    {"value": "utilities", "label": "水电设施"},
    {"value": "furniture", "label": "门窗家具"},
    {"value": "security", "label": "消防安防"},
    {"value": "other", "label": "其他"},
]
STATUS_OPTIONS = [{"value": "pending_disposal", "label": "待处置"}, {"value": "disposed", "label": "已处置"}, {"value": "voided", "label": "已作废"}]
METHOD_OPTIONS = [{"value": "recycle", "label": "回收"}, {"value": "destroy", "label": "销毁"}, {"value": "transfer", "label": "移交"}, {"value": "other", "label": "其他"}]


class DisposalBase(BaseModel):
    device_name: str = Field(min_length=1, max_length=128)
    category_code: str = Field(max_length=64)
    asset_no: str | None = Field(default=None, max_length=64)
    brand_model: str | None = Field(default=None, max_length=128)
    department_name: str | None = Field(default=None, max_length=128)
    location_detail: str = Field(min_length=1, max_length=255)
    disposal_reason: str = Field(min_length=1, max_length=2000)
    assessment_note: str | None = Field(default=None, max_length=2000)
    remark: str | None = Field(default=None, max_length=2000)

    @field_validator("category_code")
    @classmethod
    def category_exists(cls, value):
        if value not in {item["value"] for item in CATEGORY_OPTIONS}:
            raise ValueError("无效的设备类别")
        return value


class DisposalCreate(DisposalBase):
    asset_id: UUID | None = None
    receiver_user_id: UUID
    image_ids: list[UUID] = Field(min_length=1, max_length=6)


class RepairToDisposal(BaseModel):
    version_no: int = Field(ge=1)
    receiver_user_id: UUID
    brand_model: str | None = Field(default=None, max_length=128)
    disposal_reason: str = Field(min_length=1, max_length=2000)
    assessment_note: str | None = Field(default=None, max_length=2000)
    remark: str | None = Field(default=None, max_length=2000)
    image_ids: list[UUID] = Field(min_length=1, max_length=6)


class DisposalUpdate(DisposalBase):
    expected_version: int = Field(ge=1)


class DisposalComplete(BaseModel):
    expected_version: int = Field(ge=1)
    disposal_method_code: Literal["recycle", "destroy", "transfer", "other"]
    disposal_date: date
    handler_user_id: UUID
    receiver_user_id: UUID | None = Field(default=None, description="旧记录未接收时补办后勤接收")
    disposal_note: str = Field(min_length=1, max_length=2000)
    image_ids: list[UUID] = Field(min_length=1, max_length=6)

    @field_validator("disposal_note", mode="before")
    @classmethod
    def trim_note(cls, value):
        return value.strip() if isinstance(value, str) else value


class DisposalVoid(BaseModel):
    expected_version: int = Field(ge=1)
    reason: str = Field(min_length=1, max_length=500)


class DisposalQuery(PageParams):
    status_code: str | None = None
    category_code: str | None = None
    keyword: str | None = Field(default=None, max_length=128)
    created_date_start: date | None = None
    created_date_end: date | None = None
