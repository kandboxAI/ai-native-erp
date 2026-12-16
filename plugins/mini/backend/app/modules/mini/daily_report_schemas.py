"""日报直接汇报契约；员工与组织由服务端确定。"""
from datetime import date
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator


class DailyReportBody(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    report_date: date
    project_id: UUID | None = None
    task_id: UUID | None = None
    work_content: str = Field(min_length=1, max_length=10000)
    next_plan: str | None = Field(default=None, max_length=5000)
    blockers: str | None = Field(default=None, max_length=5000)

    @model_validator(mode="after")
    def task_requires_project(self):
        if self.task_id is not None and self.project_id is None:
            raise ValueError("关联任务时必须选择所属项目")
        return self
