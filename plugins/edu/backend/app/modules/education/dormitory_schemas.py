from datetime import date as Date, timedelta
from uuid import UUID
from typing import Literal, Annotated
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

RequiredText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128)]
Reason = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]

class Body(BaseModel):
    model_config = ConfigDict(extra="forbid")

class RoomClassBinding(Body):
    class_id: UUID
    head_teacher_id: UUID | None = None

class RoomCreate(Body):
    building: RequiredText
    floor: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=32)]
    room_no: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)]
    gender: Literal['男', '女']
    bed_count: int = Field(ge=1, le=100)
    manager: str = Field(default="", max_length=128)
    status: Literal['启用', '停用'] = '启用'
    bindings: list[RoomClassBinding] = Field(default_factory=list, max_length=30)

class CheckIn(Body):
    student_id: UUID
    bed_id: UUID

class Transfer(Body):
    bed_id: UUID
    reason: Reason

class Checkout(Body):
    reason: Reason

class StaySave(Body):
    id: UUID | None = None
    student_ids: list[UUID] = Field(min_length=1, max_length=200)
    weekend_friday: Date
    stay_dates: list[Date] | None = Field(default=None, min_length=1, max_length=3)
    reason: str = Field(default="", max_length=500)

    @model_validator(mode="after")
    def validate_stay_dates(self):
        if self.stay_dates is not None:
            allowed = {self.weekend_friday + timedelta(days=offset) for offset in range(3)}
            if len(set(self.stay_dates)) != len(self.stay_dates) or not set(self.stay_dates) <= allowed:
                raise ValueError("留宿日期必须是所选周末的周五、周六或周日，且不能重复")
            if set(self.stay_dates) == allowed:
                self.stay_dates = None
        return self

class CheckMark(Body):
    can_use_in_portrait: bool | None = None
    student_id: UUID
    status: Literal['在寝', '晚归', '未归', '请假不在']

class CheckSave(Body):
    id: UUID | None = None
    room_id: UUID
    date: Date
    version: int | None = Field(default=None, ge=1)
    remark: str = Field(default="", max_length=500)
    photo_id: UUID | None = Field(default=None, description="查寝照片：先经 /api/files 直传，提交文件 ID")
    occupants: list[CheckMark] = Field(min_length=1, max_length=100)

class DormQuery(BaseModel):
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=20, ge=1, le=200)
    keyword: str = Field(default="", max_length=128)
    building: str = Field(default="", max_length=128)
    gender: Literal['男', '女'] | None = None
    status: str = Field(default="", max_length=32)
    full: Literal['yes', 'no'] | None = None
    date: Date | None = None
    weekend_friday: Date | None = None
    check_id: UUID | None = None
    class_name: str = Field(default="", max_length=128)
