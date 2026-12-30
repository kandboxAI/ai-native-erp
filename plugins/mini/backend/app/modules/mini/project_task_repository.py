"""任务查询与写入；管理范围沿用经营授权，员工只看自己所属项目。"""
from sqlalchemy import func, or_
from sqlalchemy.orm import aliased, load_only
from sqlmodel import select

from app.auth.scope_filters import resolve_effective_data_scope, scoped_conditions
from app.core.exceptions import AppException
from app.framework.db.models import utc_now
from app.modules.masterdata.models import MdPerson
from app.modules.organization.models import SysOrg

from .task_outline import progress_for
from .employee_self_models import EmployeeUser
from .models import ProjectEmployee, ProjectSubtask, ProjectTask, ProjectTaskActivity, ProjectTaskTag, ProjectTaskParticipant, SampleEmployee, SampleProject


def manages_projects(user) -> bool:
    try:
        return resolve_effective_data_scope(user, "mini:access") in {"all", "organization", "department"}
    except AppException:
        return False


def member_project_ids(user):
    now = utc_now()
    return select(ProjectEmployee.project_id).join(EmployeeUser, (
        (EmployeeUser.employee_id == ProjectEmployee.employee_id) &
        (EmployeeUser.org_id == ProjectEmployee.org_id)
    )).join(SampleEmployee, SampleEmployee.id == ProjectEmployee.employee_id).where(
        ProjectEmployee.org_id == SampleProject.org_id, ProjectEmployee.deleted_at.is_(None),
        SampleEmployee.org_id == ProjectEmployee.org_id, SampleEmployee.deleted_at.is_(None),
        SampleEmployee.employment_status_code.in_(("active", "probation")),
        EmployeeUser.user_id == user.user_id, EmployeeUser.deleted_at.is_(None),
        EmployeeUser.valid_to.is_(None), EmployeeUser.valid_from <= now,
    ).correlate(SampleProject)


def visible_project_conditions(scope):
    if manages_projects(scope.user):
        return list(scoped_conditions(SampleProject, scope.user, "mini:access"))
    return [SampleProject.deleted_at.is_(None), SampleProject.id.in_(member_project_ids(scope.user))]


async def project(session, scope, project_id, *, lock=False):
    query = select(SampleProject).where(SampleProject.id == project_id, *visible_project_conditions(scope))
    if scope.selected_org_id is not None:
        query = query.where(SampleProject.org_id == scope.selected_org_id)
    return (await session.exec(query.with_for_update() if lock else query)).first()


def alive(model, org_id):
    return (model.org_id == org_id, model.deleted_at.is_(None))


async def task(session, org_id, project_id, task_id):
    return (await session.exec(select(ProjectTask).where(
        *alive(ProjectTask, org_id), ProjectTask.project_id == project_id,
        ProjectTask.id == task_id).with_for_update())).first()


async def employee_projects(session, employee):
    query = select(SampleProject).join(ProjectEmployee, ProjectEmployee.project_id == SampleProject.id).where(
        *alive(SampleProject, employee.org_id), *alive(ProjectEmployee, employee.org_id),
        ProjectEmployee.employee_id == employee.id,
    ).options(load_only(SampleProject.id, SampleProject.project_name, SampleProject.project_no,
                        SampleProject.status_code, SampleProject.org_id, SampleProject.planned_end_date,
                        SampleProject.manager_employee_id))
    return (await session.exec(query.order_by(SampleProject.project_name, SampleProject.id))).all()


async def projects(session, scope):
    query = select(SampleProject).where(*visible_project_conditions(scope))
    if scope.selected_org_id is not None:
        query = query.where(SampleProject.org_id == scope.selected_org_id)
    return list((await session.exec(query.order_by(SampleProject.project_name, SampleProject.id))).all())


async def member_ids_for_projects(session, projects):
    project_ids = [row.id for row in projects]
    if not project_ids:
        return {}
    rows = (await session.exec(select(ProjectEmployee.project_id, ProjectEmployee.employee_id).join(
        SampleProject, SampleProject.id == ProjectEmployee.project_id).join(
        SampleEmployee, SampleEmployee.id == ProjectEmployee.employee_id).where(
        ProjectEmployee.deleted_at.is_(None), ProjectEmployee.project_id.in_(project_ids),
        ProjectEmployee.org_id == SampleProject.org_id, SampleProject.deleted_at.is_(None),
        ProjectEmployee.org_id == SampleEmployee.org_id, SampleEmployee.deleted_at.is_(None)))).all()
    grouped = {project_id: [] for project_id in project_ids}
    for project_id, employee_id in rows:
        grouped[project_id].append(str(employee_id))
    return grouped


