from datetime import date, datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from app.framework.datetime_local import to_local_datetime

AttendanceCode = Literal["present", "absent", "late", "early_leave", "on_leave"]


class AttendanceMark(BaseModel):
    can_use_in_portrait: bool | None = None
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    student_id: UUID
    attendance_status_code: AttendanceCode = "present"
    remark: str | None = Field(default=None, max_length=500)


class AttendanceSave(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    session_id: UUID | None = None
    class_id: UUID
    checked_at: datetime | None = None
    session_date: date | None = None
    session_type_code: str = Field(default="class", min_length=1, max_length=64)
    time_slot_id: UUID | None = None
    schedule_entry_id: UUID | None = None
    status: Literal["draft", "confirmed"] = "confirmed"
    expected_updated_at: datetime | None = None
    records: list[AttendanceMark] = Field(min_length=1, max_length=1000)

    @field_validator("checked_at", "expected_updated_at")
    @classmethod
    def local_time(cls, value):
        return to_local_datetime(value)

    @model_validator(mode="after")
    def validate_identity(self):
        if self.checked_at is None and self.session_date is None:
            raise ValueError("请填写考勤时间")
        if self.checked_at and self.session_date and self.checked_at.date() != self.session_date:
            raise ValueError("考勤日期与考勤时间不一致")
        ids = [row.student_id for row in self.records]
        if len(ids) != len(set(ids)):
            raise ValueError("考勤名单包含重复学生")
        return self


class AttendanceRosterQuery(BaseModel):
    class_id: UUID
    checked_at: datetime | None = None
    session_date: date | None = None
    session_type_code: str = Field(default="class", min_length=1, max_length=64)
    time_slot_id: UUID | None = None
    schedule_entry_id: UUID | None = None

    @field_validator("checked_at")
    @classmethod
    def local_time(cls, value):
        return to_local_datetime(value)


class AttendanceQuery(BaseModel):
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=20, ge=1, le=100)
    class_id: UUID | None = None
    session_id: UUID | None = None
    student_id: UUID | None = None
    keyword: str | None = Field(default=None, max_length=128)
    session_type_code: str | None = None
    attendance_status_code: AttendanceCode | None = None
    status: Literal["draft", "confirmed"] | None = None
    date_from: date | None = None
    date_to: date | None = None

    @model_validator(mode="after")
    def date_range(self):
        if self.date_from and self.date_to and self.date_from > self.date_to:
            raise ValueError("开始日期不能晚于结束日期")
        return self


class AttendanceCorrection(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    attendance_status_code: AttendanceCode
    remark: str | None = Field(default=None, max_length=500)
    expected_updated_at: datetime | None = None
