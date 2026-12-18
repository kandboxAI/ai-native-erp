"""日报直接汇报契约；员工与组织由服务端确定。"""
from datetime import date

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .project_task_schemas import task_choices


class DailyReportBody(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    report_date: date
    work_content: str = Field(min_length=1, max_length=10000)
    next_plan: str | None = Field(default=None, max_length=5000)
    blockers: str | None = Field(default=None, max_length=5000)


class LinkedTaskStatusBody(BaseModel):
    """日报侧栏只改关联任务的状态，不接收任务的其他字段。"""

    model_config = ConfigDict(extra="forbid")
    status_code: str

    @field_validator("status_code")
    @classmethod
    def known_status(cls, value):
        allowed = {item["value"] for item in task_choices("mini_project_task_status")}
        if value not in allowed:
            raise ValueError("任务状态无效")
        return value
