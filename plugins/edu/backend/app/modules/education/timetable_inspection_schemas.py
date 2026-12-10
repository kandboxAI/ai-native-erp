"""教学检查空白登记表的导出条件。"""
from datetime import date
from typing import Literal
from pydantic import BaseModel, Field, model_validator

class InspectionRegisterQuery(BaseModel):
    grade_levels: list[Literal[1, 2, 3]] = Field(min_length=1, max_length=3)
    date_from: date
    date_to: date

    @model_validator(mode="after")
    def validate_range(self):
        if self.date_to < self.date_from:
            raise ValueError("结束日期不能早于开始日期")
        if (self.date_to - self.date_from).days > 30:
            raise ValueError("一次最多导出31天")
        self.grade_levels = sorted(set(self.grade_levels))
        return self
