"""项目内任务编排；每次操作重新检查项目权限、组织和关联人员。"""
from pydantic import ValidationError
from datetime import timedelta

from app.core.exceptions import AppException
from app.framework.db.models import utc_now
from app.framework.datetime_local import local_now
from . import employee_self_repository as employees
from app.framework.db.session import get_session_context

from . import project_task_repository as repo
from . import milestone_repository
from . import project_spec_repository as spec_repo
from . import project_spec_service as spec_service
from .project_access_service import can_manage_project, current_employee, leads, require_project
from . import dependency_repository as dependencies
from .task_outline import TaskOutline, MAX_DEPTH, task_progress, progress_for
from . import access_repository
from .project_task_schemas import ProjectTaskBody, ProjectTaskPatch, task_choices


def dump_task(row, tags, people, projects=(), participant_ids=()):
    values = row.model_dump(mode="json")
    person = next((item for item in people if item["id"] == str(row.assignee_employee_id)), None)
    project = next((item for item in projects if item["id"] == str(row.project_id)), {})
    names = {item["id"]: item["full_name"] for item in people}
    employee_id = project.get("current_employee_id")
    related = employee_id and (str(row.assignee_employee_id) == employee_id or
                               any(str(identity) == employee_id for identity in participant_ids))
    return {**values, "progress_rate": task_progress(row), "can_update_status": bool(project.get("can_manage") or related), "tags": tags, "estimated_hours": float(row.estimated_hours),
            "actual_hours": float(row.actual_hours), "assignee_name": person["full_name"] if person else None,
            "project_name": project.get("project_name", ""), "org_name": project.get("org_name", ""),
            "participant_employee_ids": [str(identity) for identity in participant_ids],
            "participants": [{"employee_id": str(identity), "full_name": names.get(str(identity))} for identity in participant_ids]}


async def project_memberships(scope):
    """项目中心的员工视图只返回本人所属项目的基本信息。"""
    async with get_session_context() as session:
        employee = await current_employee(session, scope)
        if employee is None:
            return []
        projects = await repo.employee_projects(session, employee)
        return [{"id": str(p.id), "project_name": p.project_name, "project_no": p.project_no,
                 "status_code": p.status_code, "planned_end_date": p.planned_end_date,
                 "is_manager": leads(p, employee)} for p in projects]


async def _options(session, scope, project_id=None):
    projects = await repo.projects(session, scope)
    admin = repo.manages_projects(scope.user)
    employee = None if admin else await current_employee(session, scope)
    if admin:
        orgs = await access_repository.organizations(session, scope.user, scope.selected_org_id)
    else:
        orgs = await repo.organizations_for_projects(session, projects)
    org_names = {row["id"]: row["org_name"] for row in orgs}
    org_ids = {row.org_id for row in projects}
    members = await repo.member_ids_for_projects(session, projects)
    visible_people = {key for ids in members.values() for key in ids}
    people = []
    for org_id in sorted(org_ids, key=str):
        people.extend({**person, "org_id": str(org_id), "org_name": org_names.get(org_id, "")}
                      for person in await repo.employees(session, org_id) if admin or person["id"] in visible_people)
    return {"projects": [{"id": str(row.id), "project_name": row.project_name,
                          "org_id": str(row.org_id), "org_name": org_names.get(row.org_id, ""),
                          "can_manage": admin or leads(row, employee),
                          "current_employee_id": str(employee.id) if employee and row.org_id == employee.org_id else None,
                          "member_employee_ids": members.get(row.id, [])} for row in projects],
            "assignees": people, "tags": await repo.project_tags(session, scope, project_id),
            "statuses": task_choices("mini_project_task_status"),
            "priorities": task_choices("mini_project_task_priority")}


async def project_profile(scope, project_id):
    async with get_session_context() as session:
        project = await require_project(session, scope, project_id)
        profile = project.model_dump(mode="json", include={
            "project_no", "status_code", "phase_name", "priority_code", "manager_employee_id",
            "description", "goal", "planned_start_date", "planned_end_date", "actual_start_date", "actual_end_date",
        })
        profile["can_analyze"] = await can_manage_project(session, scope, project)
        return profile


