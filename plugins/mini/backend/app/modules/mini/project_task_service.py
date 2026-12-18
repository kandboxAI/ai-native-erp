"""项目内任务编排；每次操作重新检查项目权限、组织和关联人员。"""
from pydantic import ValidationError
from app.core.exceptions import AppException
from app.framework.db.session import get_session_context

from . import project_task_repository as repo
from . import access_repository
from .project_task_schemas import ProjectTaskBody, ProjectTaskPatch, task_choices


async def require_project(session, scope, project_id, *, lock=False):
    project = await repo.project(session, scope, project_id, lock=lock)
    if project is None:
        raise AppException(message="项目不存在或不在当前授权数据范围内", status_code=404)
    return project


def dump_task(row, tags, people, projects=(), participant_ids=()):
    values = row.model_dump(mode="json")
    person = next((item for item in people if item["id"] == str(row.assignee_employee_id)), None)
    project = next((item for item in projects if item["id"] == str(row.project_id)), {})
    names = {item["id"]: item["full_name"] for item in people}
    return {**values, "tags": tags, "estimated_hours": float(row.estimated_hours),
            "actual_hours": float(row.actual_hours), "assignee_name": person["full_name"] if person else None,
            "project_name": project.get("project_name", ""), "org_name": project.get("org_name", ""),
            "participant_employee_ids": [str(identity) for identity in participant_ids],
            "participants": [{"employee_id": str(identity), "full_name": names.get(str(identity))} for identity in participant_ids]}


async def _options(session, scope, project_id=None):
    projects = await repo.projects(session, scope)
    if repo.manages_projects(scope.user):
        orgs = await access_repository.organizations(session, scope.user, scope.selected_org_id)
    else:
        orgs = await repo.organizations_for_projects(session, projects)
    org_names = {row["id"]: row["org_name"] for row in orgs}
    org_ids = {row.org_id for row in projects}
    people = []
    for org_id in sorted(org_ids, key=str):
        people.extend({**person, "org_id": str(org_id), "org_name": org_names.get(org_id, "")}
                      for person in await repo.employees(session, org_id))
    members = await repo.member_ids_for_projects(session, projects)
    return {"projects": [{"id": str(row.id), "project_name": row.project_name,
                          "org_id": str(row.org_id), "org_name": org_names.get(row.org_id, ""),
                          "member_employee_ids": members.get(row.id, [])} for row in projects],
            "assignees": people, "tags": await repo.project_tags(session, scope, project_id),
            "statuses": task_choices("mini_project_task_status"),
            "priorities": task_choices("mini_project_task_priority")}


async def task_options(scope, project_id=None):
    async with get_session_context() as session:
        if project_id is not None:
            await require_project(session, scope, project_id)
        return await _options(session, scope, project_id)


async def list_tasks(scope, project_id=None, **filters):
    async with get_session_context() as session:
        if project_id is not None:
            await require_project(session, scope, project_id)
        total, rows = await repo.page_tasks(session, scope, project_id, **filters)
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
                "summary": await repo.summary(session, scope, project_id)}


async def task_detail(scope, project_id, task_id):
    async with get_session_context() as session:
        project = await require_project(session, scope, project_id)
        row = await repo.task(session, project.org_id, project.id, task_id)
        if row is None:
            raise AppException(message="任务不存在或不属于当前项目", status_code=404)
        tags = await repo.tags_for_tasks(session, project.org_id, [row.id])
        people = await repo.employees(session, project.org_id)
        participants = await repo.participants_for_tasks(session, project.org_id, [row.id])
        return dump_task(row, [tag.tag_name for tag in tags], people,
                         [{"id": str(project.id), "project_name": project.project_name}],
                         [participant.employee_id for participant in participants])


async def save_task(scope, project_id, task_id, body: ProjectTaskBody | ProjectTaskPatch):
    if not repo.manages_projects(scope.user) and (
            not isinstance(body, ProjectTaskPatch) or body.model_fields_set != {"status_code"}):
        raise AppException(message="只能修改任务状态", status_code=403)
    async with get_session_context() as session:
        project = await require_project(session, scope, project_id, lock=True)
        row = await repo.task(session, project.org_id, project.id, task_id) if task_id else None
        if task_id and row is None:
            raise AppException(message="任务不存在或不属于当前项目", status_code=404)
        current_participants = await repo.participants_for_tasks(session, project.org_id, [row.id]) if row else []
        previous_ids = {item.employee_id for item in current_participants}
        if isinstance(body, ProjectTaskPatch):
            if row is None:
                raise AppException(message="局部修改必须指定已有任务", status_code=422)
            current_tags = await repo.tags_for_tasks(session, project.org_id, [row.id])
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
        active_people = {item["id"] for item in people if item["employment_status_code"] == "active"}
        if any(str(identity) not in active_people for identity in set(participant_ids) - previous_ids):
            raise AppException(message="参与者必须是项目所属组织的在职人员", status_code=422)
        values = body.model_dump(exclude={"tags", "participant_employee_ids"})
        row = await repo.save(session, project, row, values, body.tags, scope.user_id, participant_ids=participant_ids)
        result = dump_task(row, body.tags, people,
                           [{"id": str(project.id), "project_name": getattr(project, "project_name", "")}], participant_ids)
        await session.commit()
        return result


async def delete_task(scope, project_id, task_id):
    async with get_session_context() as session:
        project = await require_project(session, scope, project_id, lock=True)
        row = await repo.task(session, project.org_id, project.id, task_id)
        if row is None:
            raise AppException(message="任务不存在或不属于当前项目", status_code=404)
        await repo.remove(session, project, row, scope.user_id)
        await session.commit()
        return {"id": str(task_id)}
