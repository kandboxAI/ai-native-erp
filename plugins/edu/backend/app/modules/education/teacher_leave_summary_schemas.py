"""教师请假汇总的查询契约。"""
from datetime import date

from pydantic import Field, field_validator

from app.db.pagination import PageParams


class LeaveSummaryQuery(PageParams):
    month: str = Field(pattern=r"^\d{4}-\d{2}$")
    keyword: str | None = Field(default=None, max_length=100)

    @field_validator("month")
    @classmethod
    def valid_month(cls, value):
        first = date.fromisoformat(value + "-01")
        if first.year >= 9999:
            raise ValueError("请选择有效的统计月份")
        return value
