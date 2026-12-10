from datetime import date as Date
from uuid import UUID
from typing import Literal
from pydantic import BaseModel, Field, model_validator
from app.modules.class_log.schemas import Input
from app.framework.datetime_local import local_now

SLOTS = [
    {"key": "am", "label": "早查", "time": "07:50", "deadline": "08:30"},
    {"key": "noon", "label": "午查", "time": "14:10", "deadline": ""},
    {"key": "eve", "label": "晚查", "time": "17:30", "deadline": ""},
]
Slot = Literal["am", "noon", "eve"]


class ReportSave(Input):
    class_id: UUID
    date: Date
    slot_key: Slot
    duty_student_id: UUID | None = None
    remark: str = Field(default="", max_length=5000)
    photo_ids: list[UUID] = Field(min_length=1, max_length=6, description="照片：先经 /api/files 直传，提交文件 ID")
    expected_version: int | None = Field(default=None, ge=1)

    @model_validator(mode="after")
    def valid_day(self):
        if self.date > local_now().date():
            raise ValueError("不能报备未来日期的卫生记录")
        return self


class AssignmentSave(Input):
    class_id: UUID
    area: str = Field(min_length=1, max_length=255)
    expected_version: int | None = Field(default=None, ge=1)


class ReportQuery(BaseModel):
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=20, ge=1, le=100)
    keyword: str = Field(default="", max_length=128)
    class_id: UUID | None = None
    date: Date | None = None
    area: str | None = Field(default=None, max_length=255)
    slot_key: Slot | None = None
    status: Literal["已报备", "迟到报备"] | None = None
