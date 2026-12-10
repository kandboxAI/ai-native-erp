from datetime import date
from typing import Literal
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field, StrictInt, model_validator, field_validator


class RequirementBody(BaseModel):
    model_config = ConfigDict(extra='forbid')
    device_type_code: str = Field(min_length=1, max_length=64)
    quantity: StrictInt = Field(ge=1, le=10000)
    device_id: UUID | None = None

    @model_validator(mode='after')
    def named_quantity(self):
        if self.device_id and self.quantity != 1:
            raise ValueError('关键设备须逐台指定，数量为 1')
        return self


class BookingBody(BaseModel):
    model_config = ConfigDict(extra='forbid')
    requirements: list[RequirementBody] = Field(default_factory=list, max_length=100)
    expected_version_no: StrictInt = Field(ge=0)

    @model_validator(mode='after')
    def unique_requirements(self):
        ordinary = [row.device_type_code for row in self.requirements if not row.device_id]
        named = [row.device_id for row in self.requirements if row.device_id]
        if len(set(ordinary)) != len(ordinary) or len(set(named)) != len(named):
            raise ValueError('同类型普通设备请合并数量，关键设备不能重复选择')
        return self


class LessonRef(BaseModel):
    model_config = ConfigDict(extra='forbid')
    org_id: UUID
    day: date
    occurrence_key: str = Field(min_length=1, max_length=256)


class LessonBookingBody(LessonRef, BookingBody):
    expected_booking_id: UUID | None = None
    expected_lesson_token: str = Field(pattern=r'^[0-9a-f]{64}$')


class CheckItemBody(BaseModel):
    model_config = ConfigDict(extra='forbid')
    requirement_id: UUID
    available_quantity: StrictInt = Field(ge=0, le=10000)


class CheckBody(LessonRef):
    expected_lesson_token: str = Field(pattern=r'^[0-9a-f]{64}$')
    booking_id: UUID
    expected_version_no: StrictInt = Field(gt=0)
    quantities: list[CheckItemBody] = Field(default_factory=list, max_length=100)
    note: str = Field(default='', max_length=2000)


class AdjustmentBody(LessonBookingBody):
    request_key: UUID
    change_kind_code: Literal['move', 'cancelled']
    target_date: date | None = None
    target_room_id: UUID | None = None
    target_slot_ids: tuple[UUID, ...] = Field(default=(), max_length=200)
    reason: str = Field(min_length=1, max_length=2000)

    @field_validator('reason', mode='before')
    @classmethod
    def trim_reason(cls, value):
        return value.strip() if isinstance(value, str) else value


class FaultDecisionBody(LessonRef):
    version_no: StrictInt = Field(gt=0)
    note: str = Field(default='', max_length=1000)
