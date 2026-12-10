from datetime import date
from typing import Literal
from uuid import UUID
from pydantic import BaseModel, Field, model_validator
from app.modules.class_log.schemas import Input
from app.framework.datetime_local import local_now

from app.modules.education.schemas import HomeroomCategory as Category
RuleCategory = Literal["full_time_first", "full_time_second", "part_time"]
RULE_CATEGORIES = ("full_time_first", "full_time_second", "part_time")
CATEGORY_OPTIONS = [
    {"value": "unassigned", "label": "未设置"},
    {"value": "full_time_first", "label": "专职班主任（首班）"},
    {"value": "full_time_second", "label": "专职班主任（次班）"},
    {"value": "part_time", "label": "兼职班主任"},
]
CATEGORIES = [item["value"] for item in CATEGORY_OPTIONS]
CATEGORY_LABELS = {item["value"]: item["label"] for item in CATEGORY_OPTIONS}
MONTH_PATTERN = r"^\d{4}-(?:0[1-9]|1[0-2])$"

def month_start(value):
    try: return date.fromisoformat(value+"-01")
    except ValueError: raise ValueError("月份无效")

def month_end_exclusive(start):
    return date(start.year+(start.month==12), 1 if start.month==12 else start.month+1, 1)

class Generate(Input):
    org_id: UUID
    month: str = Field(pattern=MONTH_PATTERN)
    @model_validator(mode="after")
    def valid_month(self):
        start=month_start(self.month)
        if start>local_now().date().replace(day=1): raise ValueError("不能生成未来月份的绩效考核")
        return self

class RuleSave(Input):
    org_id: UUID
    category_code: RuleCategory
    a_count: int = Field(ge=0, le=10000)
    c_count: int = Field(ge=0, le=10000)
    expected_version: int = Field(ge=0)

class Update(Input):
    remark: str = Field(default="", max_length=5000)
    expected_version: int = Field(ge=1)

class PerformanceQuery(BaseModel):
    month: str = Field(pattern=MONTH_PATTERN)
    org_id: UUID | None = None
    class_id: UUID | None = None
    category: Category | None = None
    grade: Literal["A","B","C"] | None = None
    keyword: str = Field(default="",max_length=128)
    page: int = Field(default=1,ge=1)
    page_size: int = Field(default=20,ge=1,le=100)
    @model_validator(mode="after")
    def valid_month(self):
        if self.month == "9999-12": raise ValueError("月份超出可用范围")
        month_start(self.month)
        return self
