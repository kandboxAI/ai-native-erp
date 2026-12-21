"""模板是一份可独立校验的定义，编号仅在定义内有效，不引用原项目数据。"""
from datetime import time
from graphlib import CycleError, TopologicalSorter
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

from .project_task_schemas import Hours, task_choices
from .task_outline import MAX_DEPTH

Number = Annotated[str, Field(pattern=r"^[1-9]\d*(\.[1-9]\d*)*$", max_length=64)]
Day = Annotated[int, Field(strict=True, ge=-3652058, le=3652058)]


class Definition(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class TemplateTask(Definition):
    number: Number
    task_name: str = Field(min_length=1, max_length=200)
    priority_code: str
    estimated_hours: Hours
    start_day: Day | None
    start_time: time | None
    end_day: Day | None
    end_time: time | None
    predecessors: list[Number] = Field(max_length=5000)

    @model_validator(mode="after")
    def validate_dates(self):
        for day, clock in [(self.start_day, self.start_time), (self.end_day, self.end_time)]:
            if (day is None) != (clock is None) or (clock is not None and clock.tzinfo is not None):
                raise ValueError("计划日期与北京时间必须同时填写或清空")
        if self.start_day is not None and self.end_day is not None:
            if (self.end_day, self.end_time) < (self.start_day, self.start_time):
                raise ValueError(f"任务 {self.number} 结束时间早于开始时间")
        return self


class TemplateMilestone(Definition):
    title: str = Field(min_length=1, max_length=128)
    due_day: Day
    acceptance_criteria: str = Field(min_length=1, max_length=2000)
    task_numbers: list[Number] = Field(max_length=500)


class TemplatePlan(Definition):
    version: Literal[1] = 1
    tasks: list[TemplateTask] = Field(max_length=5000)
    milestones: list[TemplateMilestone] = Field(max_length=500)

    @model_validator(mode="after")
    def validate_structure(self):
        if not self.tasks and not self.milestones:
            raise ValueError("至少需要一项任务或里程碑")
        priorities = {item["value"] for item in task_choices("mini_project_task_priority")}
        numbers, parents = set(), set()
        counts = {}
        previous = ""
        for task in self.tasks:
            parent = task.number.rpartition(".")[0]
            counts[parent] = counts.get(parent, 0) + 1
            expected = (parent + "." if parent else "") + str(counts[parent])
            if (task.number != expected or task.number.count(".") >= MAX_DEPTH or
                    (parent and parent != previous and not previous.startswith(parent + "."))):
                raise ValueError("请按任务树顺序连续编号，且不超过五级")
            previous = task.number
            if task.priority_code not in priorities:
                raise ValueError("任务优先级无效")
            numbers.add(task.number)
            if parent:
                parents.add(parent)
        leaves = numbers - parents
        graph = TopologicalSorter()
        for task in self.tasks:
            refs = set(task.predecessors)
            if len(refs) != len(task.predecessors) or not refs <= leaves or (refs and task.number in parents):
                raise ValueError("依赖只能引用不重复的最末级任务")
            graph.add(task.number, *refs)
        try:
            graph.prepare()
        except CycleError as exc:
            raise ValueError("模板中存在循环依赖") from exc
        if len({m.title for m in self.milestones}) != len(self.milestones):
            raise ValueError("里程碑名称不能重复")
        for mark in self.milestones:
            refs = set(mark.task_numbers)
            if len(refs) != len(mark.task_numbers) or not refs <= leaves:
                raise ValueError("里程碑只能关联不重复的最末级任务")
        return self


class TemplateBody(Definition):
    org_id: UUID
    template_name: str = Field(min_length=1, max_length=128)
    is_active: bool
    plan_config: TemplatePlan
    updated_at: AwareDatetime | None = None
