from datetime import date
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator, model_validator

RecordType = Literal["league_lesson", "league_activity"]


class LeagueRecordQuery(BaseModel):
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=20, ge=1, le=100)
    keyword: str = Field(default="", max_length=200)
    record_type_code: RecordType | None = None
    date_from: date | None = None
    date_to: date | None = None

    @model_validator(mode="after")
    def date_range(self):
        if self.date_from and self.date_to and self.date_from > self.date_to:
            raise ValueError("开始日期不能晚于结束日期")
        return self


class LeagueRecordSave(BaseModel):
    model_config = ConfigDict(extra="forbid")
    record_type_code: RecordType
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
    record_date: date
    location: Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)] = ""
    content: Annotated[str, StringConstraints(strip_whitespace=True, max_length=20000)] = ""
    student_ids: list[UUID] = Field(default_factory=list, max_length=500)
    photo_ids: list[UUID] = Field(default_factory=list, max_length=9)
    attachment_ids: list[UUID] = Field(default_factory=list, max_length=10)

    @field_validator("student_ids", "photo_ids", "attachment_ids")
    @classmethod
    def unique_ids(cls, value):
        if len(value) != len(set(value)):
            raise ValueError("不能重复选择同一个对象")
        return value

    @model_validator(mode="after")
    def separate_files(self):
        if set(self.photo_ids) & set(self.attachment_ids):
            raise ValueError("照片和附件不能重复使用同一个文件")
        return self