async def is_project_member(session, project, employee_id) -> bool:
    return (await session.exec(select(ProjectEmployee.id).where(
        ProjectEmployee.project_id == project.id, ProjectEmployee.org_id == project.org_id,
        ProjectEmployee.employee_id == employee_id, ProjectEmployee.deleted_at.is_(None)))).first() is not None


async def organizations_for_projects(session, projects):
    """只取已可见项目所属组织的名称，不按经营权限重算数据范围。"""
    org_ids = {row.org_id for row in projects}
    if not org_ids:
        return []
    query = select(SysOrg.id, SysOrg.org_name).where(
        SysOrg.id.in_(org_ids), SysOrg.deleted_at.is_(None), SysOrg.is_active.is_(True))
    return [{"id": identity, "org_name": name}
            for identity, name in (await session.exec(query.order_by(SysOrg.org_name, SysOrg.id))).all()]


async def employees(session, org_id):
    # 本模块人员名册与主数据的只读字段契约：仅姓名和人员编号，不读取证件、银行等信息。
    query = select(SampleEmployee.id, SampleEmployee.employee_no, SampleEmployee.employment_status_code, MdPerson.full_name).join(
        MdPerson, MdPerson.party_id == SampleEmployee.party_id).where(
        *alive(SampleEmployee, org_id), MdPerson.deleted_at.is_(None)).order_by(SampleEmployee.employee_no)
    return [{"id": str(identity), "employee_no": number, "employment_status_code": status, "full_name": name}
            for identity, number, status, name in (await session.exec(query)).all()]


def participant_condition(employee_id):
    return select(ProjectTaskParticipant.id).where(
        ProjectTaskParticipant.task_id == ProjectTask.id,
        ProjectTaskParticipant.org_id == ProjectTask.org_id,
        ProjectTaskParticipant.employee_id == employee_id,
        ProjectTaskParticipant.deleted_at.is_(None)).exists()


def leaf_condition():
    child = aliased(ProjectTask)
    return ~select(child.id).where(
        child.parent_task_id == ProjectTask.id, child.project_id == ProjectTask.project_id,
        child.org_id == ProjectTask.org_id, child.deleted_at.is_(None),
    ).exists()


async def has_children(session, row):
    return (await session.exec(select(ProjectTask.id).where(
        *alive(ProjectTask, row.org_id), ProjectTask.project_id == row.project_id,
        ProjectTask.parent_task_id == row.id).limit(1))).first() is not None


async def outline_rows(session, scope, project):
    query = select(ProjectTask).options(load_only(
        ProjectTask.id, ProjectTask.org_id, ProjectTask.parent_task_id, ProjectTask.sort_order,
        ProjectTask.task_name, ProjectTask.status_code, ProjectTask.priority_code, ProjectTask.assignee_employee_id,
        ProjectTask.planned_start_at, ProjectTask.planned_end_at, ProjectTask.updated_at,
        ProjectTask.estimated_hours, ProjectTask.actual_hours, ProjectTask.progress_rate,
    )).join(SampleProject, SampleProject.id == ProjectTask.project_id).where(
        *task_conditions(scope, project.id, leaves=False), ProjectTask.org_id == project.org_id,
    ).order_by(ProjectTask.sort_order, ProjectTask.id)
    return (await session.exec(query)).all()


def reschedule(session, row, start, end, user_id):
    row.planned_start_at, row.planned_end_at = start, end
    row.updated_by, row.updated_at = user_id, utc_now()
    session.add(row)


def position_task(session, row, parent_id, order, user_id):
    if (row.parent_task_id, row.sort_order) != (parent_id, order):
        row.parent_task_id, row.sort_order = parent_id, order
        row.updated_by, row.updated_at = user_id, utc_now()
        session.add(row)


def task_conditions(scope, project_id=None, *, employee=None, due_before=None, leaves=True):
    if manages_projects(scope.user):
        conditions = [*scoped_conditions(ProjectTask, scope.user, "mini:access"),
                      *scoped_conditions(SampleProject, scope.user, "mini:access"),
                      ProjectTask.org_id == SampleProject.org_id]
    else:
        conditions = [ProjectTask.deleted_at.is_(None), *visible_project_conditions(scope),
                      ProjectTask.org_id == SampleProject.org_id]
    if scope.selected_org_id is not None:
        conditions.append(ProjectTask.org_id == scope.selected_org_id)
    if project_id is not None:
        conditions.append(ProjectTask.project_id == project_id)
    if leaves:
        conditions.append(leaf_condition())
    if employee is not None:
        conditions.extend([
            ProjectTask.org_id == employee.org_id,
            or_(ProjectTask.assignee_employee_id == employee.id, participant_condition(employee.id)),
        ])
    if due_before is not None:
        conditions.extend([ProjectTask.planned_end_at < due_before,
                           ProjectTask.status_code.not_in(("done", "cancelled"))])
    return conditions


