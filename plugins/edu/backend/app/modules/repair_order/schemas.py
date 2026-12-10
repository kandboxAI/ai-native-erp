from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.db.pagination import PageParams
from app.framework.datetime_pydantic import DisplayDatetimeJsonMixin, before_naive_local_datetime

RepairStatus = Literal["pending", "processing", "outsourced", "pending_acceptance", "completed", "cancelled", "rejected", "scrapped"]
ProcessingMode = Literal["internal", "external"]
Urgency = Literal["normal", "urgent", "emergency"]

CATEGORY_OPTIONS = [
    {"value": "teaching", "label": "教学设备"},
    {"value": "office", "label": "办公设备"},
    {"value": "it", "label": "信息化设备"},
    {"value": "utilities", "label": "水电设施"},
    {"value": "furniture", "label": "门窗家具"},
    {"value": "security", "label": "消防安防"},
    {"value": "other", "label": "其他"},
]
URGENCY_OPTIONS = [
    {"value": "normal", "label": "普通"},
    {"value": "urgent", "label": "紧急"},
    {"value": "emergency", "label": "非常紧急"},
]
STATUS_OPTIONS = [
    {"value": "pending", "label": "待受理"},
    {"value": "processing", "label": "处理中"},
    {"value": "outsourced", "label": "外派处理中"},
    {"value": "pending_acceptance", "label": "待验收"},
    {"value": "completed", "label": "已完成"},
    {"value": "cancelled", "label": "已撤销"},
    {"value": "rejected", "label": "已驳回"},
    {"value": "scrapped", "label": "已转报废"},
]


class RepairOrderCreate(BaseModel):
    asset_id: UUID | None = None
    device_name: str = Field(..., min_length=1, max_length=128)
    category_code: str = Field(..., min_length=1, max_length=64)
    asset_no: str | None = Field(default=None, max_length=64)
    campus_name: str | None = Field(default=None, max_length=128)
    building_name: str | None = Field(default=None, max_length=128)
    room_name: str | None = Field(default=None, max_length=128)
    location_detail: str = Field(..., min_length=1, max_length=255)
    fault_description: str = Field(..., min_length=1, max_length=2000)
    urgency_code: Urgency = "normal"
    contact_name: str = Field(..., min_length=1, max_length=128)
    contact_phone: str = Field(..., min_length=5, max_length=32)
    report_image_ids: list[UUID] = Field(
        min_length=1,
        max_length=6,
        description="现场照片：至少 1 张、最多 6 张；须先经文件接口上传",
    )

    @field_validator("category_code")
    @classmethod
    def valid_category(cls, value: str | None) -> str | None:
        if value is not None and value not in {item["value"] for item in CATEGORY_OPTIONS}:
            raise ValueError("无效的设备类别")
        return value

    @field_validator("device_name", "location_detail", "fault_description", "contact_name", "contact_phone", mode="before")
    @classmethod
    def trim_required(cls, value):
        if isinstance(value, str):
            return value.strip()
        return value


class RepairOrderSubmit(RepairOrderCreate):
    """表单输入；资产展示字段、本人联系方式由 Service 补齐后再按完整建单契约校验。"""

    device_name: str | None = Field(default=None, min_length=1, max_length=128)
    category_code: str | None = Field(default=None, min_length=1, max_length=64)
    location_detail: str | None = Field(default=None, min_length=1, max_length=255)
    location_note: str | None = Field(default=None, max_length=120, description="本次故障的位置补充，不修改资产档案")
    contact_name: str | None = Field(default=None, min_length=1, max_length=128)
    contact_phone: str | None = Field(default=None, min_length=5, max_length=32)


class RepairAssetQuery(PageParams):
    page_size: int = Field(default=20, ge=1, le=50)
    keyword: str | None = Field(default=None, max_length=128)


class VersionedBody(BaseModel):
    version_no: int = Field(..., ge=1)


class RepairAcceptBody(VersionedBody):
    handler_name: str = Field(..., min_length=1, max_length=128)
    expected_completed_at: datetime | None = None
    note: str | None = Field(default=None, max_length=500)

    @field_validator("expected_completed_at", mode="before")
    @classmethod
    def coerce_expected_at(cls, value):
        return before_naive_local_datetime(value)


