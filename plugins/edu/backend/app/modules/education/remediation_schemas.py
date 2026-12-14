from datetime import date
from decimal import Decimal
from typing import Literal
from uuid import UUID
from pydantic import BaseModel, Field, model_validator


class RemediationRowWrite(BaseModel):
    score_id: UUID
    expected_latest_id: UUID | None = None
    kind_key: Literal['makeup','retake'] = 'makeup'
    attempt_date: date
    score_value: Decimal | None = Field(default=None, ge=0, decimal_places=1)
    is_absent: bool = False
    remark: str | None = Field(default=None, max_length=500)

    @model_validator(mode='after')
    def validate_result(self):
        if self.is_absent:
            self.score_value = None
        elif self.score_value is None:
            raise ValueError('请填写分数，或勾选本次缺考')
        self.remark = self.remark.strip() or None if self.remark else None
        return self


class RemediationWrite(BaseModel):
    rows: list[RemediationRowWrite] = Field(min_length=1, max_length=500)

    @model_validator(mode='after')
    def unique_students(self):
        ids=[row.score_id for row in self.rows]
        if len(ids)!=len(set(ids)):
            raise ValueError('同一学生不能重复录入，请检查名单')
        return self