async def page_tasks(session, scope, project_id=None, *, page, page_size, keyword=None, status_code=None,
                     priority_code=None, assignee_employee_id=None, tag=None, employee=None, due_before=None):
    conditions = task_conditions(scope, project_id, employee=employee, due_before=due_before)
    if keyword:
        escaped = keyword.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        conditions.append(ProjectTask.task_name.ilike(f"%{escaped}%", escape="\\"))
    if status_code:
        conditions.append(ProjectTask.status_code == status_code)
    if priority_code:
        conditions.append(ProjectTask.priority_code == priority_code)
    if assignee_employee_id:
        conditions.append(ProjectTask.assignee_employee_id == assignee_employee_id)
    if tag:
        conditions.append(select(ProjectTaskTag.id).where(
            ProjectTaskTag.org_id == ProjectTask.org_id, ProjectTaskTag.deleted_at.is_(None), ProjectTaskTag.task_id == ProjectTask.id,
            ProjectTaskTag.tag_name == tag).exists())
    total = (await session.exec(select(func.count()).select_from(ProjectTask).join(
        SampleProject, SampleProject.id == ProjectTask.project_id).where(*conditions))).one()
    order = [ProjectTask.created_at.desc(), ProjectTask.id.desc()]
    if due_before is not None:
        order.insert(0, ProjectTask.planned_end_at)
    rows = list((await session.exec(select(ProjectTask).join(
        SampleProject, SampleProject.id == ProjectTask.project_id).where(*conditions).order_by(
        *order).offset((page - 1) * page_size).limit(page_size))).all())
    return total, rows


async def tags_for_tasks(session, org_id, task_ids):
    if not task_ids:
        return []
    query = select(ProjectTaskTag).join(ProjectTask, ProjectTask.id == ProjectTaskTag.task_id).where(
        ProjectTaskTag.deleted_at.is_(None), ProjectTaskTag.task_id.in_(task_ids),
        ProjectTaskTag.org_id == ProjectTask.org_id, ProjectTask.deleted_at.is_(None))
    if org_id is not None:
        query = query.where(ProjectTaskTag.org_id == org_id)
    return list((await session.exec(query.order_by(ProjectTaskTag.tag_name))).all())


async def project_counts(session, scope):
    query = select(ProjectTask.project_id, func.count(),
                   func.count().filter(ProjectTask.status_code == "done")).join(
        SampleProject, SampleProject.id == ProjectTask.project_id,
    ).where(*task_conditions(scope)).group_by(ProjectTask.project_id)
    return {str(identity): (total, done) for identity, total, done in (await session.exec(query)).all()}


async def summary(session, scope, project_id=None, *, employee=None, due_before=None):
    rows = (await session.exec(select(ProjectTask.status_code, func.count(),
        func.sum(ProjectTask.estimated_hours), func.sum(ProjectTask.actual_hours), func.sum(ProjectTask.progress_rate)).join(
        SampleProject, SampleProject.id == ProjectTask.project_id).where(
        *task_conditions(scope, project_id, employee=employee, due_before=due_before)).group_by(ProjectTask.status_code))).all()
    status_counts = {status: count for status, count, *_ in rows}
    total = sum(status_counts.values())
    points = sum(100 * count if status == "done" else progress if status in {"blocked", "in_progress"} else 0
                 for status, count, _, _, progress in rows)
    return {"total": total, "progress_rate": round(points / total, 1) if total else 0,
            "done": status_counts.get("done", 0),
            "status_counts": status_counts,
            "estimated_hours": float(sum(estimated for _, _, estimated, _, _ in rows)),
            "actual_hours": float(sum(actual for _, _, _, actual, _ in rows))}


async def project_tags(session, scope, project_id=None):
    query = select(ProjectTaskTag.tag_name).join(ProjectTask, ProjectTask.id == ProjectTaskTag.task_id).join(
        SampleProject, SampleProject.id == ProjectTask.project_id).where(
        ProjectTaskTag.deleted_at.is_(None), ProjectTaskTag.org_id == ProjectTask.org_id,
        *task_conditions(scope, project_id)).distinct().order_by(ProjectTaskTag.tag_name)
    return list((await session.exec(query)).all())


