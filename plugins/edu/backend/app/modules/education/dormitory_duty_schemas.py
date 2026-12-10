from datetime import date, datetime
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field, model_validator
from app.framework.datetime_local import LOCAL_TIMEZONE


class DutyQuery(BaseModel):
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=20, ge=1, le=100)
    duty_date: date | None = None


class DutySave(BaseModel):
    model_config = ConfigDict(extra='forbid')
    org_id: UUID
    duty_date: date
    starts_at: datetime
    ends_at: datetime
    teacher_ids: list[UUID] = Field(min_length=1, max_length=10)
    is_active: bool = True
    remark: str = Field(default='', max_length=500)
    version_no: int | None = Field(default=None, ge=1)

    @model_validator(mode='after')
    def validate_assignment(self):
        if len(set(self.teacher_ids)) != len(self.teacher_ids):
            raise ValueError('值班老师不能重复')
        if any(value.tzinfo is None or value.utcoffset() is None for value in (self.starts_at, self.ends_at)):
            raise ValueError('值班时间必须包含时区')
        if self.starts_at >= self.ends_at:
            raise ValueError('结束时间必须晚于开始时间')
        if self.starts_at.astimezone(LOCAL_TIMEZONE).date() != self.duty_date:
            raise ValueError('排班日期必须与开始时间的日期一致')
        return self
