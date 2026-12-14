from datetime import date
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.modules.patrol.elevator_spec import DAILY_ITEMS, DAILY_RESULTS
from .elevator_cycle_schemas import DailyHazardWrite


class PatrolElevatorWrite(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    location_id: UUID
    elevator_name: str = Field(min_length=1, max_length=128)
    equipment_no: str | None = Field(default=None, max_length=64)
    ledger_no: str | None = Field(default=None, max_length=64)
    manager_user_id: UUID | None = None
    # 旧客户端可回传已有姓名。新增或更换负责人使用账号。
    manager_name: str | None = Field(default=None, max_length=128)
    is_active: bool = True


class PatrolElevatorCheckin(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    elevator_id: UUID
    results: dict[str, str]
    handling_result: str | None = Field(default=None, max_length=2000)
    inspection_date: date | None = None
    backfill_reason: str | None = Field(default=None, max_length=1000)
    hazards: list[DailyHazardWrite] = Field(default_factory=list, max_length=14)

    @model_validator(mode="after")
    def validate_hazards(self):
        keys = [hazard.item_key for hazard in self.hazards]
        if len(set(keys)) != len(keys):
            raise ValueError("同一检查项不能重复登记隐患")
        if any(key not in self.results or self.results[key] == "normal" for key in keys):
            raise ValueError("只有异常检查项可以登记隐患")
        return self

    @field_validator("results")
    @classmethod
    def validate_results(cls, value):
        if value.keys() != DAILY_ITEMS.keys() or any(code not in DAILY_RESULTS for code in value.values()):
            raise ValueError("请逐项填写完整的电梯日管控检查结果")
        return value


class PatrolElevatorVoid(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    reason: str = Field(min_length=1, max_length=1000)


class PatrolElevatorExport(BaseModel):
    elevator_id: UUID
    month: str = Field(pattern=r"^[0-9]{4}-(0[1-9]|1[0-2])$")

    @field_validator("month")
    @classmethod
    def validate_year(cls, value):
        if not 1 <= int(value[:4]) <= 9998:
            raise ValueError("请选择有效的导出月份")
        return value


class PatrolPointWrite(BaseModel):
    model_config = ConfigDict(extra="forbid")
    org_id: UUID | None = None
    location_id: UUID
    # 兼容旧客户端；服务端始终使用统一位置的名称和说明。
    point_name: str | None = Field(default=None, max_length=128)
    location_description: str | None = Field(default=None, max_length=500)
    radius_m: int = Field(default=200, ge=20, le=2000)
    sort_no: int = Field(default=0, ge=0, le=9999)
    is_active: bool = True

    @field_validator("point_name", mode="before")
    @classmethod
    def strip_name(cls, value):
        return str(value or "").strip()

    @field_validator("location_description", mode="before")
    @classmethod
    def strip_optional(cls, value):
        text = str(value or "").strip()
        return text or None


class PatrolPointListQuery(BaseModel):
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=20, ge=1, le=200)
    keyword: str | None = Field(default=None, max_length=128)
    is_active: bool | None = None


class PatrolCheckinWrite(BaseModel):
    point_id: UUID | None = None
    location_id: UUID | None = None
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    location_accuracy_m: float | None = Field(default=None, ge=0, le=10000)
    result_code: Literal["normal", "abnormal"]
    remark: str | None = Field(default=None, max_length=2000)
    outside_reason: str | None = Field(default=None, max_length=1000)
    device_info: str | None = Field(default=None, max_length=500)
    photo_ids: list[UUID] = Field(min_length=1, max_length=6, description="现场照片：先经 /api/files 直传，提交文件 ID")
    elevator: PatrolElevatorCheckin | None = None

    @model_validator(mode="after")
    def require_place(self):
        if self.point_id is None and self.location_id is None:
            raise ValueError("请选择巡查位置")
        return self

    @field_validator("remark", "outside_reason", "device_info", mode="before")
    @classmethod
    def strip_optional(cls, value):
        text = str(value or "").strip()
        return text or None


class PatrolRecordListQuery(BaseModel):
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=20, ge=1, le=200)
    keyword: str | None = Field(default=None, max_length=128)
    date_from: date | None = None
    date_to: date | None = None
    point_id: UUID | None = None
    result_code: Literal["normal", "abnormal"] | None = None
    range_status_code: Literal["inside", "outside"] | None = None
    department_id: UUID | None = None
    inspection_kind: Literal["ordinary", "daily"] | None = None


__all__ = ["PatrolCheckinWrite", "PatrolPointListQuery", "PatrolPointWrite", "PatrolRecordListQuery"]