async def participants_for_tasks(session, org_id, task_ids):
    if not task_ids:
        return []
    query = select(ProjectTaskParticipant).join(ProjectTask, ProjectTask.id == ProjectTaskParticipant.task_id).where(
        ProjectTaskParticipant.deleted_at.is_(None), ProjectTaskParticipant.task_id.in_(task_ids),
        ProjectTaskParticipant.org_id == ProjectTask.org_id, ProjectTask.deleted_at.is_(None))
    if org_id is not None:
        query = query.where(ProjectTaskParticipant.org_id == org_id)
    return list((await session.exec(query.order_by(ProjectTaskParticipant.created_at, ProjectTaskParticipant.id))).all())


async def subtasks(session, task):
    query = select(ProjectSubtask).where(
        *alive(ProjectSubtask, task.org_id), ProjectSubtask.task_id == task.id,
    ).order_by(ProjectSubtask.id)
    return (await session.exec(query)).all()


async def activities(session, task, before, limit):
    query = select(ProjectTaskActivity).where(
        ProjectTaskActivity.task_id == task.id, ProjectTaskActivity.org_id == task.org_id,
    )
    if before:
        query = query.where(ProjectTaskActivity.id < before)
    return (await session.exec(query.order_by(ProjectTaskActivity.id.desc()).limit(limit))).all()


def record_activity(session, task, user, event_key, content):
    session.add(ProjectTaskActivity(
        task_id=task.id, org_id=task.org_id, event_key=event_key, content=content,
        created_by=user.user_id, actor_name_snapshot=user.display_name,
    ))


def add_subtask(session, task, title, user_id):
    row = ProjectSubtask(task_id=task.id, org_id=task.org_id, title=title,
                         created_by=user_id, updated_by=user_id)
    session.add(row)
    return row


async def subtask(session, task, identity):
    query = select(ProjectSubtask).where(
        *alive(ProjectSubtask, task.org_id), ProjectSubtask.task_id == task.id,
        ProjectSubtask.id == identity,
    )
    return (await session.exec(query.with_for_update())).first()


def update_subtask(session, row, is_done, user_id):
    row.is_done = is_done
    row.updated_by = user_id
    row.updated_at = utc_now()
    session.add(row)


def apply_task_status(row, status_code, user_id, now):
    """写入任务状态，并按进入或离开已完成维护实际完成时间。"""
    previous = row.status_code
    row.status_code = status_code
    row.progress_rate = progress_for(status_code, None, row.progress_rate)
    if status_code != "done":
        row.completed_at = None
    elif previous != "done" or row.completed_at is None:
        row.completed_at = now
    row.updated_at, row.updated_by = now, user_id


async def set_status(session, row, status_code, user_id):
    apply_task_status(row, status_code, user_id, utc_now())
    session.add(row)
    await session.flush()
    return row


async def save(session, project, row, values, tags, user_id, *, participant_ids=None, current_tags=None):
    now = utc_now()
    if row is None:
        row = ProjectTask(org_id=project.org_id, project_id=project.id, created_by=user_id)
    status_code = values.get("status_code", row.status_code)
    for key, value in values.items():
        if key != "status_code":
            setattr(row, key, value)
    apply_task_status(row, status_code, user_id, now)
    session.add(row)
    await session.flush()
    if current_tags is None:
        current_tags = await tags_for_tasks(session, project.org_id, [row.id])
    for item in current_tags:
        if item.tag_name not in tags:
            mark_deleted(session, item, user_id, now)
    existing = {item.tag_name for item in current_tags}
    for name in tags:
        if name not in existing:
            session.add(ProjectTaskTag(org_id=project.org_id, task_id=row.id, tag_name=name,
                                       created_by=user_id, updated_by=user_id))
    if participant_ids is not None:
        current_people = await participants_for_tasks(session, project.org_id, [row.id])
        existing_people = {item.employee_id for item in current_people}
        for item in current_people:
            if item.employee_id not in participant_ids:
                mark_deleted(session, item, user_id, now)
        for employee_id in participant_ids:
            if employee_id not in existing_people:
                session.add(ProjectTaskParticipant(org_id=project.org_id, task_id=row.id, employee_id=employee_id,
                                                   created_by=user_id, updated_by=user_id))
    await session.flush()
    return row


def mark_deleted(session, row, user_id, now):
    row.deleted_at, row.deleted_by = now, user_id
    row.updated_at, row.updated_by = now, user_id
    session.add(row)


async def remove(session, project, row, user_id):
    now = utc_now()
    for tag in await tags_for_tasks(session, project.org_id, [row.id]):
        mark_deleted(session, tag, user_id, now)
    for participant in await participants_for_tasks(session, project.org_id, [row.id]):
        mark_deleted(session, participant, user_id, now)
    mark_deleted(session, row, user_id, now)
