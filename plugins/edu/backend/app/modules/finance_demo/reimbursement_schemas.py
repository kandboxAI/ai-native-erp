from datetime import date
from decimal import Decimal
from uuid import UUID
from pydantic import BaseModel, Field, ConfigDict, field_validator


class ClaimBody(BaseModel):
    model_config = ConfigDict(extra='forbid')
    title: str = Field(min_length=1, max_length=200)
    description: str = Field(default='', max_length=2000)
    expense_date: date
    amount: Decimal = Field(gt=0, max_digits=18, decimal_places=2)
    file_ids: list[UUID] = Field(default_factory=list, max_length=10)

    @field_validator('title')
    @classmethod
    def title_required(cls, value):
        if not value.strip():
            raise ValueError('请填写报销事项')
        return value.strip()


class PaymentBody(BaseModel):
    model_config = ConfigDict(extra='forbid')
    request_no: UUID
    paid_date: date
    amount: Decimal = Field(gt=0, max_digits=18, decimal_places=2)
    remark: str = Field(default='', max_length=500)


class ReviewBody(BaseModel):
    comment: str = Field(default='', max_length=500)
    approve: bool = True
