from datetime import date
from typing import Literal
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field, model_validator


class StatusApplicationCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    student_id: UUID
    change_type_code: Literal["suspend", "resume", "withdraw", "transfer_out"]
    effective_date: date
    end_date: date | None = None
    reason: str = Field(min_length=1, max_length=1000)
    guardian_name: str = Field(min_length=1, max_length=128)
    guardian_mobile: str = Field(min_length=1, max_length=32)
    transfer_school: str | None = Field(default=None, max_length=255)
    starter_choices: dict[str, list[UUID]] | None = None

    @model_validator(mode="after")
    def validate_period(self):
        if self.change_type_code == "suspend" and (self.end_date is None or self.end_date <= self.effective_date):
            raise ValueError("休学结束日期必须晚于开始日期")
        if self.change_type_code == "transfer_out" and not self.transfer_school:
            raise ValueError("请填写拟转入学校")
        return self
