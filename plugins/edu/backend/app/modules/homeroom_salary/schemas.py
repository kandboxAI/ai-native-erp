from decimal import Decimal
from uuid import UUID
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
            raise ValueError("不能生成未来月份的基本工资核算")
        return self

class SalaryQuery(BaseModel):
    month: str = Field(pattern=MONTH_PATTERN)
    org_id: UUID | None = None
    class_id: UUID | None = None
    category: Category | None = None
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
    threshold: int = Field(ge=0, le=10000)
    minimum_fee: Decimal = Field(ge=0, le=10000000, max_digits=10, decimal_places=2)
    extra_rate: Decimal = Field(ge=0, le=100000, max_digits=8, decimal_places=2)
    student_rate: Decimal = Field(ge=0, le=100000, max_digits=8, decimal_places=2)
    expected_version: int = Field(ge=0)

class SalaryUpdate(Input):
    class_size: int = Field(ge=0, le=10000)
    enrolled: int = Field(ge=0, le=10000)
    work_study: int = Field(ge=0, le=10000)
    remark: str = Field(default="", max_length=5000)
    expected_version: int = Field(ge=1)
    @model_validator(mode="after")
    def valid_counts(self):
        if self.enrolled > self.class_size:
            raise ValueError("在校人数不能超过班级总人数")
        if self.work_study > self.enrolled:
            raise ValueError("勤工俭学人数不能超过在校人数")
        return self

class Recalculate(Input):
    expected_version: int = Field(ge=1)