async def task_options(scope, project_id=None):
    async with get_session_context() as session:
        if project_id is not None:
            await require_project(session, scope, project_id)
        return await _options(session, scope, project_id)


async def work_scope(session, scope, work_view):
    if work_view == "all":
        return {}
    bindings = await employees.current_binding(session, scope.user_id)
    employee = await employees.active_employee(session, bindings[0].employee_id) if len(bindings) == 1 else None
    if (employee is None or employee.org_id != bindings[0].org_id
            or employee.employment_status_code not in {"active", "probation"}):
        raise AppException(message="查看我的工作需要绑定唯一的在职员工账号", status_code=403)
    result = {"employee": employee}
    if work_view == "today":
        result["due_before"] = (local_now() + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    return result


async def task_insights(scope, project_id, task_id, work_view):
    async with get_session_context() as session:
        if task_id:
            if not project_id:
                raise AppException(message="查看单个任务需要指定项目", status_code=422)
            row = await collaboration_task(session, scope, project_id, task_id)
            return row.model_dump(mode="json", include={
                "id", "project_id", "status_code", "priority_code", "planned_start_at",
                "planned_end_at", "completed_at", "estimated_hours", "actual_hours",
            })
        if project_id:
            await require_project(session, scope, project_id)
        personal = await work_scope(session, scope, work_view)
        return await repo.summary(session, scope, project_id, **personal)


async def list_tasks(scope, project_id=None, *, work_view="all", **filters):
    async with get_session_context() as session:
        if project_id is not None:
            await require_project(session, scope, project_id)
        personal = await work_scope(session, scope, work_view)
        total, rows = await repo.page_tasks(session, scope, project_id, **filters, **personal)
        options = await _options(session, scope, project_id)
        tags = await repo.tags_for_tasks(session, None, [row.id for row in rows])
        participants = await repo.participants_for_tasks(session, None, [row.id for row in rows])
        grouped = {}
        for tag in tags:
            grouped.setdefault(tag.task_id, []).append(tag.tag_name)
        people_by_task = {}
        for participant in participants:
            people_by_task.setdefault(participant.task_id, []).append(participant.employee_id)
        return {**options, "items": [dump_task(row, grouped.get(row.id, []), options["assignees"], options["projects"], people_by_task.get(row.id, [])) for row in rows],
                "total": total, "page": filters["page"], "page_size": filters["page_size"],
                "summary": await repo.summary(session, scope, project_id, **personal)}


async def task_detail(scope, project_id, task_id):
    async with get_session_context() as session:
        project = await require_project(session, scope, project_id)
        row = await repo.task(session, project.org_id, project.id, task_id)
        if row is None:
            raise AppException(message="任务不存在或不属于当前项目", status_code=404)
        tags = await repo.tags_for_tasks(session, project.org_id, [row.id])
        people = await repo.employees(session, project.org_id)
        participants = await repo.participants_for_tasks(session, project.org_id, [row.id])
        admin = repo.manages_projects(scope.user)
        employee = None if admin else await current_employee(session, scope)
        result = dump_task(row, [tag.tag_name for tag in tags], people,
                           [{"id": str(project.id), "project_name": project.project_name,
                             "can_manage": admin or leads(project, employee),
                             "current_employee_id": str(employee.id) if employee and employee.org_id == project.org_id else None}],
                           [participant.employee_id for participant in participants])
        result["has_children"] = await repo.has_children(session, row)
        return result


async def collaboration_task(session, scope, project_id, task_id, *, manage=False):
    project = await require_project(session, scope, project_id, lock=manage, manage=manage)
    task = await repo.task(session, project.org_id, project.id, task_id)
    if task is None:
        raise AppException(message="任务不存在或不属于当前项目", status_code=404)
    return task


async def collaboration(scope, project_id, task_id, before=None):
    async with get_session_context() as session:
        task = await collaboration_task(session, scope, project_id, task_id)
        rows = await repo.activities(session, task, before, 31)
        result = {
            "activities": [{"id": str(row.id), "event_key": row.event_key, "content": row.content,
                            "actor_name": row.actor_name_snapshot, "created_at": row.created_at}
                           for row in rows[:30]],
            "has_more": len(rows) > 30,
        }
        if before is None:
            manager = spec_service.manager(scope.user)
            contracts = await spec_service.can_read_contract(session, scope.user, task)
            requirements = await spec_repo.task_requirements(session, task, manager, contracts)
            private_sources = {r.knowledge_version_id for r in requirements if r.knowledge_version_id and not r.is_shared}
            readable = {}
            if private_sources:
                project = await require_project(session, scope, project_id)
                _, readable = await spec_service.knowledge_sources(session, scope.user, project, private_sources)
            result["requirements"] = [
                {"requirement_no": item.requirement_no, "title": item.title,
                 "description": item.description, "acceptance_criteria": item.acceptance_criteria}
                for item in requirements if item.is_shared or not item.knowledge_version_id or item.knowledge_version_id in readable
            ]
            result.update(await task_links(session, task))
            items = await repo.subtasks(session, task)
            result["subtasks"] = [{"id": str(item.id), "title": item.title, "is_done": item.is_done}
                                  for item in items]
        return result


async def comment(scope, project_id, task_id, body):
    async with get_session_context() as session:
        task = await collaboration_task(session, scope, project_id, task_id)
        repo.record_activity(session, task, scope.user, "comment", body.content)
        await session.commit()


async def create_subtask(scope, project_id, task_id, body):
    async with get_session_context() as session:
        task = await collaboration_task(session, scope, project_id, task_id, manage=True)
        row = repo.add_subtask(session, task, body.title, scope.user_id)
        repo.record_activity(session, task, scope.user, "subtask_created", f"新增检查项「{row.title}」")
        await session.commit()


async def change_subtask(scope, project_id, task_id, subtask_id, body):
    async with get_session_context() as session:
        task = await collaboration_task(session, scope, project_id, task_id, manage=body is None)
        row = await repo.subtask(session, task, subtask_id)
        if row is None:
            raise AppException(message="检查项不存在或已删除", status_code=404)
        if body is None:
            repo.mark_deleted(session, row, scope.user_id, utc_now())
            action = "删除"
        elif body.is_done != row.is_done:
            repo.update_subtask(session, row, body.is_done, scope.user_id)
            action = "完成" if body.is_done else "重新打开"
        else:
            return
        repo.record_activity(session, task, scope.user, "subtask_changed", f"{action}检查项「{row.title}」")
        await session.commit()


def record_status(session, row, user, previous):
    if previous != row.status_code:
        labels = {item["value"]: item["label"] for item in task_choices("mini_project_task_status")}
        message = f"状态由「{labels.get(previous, previous)}」改为「{labels.get(row.status_code, row.status_code)}」"
        repo.record_activity(session, row, user, "status_changed", message)


async def task_links(session, task):
    result = {"predecessors": [], "successors": []}
    for link, first_name, first_status, last_name, last_status in await dependencies.neighbors(session, task):
        if link.task_id == task.id:
            key, identity, name, status = "predecessors", link.predecessor_task_id, first_name, first_status
        else:
            key, identity, name, status = "successors", link.task_id, last_name, last_status
        result[key].append({"id": str(identity), "task_name": name, "status_code": status})
    return result


STARTED = {"in_progress", "done"}


async def check_dependency_status(session, row, status):
    if status == row.status_code or (status not in STARTED and row.status_code != "done"):
        return
    for link, _, first, _, last in await dependencies.neighbors(session, row):
        if link.task_id == row.id and status in STARTED and first != "done":
            raise AppException(message="还有前置任务未完成，请先在任务详情核对依赖", status_code=409)
        if link.predecessor_task_id == row.id and status != "done" and last in STARTED:
            raise AppException(message="后置任务已开始，请先调整后置任务状态或解除依赖", status_code=409)


def check_dependency_graph(edges, predecessor_id, task_id):
    followers = {}
    for first, last in edges:
        followers.setdefault(first, set()).add(last)
    if task_id in followers.get(predecessor_id, ()):
        raise AppException(message="已存在该前置任务", status_code=409)
    pending, seen = [task_id], set()
    while pending:
        key = pending.pop()
        if key == predecessor_id:
            raise AppException(message="不能依赖自身或形成循环依赖", status_code=422)
        if key not in seen:
            seen.add(key)
            pending.extend(followers.get(key, ()))


async def change_dependency(scope, project_id, task_id, predecessor_id, *, remove=False):
    async with get_session_context() as session:
        project = await require_project(session, scope, project_id, lock=True, manage=True)
        task = await repo.task(session, project.org_id, project.id, task_id)
        first = await repo.task(session, project.org_id, project.id, predecessor_id)
        if not task or not first:
            raise AppException(message="任务不存在或不属于当前项目", status_code=404)
        if remove:
            rows = await dependencies.neighbors(session, task)
            link = next((row[0] for row in rows if row[0].task_id == task_id
                         and row[0].predecessor_task_id == predecessor_id), None)
            if not link:
                raise AppException(message="依赖已变更，请刷新任务详情", status_code=409)
            dependencies.close(session, link, scope.user_id, utc_now())
            action = "解除"
        else:
            if await repo.has_children(session, task) or await repo.has_children(session, first):
                raise AppException(message="只能在最末级任务之间建立依赖", status_code=422)
            check_dependency_graph(await dependencies.graph(session, project), predecessor_id, task_id)
            if first.status_code != "done" and task.status_code in STARTED:
                raise AppException(message="已开始的任务只能添加已完成的前置任务", status_code=409)
            dependencies.add(session, task, first, scope.user_id, utc_now())
            action = "添加"
        repo.record_activity(session, task, scope.user, "dependency_changed", f"{action}前置任务「{first.task_name}」")
        repo.record_activity(session, first, scope.user, "dependency_changed", f"{action}后置任务「{task.task_name}」")
        await session.commit()


async def gantt(scope, project_id):
    async with get_session_context() as session:
        project = await require_project(session, scope, project_id)
        tree = TaskOutline(await repo.outline_rows(session, scope, project))
        edges = await dependencies.graph(session, project)
        milestones = await milestone_repository.milestones(session, project)
        return {
            "items": tree.items, "can_manage": await can_manage_project(session, scope, project),
            "schedule": {str(key): row.model_dump(mode="json", include={
                "planned_start_at", "planned_end_at", "updated_at",
            }) for key, row in tree.tasks.items() if not tree.children.get(key)},
            "dependencies": [{"from_id": first, "to_id": last} for first, last in edges
                             if first in tree.tasks and last in tree.tasks],
            "milestones": [row.model_dump(mode="json", include={"id", "title", "due_date", "status_code"})
                           for row in milestones],
        }


async def shift_schedule(scope, project_id, task_id, body):
    async with get_session_context() as session:
        project = await require_project(session, scope, project_id, lock=True, manage=True)
        row = await repo.task(session, project.org_id, project.id, task_id)
        if row is None:
            raise AppException(message="任务不存在或不属于当前项目", status_code=404)
        if row.updated_at != body.updated_at:
            raise AppException(message="任务已变更，请刷新甘特图后重试", status_code=409)
        if await repo.has_children(session, row):
            raise AppException(message="父任务按下级汇总，请调整最末级任务", status_code=409)
        if not row.planned_start_at or not row.planned_end_at:
            raise AppException(message="请先补全计划开始和完成时间", status_code=422)
        delta = timedelta(days=body.days)
        try:
            start, end = row.planned_start_at + delta, row.planned_end_at + delta
        except OverflowError as exc:
            raise AppException(message="排期超出可用日期范围", status_code=422) from exc
        repo.reschedule(session, row, start, end, scope.user_id)
        repo.record_activity(session, row, scope.user, "rescheduled", f"甘特图调整排期，整体移动 {body.days:+d} 天")
        await session.commit()


async def task_outline(scope, project_id):
    async with get_session_context() as session:
        project = await require_project(session, scope, project_id)
        tree = TaskOutline(await repo.outline_rows(session, scope, project))
        return {"items": tree.items, "revision": tree.revision, "max_depth": MAX_DEPTH,
                "can_manage": await can_manage_project(session, scope, project)}


async def check_split(session, project, parent):
    if parent and await spec_repo.task_in_use(session, project, parent):
        raise AppException(message="请先调整需求关联再分解任务", status_code=409)
    if parent and await dependencies.linked(session, project, parent):
        raise AppException(message="请先解除任务依赖再分解", status_code=409)
    if parent and await milestone_repository.linked_task(session, project, parent):
        raise AppException(message="该任务已关联里程碑，请先调整里程碑关联再分解", status_code=409)


async def move_task(scope, project_id, task_id, body):
    async with get_session_context() as session:
        project = await require_project(session, scope, project_id, lock=True, manage=True)
        tree = TaskOutline(await repo.outline_rows(session, scope, project))
        order = tree.move_order(task_id, body)
        await check_split(session, project, body.parent_task_id)
        if order == tree.children[body.parent_task_id]:
            return
        for index, key in enumerate(order, 1):
            repo.position_task(session, tree.tasks[key], body.parent_task_id, index, scope.user_id)
        repo.record_activity(session, tree.tasks[task_id], scope.user, "moved", "调整了任务层级或顺序")
        await session.commit()


async def save_task(scope, project_id, task_id, body: ProjectTaskBody | ProjectTaskPatch, *,
                    parent_id=None, requirement_id=None, requirement_version=None):
    async with get_session_context() as session:
        project = await require_project(session, scope, project_id, lock=True)
        admin = repo.manages_projects(scope.user)
        employee = None if admin else await current_employee(session, scope)
        manages = admin or leads(project, employee)
        if not manages and (not isinstance(body, ProjectTaskPatch) or body.model_fields_set != {"status_code"}):
            raise AppException("仅项目负责人或授权管理人员可编辑任务", status_code=403)
        if requirement_id is not None:
            if task_id or parent_id:
                raise AppException(message="请从需求新建独立任务", status_code=422)
            requirement = await spec_service.editable_requirement(
                session, scope, project, requirement_id, requirement_version)
            links = await spec_repo.task_links(session, project, [requirement.id])
            if len(links) >= 500:
                raise AppException(message="单条需求最多关联 500 个任务", status_code=422)
        row = await repo.task(session, project.org_id, project.id, task_id) if task_id else None
        if task_id and row is None:
            raise AppException(message="任务不存在或不属于当前项目", status_code=404)
        current_participants = await repo.participants_for_tasks(session, project.org_id, [row.id]) if row else []
        previous_ids = {item.employee_id for item in current_participants}
        if not manages and (not employee or employee.org_id != project.org_id or not row or
                            (employee.id != row.assignee_employee_id and employee.id not in previous_ids)):
            raise AppException("只能修改本人负责或参与的任务状态", status_code=403)
        current_tags = await repo.tags_for_tasks(session, project.org_id, [row.id]) if row else []
        requested_rate = body.progress_rate
        if isinstance(body, ProjectTaskPatch):
            if row is None:
                raise AppException(message="局部修改必须指定已有任务", status_code=422)
            scalar_fields = set(ProjectTaskBody.model_fields) - {"tags", "participant_employee_ids"}
            values = {**row.model_dump(include=scalar_fields), "tags": [item.tag_name for item in current_tags],
                      "participant_employee_ids": [item.employee_id for item in current_participants],
                      **body.model_dump(exclude_unset=True)}
            try:
                body = ProjectTaskBody.model_validate(values)
            except ValidationError as error:
                message = error.errors()[0]["msg"].removeprefix("Value error, ")
                raise AppException(message=message, status_code=422) from error
        participant_ids = body.participant_employee_ids if "participant_employee_ids" in body.model_fields_set else [item.employee_id for item in current_participants]
        people = await repo.employees(session, project.org_id)
        if body.assignee_employee_id and (row is None or row.assignee_employee_id != body.assignee_employee_id):
            if not any(item["id"] == str(body.assignee_employee_id) and item["employment_status_code"] == "active" for item in people):
                raise AppException(message="负责人必须是项目所属组织的在职人员", status_code=422)
            if not await repo.is_project_member(session, project, body.assignee_employee_id):
                raise AppException(message="负责人必须是该项目的成员", status_code=422)
        if not admin:
            for identity in set(participant_ids) - previous_ids:
                if not await repo.is_project_member(session, project, identity):
                    raise AppException("请从当前项目成员中选择参与者", status_code=422)
        active_people = {item["id"] for item in people if item["employment_status_code"] == "active"}
        if any(str(identity) not in active_people for identity in set(participant_ids) - previous_ids):
            raise AppException(message="参与者必须是项目所属组织的在职人员", status_code=422)
        values = body.model_dump(exclude={"tags", "participant_employee_ids"})
        previous_rate = task_progress(row) if row else 0
        previous_hours = row.actual_hours if row else 0
        values["progress_rate"] = progress_for(values["status_code"], requested_rate, previous_rate)
        if row:
            await check_dependency_status(session, row, values["status_code"])
        if row and (previous_rate != values["progress_rate"] or any(getattr(row, key) != values[key] for key in ("status_code", "estimated_hours", "actual_hours"))):
            if await repo.has_children(session, row):
                raise AppException(message="父任务按下级汇总，请在最末级任务修改状态和工时", status_code=409)
        if parent_id is not None:
            if row is not None:
                raise AppException(message="请通过移动操作调整上级任务", status_code=422)
            tree = TaskOutline(await repo.outline_rows(session, scope, project))
            tree.check_parent(parent_id)
            await check_split(session, project, parent_id)
            values["parent_task_id"] = parent_id
        previous = row.status_code if row else None
        changes = []
        if row:
            labels = {"task_name": "标题", "description": "说明", "priority_code": "优先级",
                      "assignee_employee_id": "负责人", "planned_start_at": "计划开始",
                      "planned_end_at": "计划完成", "estimated_hours": "预计工时", "actual_hours": "实际工时"}
            changes = [label for key, label in labels.items() if getattr(row, key) != values[key]]
            if previous_ids != set(participant_ids):
                changes.append("参与者")
            if {item.tag_name for item in current_tags} != set(body.tags):
                changes.append("标签")
        row = await repo.save(session, project, row, values, body.tags, scope.user_id,
                              participant_ids=participant_ids, current_tags=current_tags)
        if previous is None:
            if requirement_id is not None:
                wanted = {link.task_id for link in links} | {row.id}
                await spec_repo.save_requirement(session, requirement, {}, links, wanted, scope.user_id, utc_now())
            repo.record_activity(session, row, scope.user, "created", "创建了任务")
        else:
            record_status(session, row, scope.user, previous)
            if changes:
                repo.record_activity(session, row, scope.user, "updated", "更新了" + "、".join(changes))
        if previous_rate != task_progress(row) or previous_hours != row.actual_hours:
            repo.record_activity(session, row, scope.user, "progress",
                f"进度 {previous_rate}% → {task_progress(row)}%，累计工时 {previous_hours} → {row.actual_hours} 小时")
        result = dump_task(row, body.tags, people,
                           [{"id": str(project.id), "project_name": getattr(project, "project_name", ""), "can_manage": manages,
                             "current_employee_id": str(employee.id) if employee else None}], participant_ids)
        await session.commit()
        return result


async def delete_task(scope, project_id, task_id):
    async with get_session_context() as session:
        project = await require_project(session, scope, project_id, lock=True, manage=True)
        row = await repo.task(session, project.org_id, project.id, task_id)
        if row is None:
            raise AppException(message="任务不存在或不属于当前项目", status_code=404)
        if await repo.has_children(session, row):
            raise AppException(message="请先移动或删除全部下级任务", status_code=409)
        if await dependencies.linked(session, project, row.id):
            raise AppException(message="请先解除该任务的前置和后置依赖", status_code=409)
        if await spec_repo.task_in_use(session, project, row.id):
            raise AppException(message="请先调整需求关联再删除任务", status_code=409)
        await repo.remove(session, project, row, scope.user_id)
        repo.record_activity(session, row, scope.user, "deleted", "删除了任务")
        await session.commit()
        return {"id": str(task_id)}
