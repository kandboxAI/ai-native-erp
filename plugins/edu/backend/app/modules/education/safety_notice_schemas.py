"""放假安排只接受明确时间和班级，不根据课表空白推测假期。"""
from datetime import date, datetime, time, timedelta
from typing import Annotated, Literal
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator, model_validator
from .safety_notice_content import PERIODIC_MODES


class SafetyTemplateInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    org_id: UUID
    template_key: str = Field( pattern=r"^[a-z][a-z0-9_]{0,63}$")
    template_name: str = Field( min_length=1, max_length=128)
    title_template: str = Field(default="", max_length=256)
    standard_content: str = Field(min_length=1, max_length=6000)


class SafetyClassSelection(BaseModel):
    org_id: UUID
    class_ids: list[UUID] = Field(min_length=1, max_length=1000)


class HolidayInput(SafetyClassSelection):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    id: UUID | None = None
    holiday_name: str = Field(min_length=1, max_length=128)
    title_template: str = Field(default="", max_length=256)
    school_duty_phone: str = Field(default="", max_length=64)
    publisher_name: str = Field(default="", max_length=128)
    notice_kind_key: Literal["holiday", "general"] = "holiday"
    send_mode_key: Literal["immediate", "once", "daily", "weekly", "monthly"] = "immediate"
    holiday_start_date: date | None = None
    holiday_end_date: date | None = None
    return_date: date | None = None
    notify_at: datetime | None = None
    schedule_start_date: date | None = None
    schedule_end_date: date | None = None
    send_weekday: int | None = Field(default=None, ge=0, le=6)
    send_month_day: int | None = Field(default=None, ge=1, le=31)
    send_time: time | None = None
    holiday_start_offset: int = Field(default=0, ge=0, le=6)
    holiday_end_offset: int = Field(default=2, ge=0, le=13)
    return_offset: int = Field(default=3, ge=1, le=14)
    can_receive_student: bool = True
    can_receive_guardian: bool = True
    student_target_ids: list[UUID] | None = Field(default=None, min_length=1, max_length=5000)
    guardian_student_target_ids: list[UUID] | None = Field(default=None, min_length=1, max_length=5000)
    is_home_checkin_required: bool = False
    school_timezone: str = "Asia/Shanghai"
    is_active: bool = False
    safety_content: Annotated[str, StringConstraints(strip_whitespace=False)] | None = Field(default=None, max_length=6000)

    @field_validator("notify_at")
    @classmethod
    def aware_time(cls, value):
        if value is not None and (value.tzinfo is None or value.utcoffset() is None):
            raise ValueError("定时发送时间必须包含时区")
        return value

    @field_validator("school_timezone")
    @classmethod
    def valid_timezone(cls, value):
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError):
            raise ValueError("学校时区无效") from None
        return value

    @model_validator(mode="after")
    def valid_interval(self):
        # 返校统一为放假结束次日，不要求客户端重复填写。
        self.return_offset = self.holiday_end_offset + 1
        self.return_date = self.holiday_end_date + timedelta(days=1) if self.holiday_end_date else None
        if not self.holiday_start_offset <= self.holiday_end_offset < self.return_offset:
            raise ValueError("周期放假结束不得早于开始，返校必须晚于结束")
        if self.holiday_start_date and self.holiday_end_date and self.holiday_end_date < self.holiday_start_date:
            raise ValueError("放假结束不得早于开始")
        if self.return_date and self.holiday_end_date and self.return_date <= self.holiday_end_date:
            raise ValueError("返校必须晚于放假结束")
        if self.schedule_start_date and self.schedule_end_date and self.schedule_end_date < self.schedule_start_date:
            raise ValueError("计划结束日期不得早于开始日期")
        if self.send_time is not None and self.send_time.tzinfo is not None:
            raise ValueError("周期发送时间请使用学校当地时间")
        if self.is_home_checkin_required and self.notice_kind_key != "holiday":
            raise ValueError("到家打卡仅适用于放假通知")
        if not self.can_receive_student and not self.can_receive_guardian:
            raise ValueError("请至少选择一种接收对象")
        if (self.student_target_ids and not self.can_receive_student) or (
            self.guardian_student_target_ids and not self.can_receive_guardian
        ):
            raise ValueError("指定名单必须对应已启用的接收对象")
        if self.student_target_ids:
            self.student_target_ids = sorted(set(self.student_target_ids))
        if self.guardian_student_target_ids:
            self.guardian_student_target_ids = sorted(set(self.guardian_student_target_ids))
        if self.send_mode_key == "once" and not self.notify_at:
            raise ValueError("请选择定时发送时间")
        if self.send_mode_key in PERIODIC_MODES:
            if self.send_time is None or not self.schedule_start_date:
                raise ValueError("请填写周期发送时间及计划生效日期")
            if self.send_mode_key == "weekly" and self.send_weekday is None:
                raise ValueError("请选择每周发送星期")
            if self.send_mode_key == "monthly" and self.send_month_day is None:
                raise ValueError("请选择每月发送日期")
        elif self.notice_kind_key == "holiday":
            if not self.holiday_start_date or not self.holiday_end_date or not self.return_date:
                raise ValueError("请填写放假起止日期")
            if not self.holiday_start_date <= self.holiday_end_date < self.return_date:
                raise ValueError("放假结束不得早于开始，返校必须晚于结束")
        self.class_ids = list(dict.fromkeys(self.class_ids))
        return self


class SafetyGenerateInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    org_id: UUID
    notice_kind_key: Literal["holiday", "general"] = "holiday"
    holiday_start_date: date | None = None
    holiday_end_date: date | None = None
    requirements: str = Field(min_length=1, max_length=2000)

    @model_validator(mode="after")
    def valid_interval(self):
        if self.holiday_start_date and self.holiday_end_date and self.holiday_end_date < self.holiday_start_date:
            raise ValueError("放假结束不得早于开始")
        return self


class SafetyActiveInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    is_active: bool