class RepairProgressCreate(VersionedBody):
    note: str = Field(..., min_length=1, max_length=2000)
    expected_completed_at: datetime | None = None
    image_ids: list[UUID] = Field(min_length=1, max_length=6)

    @field_validator("expected_completed_at", mode="before")
    @classmethod
    def coerce_expected_at(cls, value):
        return before_naive_local_datetime(value)


class RepairOutsourceBody(VersionedBody):
    outsource_unit: str = Field(..., min_length=1, max_length=128)
    outsource_person: str = Field(..., min_length=1, max_length=128)
    outsource_phone: str = Field(..., min_length=5, max_length=32)
    outsource_reason: str = Field(..., min_length=1, max_length=1000)
    expected_completed_at: datetime | None = None
    outsource_cost: Decimal | None = Field(default=None, ge=0)

    @field_validator("expected_completed_at", mode="before")
    @classmethod
    def coerce_expected_at(cls, value):
        return before_naive_local_datetime(value)


class RepairSubmitAcceptanceBody(VersionedBody):
    completion_note: str = Field(..., min_length=1, max_length=2000)
    completion_image_ids: list[UUID] = Field(min_length=1, max_length=6)


class RepairDecisionBody(VersionedBody):
    note: str | None = Field(default=None, max_length=1000)


class RepairRejectBody(VersionedBody):
    reason: str = Field(..., min_length=1, max_length=500)


class RepairCancelBody(BaseModel):
    reason: str | None = Field(default=None, max_length=500)


class RepairOrderListQuery(PageParams):
    source_key: str | None = Field(default=None, max_length=64)
    status_code: RepairStatus | None = None
    category_code: str | None = None
    urgency_code: Urgency | None = None
    processing_mode_code: ProcessingMode | None = None
    overdue: bool | None = None


class RepairImageItem(BaseModel):
    """附件（file_attachment）；url 是临时签名下载链接。"""

    id: UUID
    file_name: str
    content_type: str
    file_size: int
    width: int | None = None
    height: int | None = None
    url: str


class RepairProgressItem(DisplayDatetimeJsonMixin):
    __display_datetime_fields__ = ("created_at",)
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    event_type_code: str
    from_status_code: str | None = None
    to_status_code: str | None = None
    note: str
    images: list[RepairImageItem] = Field(default_factory=list)
    operator_user_id: UUID
    operator_name_snapshot: str
    created_at: datetime


class RepairOrderItem(DisplayDatetimeJsonMixin):
    __display_datetime_fields__ = (
        "accepted_at",
        "expected_completed_at",
        "outsourced_at",
        "submitted_for_acceptance_at",
        "completed_at",
        "cancelled_at",
        "rejected_at",
        "created_at",
        "updated_at",
    )
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    org_id: UUID
    order_no: str
    reporter_user_id: UUID
    reporter_name_snapshot: str
    reporter_department_name_snapshot: str | None = None
    device_name: str
    category_code: str
    asset_no: str | None = None
    asset_id: UUID | None = None
    campus_name: str | None = None
    building_name: str | None = None
    room_name: str | None = None
    location_detail: str
    fault_description: str
    urgency_code: str
    contact_name: str
    contact_phone: str
    report_images: list[RepairImageItem] = Field(default_factory=list)
    status_code: str
    processing_mode_code: str
    handler_name: str | None = None
    accepted_by: UUID | None = None
    accepted_at: datetime | None = None
    expected_completed_at: datetime | None = None
    outsource_unit: str | None = None
    outsource_person: str | None = None
    outsource_phone: str | None = None
    outsourced_at: datetime | None = None
    outsource_reason: str | None = None
    outsource_cost: Decimal | None = None
    completion_note: str | None = None
    completion_images: list[RepairImageItem] = Field(default_factory=list)
    submitted_for_acceptance_at: datetime | None = None
    completed_at: datetime | None = None
    cancelled_at: datetime | None = None
    cancel_reason: str | None = None
    rejected_at: datetime | None = None
    reject_reason: str | None = None
    version_no: int
    created_at: datetime
    updated_at: datetime
    overdue: bool = False
    progress: list[RepairProgressItem] = Field(default_factory=list)


class ReporterRepairOrderItem(RepairOrderItem):
    """报修人响应不下发外派联系人及电话。"""

    outsource_person: str | None = Field(default=None, exclude=True)
    outsource_phone: str | None = Field(default=None, exclude=True)

