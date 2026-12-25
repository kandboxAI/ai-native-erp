"""新建项目的结构化输入。所有 ref 只在当前计划的对应集合内有效。"""
from datetime import date
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AwareDatetime, Field, field_validator, model_validator

from .project_task_schemas import Hours
from .project_template_schemas import Definition
from app.framework.datetime_local import LOCAL_TIMEZONE

Ref = Annotated[str, Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]*$", max_length=40)]
Title = Annotated[str, Field(min_length=1, max_length=200)]
Note = Annotated[str, Field(min_length=1, max_length=2000)]
Priority = Annotated[str, Field(min_length=1, max_length=64)]


class DraftProject(Definition):
    project_name: str = Field(min_length=1, max_length=128)
    goal: Note | None = None
    priority_code: Priority = "normal"
    manager_ref: Ref | None = None
    flex_form: dict[str, str | int | float | bool | None] = Field(default_factory=dict, max_length=100)
    planned_start_date: date | None = None
    planned_end_date: date | None = None


class DraftMember(Definition):
    ref: Ref
    employee_id: UUID


class DraftRequirement(Definition):
    source_no: Ref | None = None
    ref: Ref
    title: Title
    description: str | None = Field(default=None, max_length=5000)
    acceptance_criteria: Note | None = None
    milestone_ref: Ref | None = None


class DraftTask(Definition):
    ref: Ref
    task_name: Title
    parent_ref: Ref | None = None
    assignee_ref: Ref | None = None
    priority_code: Priority = "normal"
    estimated_hours: Hours = Decimal("0")
    planned_start_at: AwareDatetime | None = None
    planned_end_at: AwareDatetime | None = None
    requirement_refs: list[Ref] = Field(default_factory=list, max_length=100)
    predecessor_refs: list[Ref] = Field(default_factory=list, max_length=100)

    @field_validator("planned_start_at", "planned_end_at")
    @classmethod
    def check_local_date(cls, value):
        if value is not None:
            try:
                value.astimezone(LOCAL_TIMEZONE)
            except OverflowError as exc:
                raise ValueError("任务排期超出本地日期范围") from exc
        return value


class DraftMilestone(Definition):
    ref: Ref
    title: str = Field(min_length=1, max_length=128)
    due_date: date
    acceptance_criteria: Note
    task_refs: list[Ref] = Field(default_factory=list, max_length=500)


Members = Annotated[list[DraftMember], Field(max_length=200)]
Requirements = Annotated[list[DraftRequirement], Field(max_length=500)]
Tasks = Annotated[list[DraftTask], Field(max_length=2000)]
Milestones = Annotated[list[DraftMilestone], Field(max_length=200)]
Questions = Annotated[list[Note], Field(max_length=100)]


class ProjectPlan(Definition):
    version: Literal[1] = 1
    project: DraftProject
    members: Members = Field(default_factory=list)
    requirements: Requirements = Field(default_factory=list)
    tasks: Tasks = Field(default_factory=list)
    milestones: Milestones = Field(default_factory=list)
    questions: Questions = Field(default_factory=list)

    @model_validator(mode="after")
    def unique_refs(self):
        for label, rows in (("成员", self.members), ("任务", self.tasks),
                            ("需求", self.requirements), ("里程碑", self.milestones)):
            if len({r.ref for r in rows}) != len(rows):
                raise ValueError(f"{label}临时编号重复")
        if len({m.employee_id for m in self.members}) != len(self.members):
            raise ValueError("同一名员工不能重复加入")
        if sum(len(t.predecessor_refs) + len(t.requirement_refs) for t in self.tasks) + sum(
                len(m.task_refs) for m in self.milestones) > 10000:
            raise ValueError("单份计划关联总数不能超过一万条")
        if len(self.model_dump_json().encode()) > 2_000_000:
            raise ValueError("单份计划不能超过 2 MB")
        return self


