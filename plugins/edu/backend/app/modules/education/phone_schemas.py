from datetime import date as Date, datetime, time, timedelta
from typing import Literal
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field, model_validator

PhoneSession = Literal["morning", "noon", "evening"]
WINDOW_DURATION = timedelta(minutes=30)
PHONE_SESSIONS: tuple[PhoneSession, ...] = ("morning", "noon", "evening")


class PhoneWindows(BaseModel):
    model_config = ConfigDict(extra="forbid")
    morning: time = time(7, 30)
    noon: time = time(13, 30)
    evening: time = time(18, 30)

    @model_validator(mode="after")
    def validate_windows(self):
        starts = [getattr(self, key) for key in PHONE_SESSIONS]
        if any(value.tzinfo or value.second or value.microsecond for value in starts):
            raise ValueError("开始时间请使用 HH:mm")
        minutes = [value.hour * 60 + value.minute for value in starts]
        if minutes[-1] > 23 * 60 + 30 or any(b - a < 30 for a, b in zip(minutes, minutes[1:])):
            raise ValueError("早间、午间、晚间须按顺序配置，每段相隔至少 30 分钟，且不能跨日")
        return self

    def windows_on(self, day: Date, tz):
        for key in PHONE_SESSIONS:
            start = datetime.combine(day, getattr(self, key), tzinfo=tz)
            yield key, start, start + WINDOW_DURATION


class PhoneQuery(BaseModel):
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=10, ge=1, le=100)
    keyword: str | None = Field(default=None, max_length=128)
    class_id: UUID | None = None
    date: Date | None = None
    session: PhoneSession | None = None
    status: Literal["active", "closed"] | None = None


class PhoneScan(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    token: str = Field(min_length=1, max_length=200)


class PhoneMissingReason(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    reason: str = Field(min_length=1, max_length=20)


class PhoneMineQuery(BaseModel):
    model_config = ConfigDict(extra="forbid")
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=20, ge=1, le=100)
