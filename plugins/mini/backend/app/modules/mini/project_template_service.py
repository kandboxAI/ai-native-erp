"""仅复用组织内的计划定义，生成的业务记录与源项目、模板相互独立。"""
from datetime import datetime, timedelta

from pydantic import ValidationError
from sqlalchemy.exc import IntegrityError

from app.core.exceptions import AppException
from app.framework.datetime_local import LOCAL_TIMEZONE, to_local_datetime
from app.framework.db.models import utc_now
from app.framework.db.session import get_session_context

from . import dependency_repository, milestone_repository, project_task_repository
from . import project_template_repository as repo
from .models import MilestoneTask, ProjectMilestone, ProjectTask, TaskDependency
from .project_access_service import require_project
from .project_template_schemas import TemplatePlan
from .task_outline import TaskOutline


def checked_plan(raw):
    try:
        return TemplatePlan.model_validate(raw)
    except ValidationError as exc:
        message = exc.errors()[0]["msg"].removeprefix("Value error, ")
        raise AppException(message=f"模板计划无效，请核对任务和里程碑：{message}", status_code=422) from exc


def snapshot(project, tree, edges, marks, links):
    ordered = []

    def walk(items):
        for node in items:
            ordered.append((node["number"], tree.tasks[node["id"]]))
            walk(node["children"])

    walk(tree.items)
    numbers = {row.id: number for number, row in ordered}
    predecessors = {identity: [] for identity in numbers}
    targets = {mark.id: [] for mark in marks}
    for first, last in edges:
        if first not in numbers or last not in numbers:
            raise AppException(message="部分依赖任务不可见，无法保存模板", status_code=409)
        predecessors[last].append(numbers[first])
    for link in links:
        if link.task_id not in numbers:
            raise AppException(message="里程碑存在不可用的关联任务，请先调整关联", status_code=409)
        targets[link.milestone_id].append(numbers[link.task_id])
    dates = [to_local_datetime(value).date() for _, row in ordered if not tree.children.get(row.id)
             for value in (row.planned_start_at, row.planned_end_at) if value]
    dates.extend(mark.due_date for mark in marks)
    base = project.planned_start_date or min(dates, default=None)
    tasks = []
    for number, row in ordered:
        item = {"number": number, "task_name": row.task_name, "priority_code": row.priority_code,
                "estimated_hours": row.estimated_hours, "predecessors": sorted(predecessors[row.id])}
        for key, value in (("start", row.planned_start_at), ("end", row.planned_end_at)):
            local = None if tree.children.get(row.id) else to_local_datetime(value)
            item[key + "_day"] = (local.date() - base).days if local else None
            item[key + "_time"] = local.time() if local else None
        tasks.append(item)
    milestones = [{"title": m.title, "due_day": (m.due_date - base).days,
                   "acceptance_criteria": m.acceptance_criteria, "task_numbers": sorted(targets[m.id])} for m in marks]
    return checked_plan({"tasks": tasks, "milestones": milestones})


async def draft(scope, project_id):
    async with get_session_context() as session:
        project = await require_project(session, scope, project_id, lock=True)
        tree = TaskOutline(await project_task_repository.outline_rows(session, scope, project))
        edges = await dependency_repository.graph(session, project)
        marks = await milestone_repository.milestones(session, project)
        links = await milestone_repository.links(session, project, [m.id for m in marks], utc_now())
        plan = snapshot(project, tree, edges, marks, links)
        return {"org_id": project.org_id, "template_name": project.project_name[:125] + "模板",
                "is_active": True, "plan_config": plan.model_dump(mode="json")}


async def catalog(scope):
    async with get_session_context() as session:
        return await repo.catalog(session, scope)


async def require_template(session, org_id, identity, *, lock=False):
    row = await repo.get(session, org_id, identity, lock=lock)
    if not row:
        raise AppException(message="模板不存在或不属于当前组织", status_code=404)
    return row


async def detail(org_id, identity):
    async with get_session_context() as session:
        row = await require_template(session, org_id, identity)
        return row.model_dump(mode="json", include={
            "id", "org_id", "template_name", "is_active", "plan_config", "updated_at"})


def check_version(row, expected):
    if row.updated_at != expected:
        raise AppException(message="模板已变更，请刷新后重新选择", status_code=409)


async def save(org_id, user_id, identity, body):
    async with get_session_context() as session:
        row = None
        if identity:
            row = await require_template(session, org_id, identity, lock=True)
            check_version(row, body.updated_at)
        try:
            row = await repo.save(session, org_id, user_id, row, body)
            result = {"id": row.id}
            await session.commit()
            return result
        except IntegrityError as exc:
            await session.rollback()
            if getattr(exc.orig, "sqlstate", None) == "23505":
                raise AppException(message="当前组织已有同名模板", status_code=409) from exc
            raise


async def prepare(session, org_id, payload, plan):
    row = await require_template(session, org_id, payload["template_id"], lock=True)
    check_version(row, payload["template_updated_at"])
    if not row.is_active:
        raise AppException(message="模板已停用，请重新选择", status_code=409)
    start = plan["planned_start_date"]
    if not start:
        raise AppException(message="使用模板时请填写项目计划开始日期", status_code=422)
    definition = checked_plan(row.plan_config)
    parents = {task.number.rpartition(".")[0] for task in definition.tasks}
    offsets = [d for task in definition.tasks if task.number not in parents
               for d in (task.start_day, task.end_day) if d is not None]
    offsets.extend(m.due_day for m in definition.milestones)
    if offsets:
        try:
            start + timedelta(days=min(offsets))
            last = start + timedelta(days=max(0, max(offsets)))
        except OverflowError as exc:
            raise AppException(message="模板排期超出日期范围", status_code=422) from exc
        if not plan["planned_end_date"]:
            plan["planned_end_date"] = last
    return definition


async def generate(session, project, definition, user_id):
    start = project.planned_start_date
    audit = {"org_id": project.org_id, "created_by": user_id, "updated_by": user_id}
    now = utc_now()
    tasks, marks, links = {}, [], []

    def instant(day, clock):
        return datetime.combine(start + timedelta(days=day), clock, LOCAL_TIMEZONE) if day is not None else None

    for index, item in enumerate(definition.tasks, 1):
        parent = item.number.rpartition(".")[0]
        tasks[item.number] = ProjectTask(
            **audit, project_id=project.id, task_name=item.task_name, priority_code=item.priority_code,
            parent_task_id=tasks[parent].id if parent else None, sort_order=index,
            planned_start_at=instant(item.start_day, item.start_time), planned_end_at=instant(item.end_day, item.end_time),
            estimated_hours=item.estimated_hours, status_code="todo")
    for item in definition.tasks:
        links.extend(TaskDependency(**audit, task_id=tasks[item.number].id,
                                    predecessor_task_id=tasks[number].id, valid_from=now)
                     for number in item.predecessors)
    for item in definition.milestones:
        mark = ProjectMilestone(**audit, project_id=project.id, title=item.title, status_code="active",
                                due_date=start + timedelta(days=item.due_day), acceptance_criteria=item.acceptance_criteria)
        marks.append(mark)
        links.extend(MilestoneTask(**audit, milestone_id=mark.id, task_id=tasks[number].id, valid_from=now)
                     for number in item.task_numbers)
    await repo.generate(session, tasks.values(), marks, links)
