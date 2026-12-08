from decimal import Decimal
from uuid import UUID
from typing import Literal
from pydantic import BaseModel, Field, model_validator
from app.modules.class_log.schemas import Input
from app.modules.homeroom_performance.schemas import Category, RuleCategory, MONTH_PATTERN, month_start

from app.framework.datetime_local import local_now

class Generate(Input):
    org_id: UUID
    month: str = Field(pattern=MONTH_PATTERN)
    @model_validator(mode="after")
    def valid_month(self):
        if month_start(self.month) > local_now().date().replace(day=1):
            raise ValueError("不能生成未来月份的班主任工资核算")
        return self

class PayrollQuery(BaseModel):
    month: str = Field(pattern=MONTH_PATTERN)
    org_id: UUID | None = None
    class_id: UUID | None = None
    category: Category | None = None
    grade: Literal["A","B","C"] | None = None
    keyword: str = Field(default="", max_length=128)
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=20, ge=1, le=100)
    @model_validator(mode="after")
    def valid_month(self):
        if self.month == "9999-12": raise ValueError("月份超出可用范围")
        month_start(self.month)
        return self

class RuleSave(Input):
    org_id: UUID
    category_code: RuleCategory
    a_amount: Decimal = Field(ge=0,le=10000000,max_digits=10,decimal_places=2)
    b_amount: Decimal = Field(ge=0,le=10000000,max_digits=10,decimal_places=2)
    c_amount: Decimal = Field(ge=0,le=10000000,max_digits=10,decimal_places=2)
    expected_version: int = Field(ge=0)

class PayrollUpdate(Input):
    other_fee: Decimal = Field(ge=-10000000,le=10000000,max_digits=10,decimal_places=2)
    bonus: Decimal = Field(ge=-10000000,le=10000000,max_digits=10,decimal_places=2)
    remark: str = Field(default="",max_length=5000)
    expected_version: int = Field(ge=1)

class Recalculate(Input):
    expected_version: int = Field(ge=1)