class CreateDraft(Definition):
    org_id: UUID | None = Field(default=None, description="唯一授权组织可省略，多组织先查询 GET /api/mini/organizations 并确认归属")
    request_no: Ref | None = Field(default=None, description="智能体每次新计划生成唯一英文数字串如 plan-加随机串，重试保持原编号，用于查询回执")
    plan: ProjectPlan = Field(description="按资料提取需求与验收标准，简单任务平铺，分解时只给末级任务安排工时、依赖和需求。先澄清关键疑问。")


class Revision(Definition):
    revision: int = Field(strict=True, ge=1)


class DraftUpload(Definition):
    source_no: Ref
    kind_code: Literal["contract", "requirement", "features", "proposal", "meeting", "other"] = "other"
    file_name: str = Field(min_length=1, max_length=255, pattern=r"^[^/\\\x00-\x1f]+$")
    content_type: str = Field(max_length=128)
    content_base64: str = Field(min_length=4, max_length=27962028)


class ApplyDraft(Revision):
    create_knowledge_base: bool = Field(default=False, strict=True)
    is_knowledge_review_exempt: bool = Field(default=False, strict=True)
    archive_ids: list[UUID] = Field(default_factory=list, max_length=10)
    confirmed: bool = Field(strict=True)


class ProjectChange(Definition):
    project_name: str | None = Field(default=None, min_length=1, max_length=128)
    goal: Note | None = None
    priority_code: Priority | None = None
    planned_start_date: date | None = None
    planned_end_date: date | None = None


class RequirementChange(Definition):
    source_no: Ref | None = None
    ref: Ref
    title: Title | None = None
    description: str | None = Field(default=None, max_length=5000)
    acceptance_criteria: Note | None = None
    milestone_ref: Ref | None = None


class TaskChange(Definition):
    ref: Ref
    task_name: Title | None = None
    parent_ref: Ref | None = None
    priority_code: Priority | None = None
    estimated_hours: Hours | None = None
    planned_start_at: AwareDatetime | None = None
    planned_end_at: AwareDatetime | None = None
    requirement_refs: list[Ref] | None = Field(default=None, max_length=100)
    predecessor_refs: list[Ref] | None = Field(default=None, max_length=100)


class MilestoneChange(Definition):
    ref: Ref
    title: str | None = Field(default=None, min_length=1, max_length=128)
    due_date: date | None = None
    acceptance_criteria: Note | None = None
    task_refs: list[Ref] | None = Field(default=None, max_length=500)


class ReviseDraft(Revision):
    """按编号合并。遗漏的字段与记录保持原值，只有 remove_* 能删除记录。"""
    project: ProjectChange | None = None
    requirements: list[RequirementChange] = Field(default_factory=list, max_length=500)
    tasks: list[TaskChange] = Field(default_factory=list, max_length=2000)
    milestones: list[MilestoneChange] = Field(default_factory=list, max_length=200)
    remove_tasks: list[Ref] = Field(default_factory=list, max_length=2000)
    remove_requirements: list[Ref] = Field(default_factory=list, max_length=500)
    remove_milestones: list[Ref] = Field(default_factory=list, max_length=200)
    resolved_questions: list[Annotated[int, Field(strict=True, ge=1, le=100)]] = Field(
        default_factory=list, max_length=100, description="用户已回答的待确认事项序号，从 1 开始，按本次修订前的版本编号")
    add_questions: Questions = Field(default_factory=list)

    @model_validator(mode="after")
    def unique_changes(self):
        for section in ("requirements", "tasks", "milestones"):
            refs = [item.ref for item in getattr(self, section)] + getattr(self, "remove_" + section)
            if len(set(refs)) != len(refs):
                raise ValueError("同一编号不能重复修改或同时删除")
        return self


class PatchDraft(Revision):
    project: DraftProject | None = None
    members: Members | None = None
    requirements: Requirements | None = None
    tasks: Tasks | None = None
    milestones: Milestones | None = None
    questions: Questions | None = None

    @model_validator(mode="after")
    def changed_sections(self):
        fields = self.model_fields_set - {"revision"}
        if not fields or any(getattr(self, key) is None for key in fields):
            raise ValueError("请提供要替换的完整区块，清空列表请传 []")
        return self
