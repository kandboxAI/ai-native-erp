from datetime import date
from decimal import Decimal
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field, model_validator

class CollectionStudent(BaseModel):
    model_config = ConfigDict(extra="forbid")
    student_id: UUID
    amount: Decimal = Field(gt=0, le=999999999, max_digits=18, decimal_places=2)
    collected_on: date
    remark: str = Field(default="", max_length=255)

class CollectionSubmit(BaseModel):
    model_config = ConfigDict(extra="forbid")
    class_id: UUID
    fee_item_id: UUID
    period_key: str = Field(min_length=64, max_length=64, pattern=r"^[0-9a-f]{64}$")
    remark: str = Field(default="", max_length=500)
    revision: int = Field(default=1, ge=1)
    lines: list[CollectionStudent] = Field(min_length=1, max_length=500)

    @model_validator(mode="after")
    def validate_students(self):
        if len({x.student_id for x in self.lines}) != len(self.lines):
            raise ValueError("同一名单中学生不能重复")
        if any(x.collected_on > date.today() for x in self.lines):
            raise ValueError("收款日期不能晚于今天")
        return self

class CollectionAction(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: int = Field(ge=1)
    reason: str = Field(default="", max_length=500)

class CollectionReminder(BaseModel):
    model_config = ConfigDict(extra="forbid")
    class_id: UUID
    fee_item_id: UUID
    period_key: str = Field(pattern=r"^[0-9a-f]{64}$")
    student_ids: set[UUID] = Field(min_length=1, max_length=500)

class CollectionPost(CollectionAction):
    pay_method_code: str = Field(max_length=64, min_length=1)
