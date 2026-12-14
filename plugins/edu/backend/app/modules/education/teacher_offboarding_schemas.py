from datetime import date
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.db.pagination import PageParams


class OffboardingQuery(PageParams):
    keyword: str | None = Field(default=None, max_length=128)
    status: str | None = None
    teacher_id: str | None = None


class OffboardingCreate(BaseModel):
    teacher_id: str
    receiver_id: str
    leave_date: date
    apply_type_code: str = "resign"
    reason: str | None = Field(default=None, max_length=500)


class OffboardingAssetCheckInput(BaseModel):
    asset_id: UUID
    remark: str = Field(default="", max_length=500)


class OffboardingApplication(BaseModel):
    model_config = ConfigDict(extra="forbid")

    leave_date: date
    reason: str | None = Field(default=None, max_length=500)
    asset_snapshot: str = Field(pattern=r"^[0-9a-f]{64}$")
    assets: list[OffboardingAssetCheckInput]


class ProcedureInput(BaseModel):
    id: str | None = None
    item_name: str = Field(max_length=128)
    owner_dept: str | None = Field(default=None, max_length=128)
    status_code: Literal["pending", "done"] = "pending"
    remark: str | None = Field(default=None, max_length=500)


class HandoverDataInput(BaseModel):
    id: str | None = None
    type_label: str = Field(max_length=64)
    name: str = Field(max_length=200)
    quantity: int = Field(default=0, ge=0)
    unit: str | None = Field(default=None, max_length=32)
    receiver: str | None = Field(default=None, max_length=128)
    status_code: Literal["pending", "awaiting", "received"] = "pending"


class HandoverAssetInput(BaseModel):
    id: str | None = None
    asset_no: str | None = Field(default=None, max_length=64)
    name: str = Field(max_length=200)
    type_label: str | None = Field(default=None, max_length=64)
    model: str | None = Field(default=None, max_length=128)
    quantity: int = 1
    disposition_code: str = "transfer"
    receiver: str | None = Field(default=None, max_length=128)
    status_code: str = "pending"
    remark: str | None = Field(default=None, max_length=500)


class OffboardingUpdate(BaseModel):
    leave_date: date | None = None
    receiver_id: str | None = None
    reason: str | None = Field(default=None, max_length=500)
    remark: str | None = Field(default=None, max_length=1000)
    procedures: list[ProcedureInput] | None = None
    account_procedure_status: Literal["pending", "done"] | None = None
    data_items: list[HandoverDataInput] | None = None
    assets: list[HandoverAssetInput] | None = None


class LegacyAssetMatch(BaseModel):
    legacy_item_id: UUID
    asset_id: UUID


class OffboardingAssetReconcile(BaseModel):
    legacy_matches: list[LegacyAssetMatch] = Field(default_factory=list, max_length=500)


class LegacyAssetExclusion(BaseModel):
    reason: str = Field(min_length=1, max_length=500)
