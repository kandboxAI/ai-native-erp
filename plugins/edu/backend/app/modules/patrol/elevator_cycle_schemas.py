from datetime import date
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .elevator_cycle_spec import CYCLE_ITEMS


class WriteModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class InlineHazardWrite(WriteModel):
    risk_level_code: Literal["unassessed", "general", "larger", "major"] = "unassessed"


class HazardFields(WriteModel):
    description: str = Field(min_length=1, max_length=2000)
    risk_level_code: Literal["unassessed", "general", "larger", "major"] = "unassessed"


class DailyHazardWrite(InlineHazardWrite):
    item_key: str
    description: str | None = Field(default=None, max_length=2000)


class CycleItemWrite(WriteModel):
    item_key: str
    result_code: Literal["qualified", "unqualified", "not_applicable"]
    issue_description: str | None = Field(default=None, max_length=2000)
    action_taken: str | None = Field(default=None, max_length=2000)
    remark: str | None = Field(default=None, max_length=1000)
    hazard: InlineHazardWrite | None = None

    @model_validator(mode="after")
    def hazard_requires_issue(self):
        if self.hazard is not None and self.result_code != "unqualified":
            raise ValueError("只有不合格检查项可以登记隐患")
        return self


class CycleWrite(WriteModel):
    elevator_id: UUID
    inspection_type_code: Literal["weekly", "monthly"]
    inspection_date: date
    items: list[CycleItemWrite] = Field(max_length=25)
    backfill_reason: str | None = Field(default=None, max_length=1000)
    version_no: int | None = Field(default=None, ge=1)
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    outside_reason: str | None = Field(default=None, max_length=1000)
    photo_ids: list[UUID] = Field(min_length=1, max_length=6)

    @model_validator(mode="after")
    def item_keys(self):
        keys = [item.item_key for item in self.items]
        if len(set(keys)) != len(keys) or set(keys) != CYCLE_ITEMS[self.inspection_type_code].keys():
            raise ValueError("请逐项填写完整检查结果，项目须匹配当前模板且不能重复")
        if any(item.result_code == "unqualified" and not item.issue_description for item in self.items):
            raise ValueError("不合格项目须填写问题描述")
        if len(set(self.photo_ids)) != len(self.photo_ids):
            raise ValueError("照片不能重复")
        return self


class CycleQuery(WriteModel):
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=20, ge=1, le=200)
    elevator_id: UUID | None = None
    inspection_type_code: Literal["weekly", "monthly"] | None = None
    status_code: Literal["recorded", "incomplete", "voided"] | None = None
    date_from: date | None = None
    date_to: date | None = None
    mine: bool = False


class CycleAction(WriteModel):
    version_no: int = Field(ge=1)
    action: Literal["void"]
    note: str = Field(min_length=1, max_length=2000)


class HazardSourceWrite(WriteModel):
    daily_item_id: UUID | None = None
    cycle_item_id: UUID | None = None

    @model_validator(mode="after")
    def one_source(self):
        if (self.daily_item_id is None) == (self.cycle_item_id is None):
            raise ValueError("请选择一个日、周或月检查异常项目")
        return self


class HazardWrite(HazardFields, HazardSourceWrite):
    pass


class HazardQuery(WriteModel):
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=20, ge=1, le=200)
    elevator_id: UUID | None = None
    risk_level_code: Literal["unassessed", "general", "larger", "major"] | None = None
    discoverer_user_id: UUID | None = None
    source_record_id: UUID | None = None
    inspection_kind: Literal["daily", "weekly", "monthly"] | None = None
    date_from: date | None = None
    date_to: date | None = None
    keyword: str | None = Field(default=None, max_length=128)

    @model_validator(mode="after")
    def date_range(self):
        if self.date_from and self.date_to and self.date_to < self.date_from:
            raise ValueError("结束日期不能早于开始日期")
        return self


class HazardAction(WriteModel):
    version_no: int = Field(ge=1)
    action: Literal["start", "rectify", "pass", "fail", "repair"]
    note: str = Field(min_length=1, max_length=2000)
    photo_ids: list[UUID] = Field(default_factory=list, max_length=6)
    repair_order_id: UUID | None = None

    @model_validator(mode="after")
    def evidence(self):
        if self.action in {"rectify", "pass", "fail"} and not self.photo_ids:
            raise ValueError("提交整改结果或复查结论时请上传现场照片")
        if self.action == "repair" and not self.repair_order_id:
            raise ValueError("请选择要关联的维修工单")
        if self.action != "repair" and self.repair_order_id:
            raise ValueError("当前操作不支持修改维修工单关联")
        if len(set(self.photo_ids)) != len(self.photo_ids):
            raise ValueError("照片不能重复")
        return self
