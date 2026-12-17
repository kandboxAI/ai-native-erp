"""任务查询与写入；所有查询限定已授权项目的组织并过滤软删除。"""
from sqlalchemy import func
from sqlmodel import select

from app.auth.scope_filters import scoped_conditions
from app.framework.db.models import utc_now
from app.modules.masterdata.models import MdPerson

from .models import ProjectTask, ProjectTaskTag, ProjectTaskParticipant, SampleEmployee, SampleProject


async def project(session, scope, project_id, *, lock=False):
    query = select(SampleProject).where(
        SampleProject.id == project_id, *scoped_conditions(SampleProject, scope.user, "mini:access"))
    if scope.selected_org_id is not None:
        query = query.where(SampleProject.org_id == scope.selected_org_id)
    return (await session.exec(query.with_for_update() if lock else query)).first()


def alive(model, org_id):
    return (model.org_id == org_id, model.deleted_at.is_(None))


async def task(session, org_id, project_id, task_id):
    return (await session.exec(select(ProjectTask).where(
        *alive(ProjectTask, org_id), ProjectTask.project_id == project_id,
        ProjectTask.id == task_id).with_for_update())).first()


async def projects(session, scope):
    query = select(SampleProject).where(*scoped_conditions(SampleProject, scope.user, "mini:access"))
    if scope.selected_org_id is not None:
        query = query.where(SampleProject.org_id == scope.selected_org_id)
    return list((await session.exec(query.order_by(SampleProject.project_name, SampleProject.id))).all())


async def employees(session, org_id):
    # 本模块人员名册与主数据的只读字段契约：仅姓名和人员编号，不读取证件、银行等信息。
    query = select(SampleEmployee.id, SampleEmployee.employee_no, SampleEmployee.employment_status_code, MdPerson.full_name).join(
        MdPerson, MdPerson.party_id == SampleEmployee.party_id).where(
        *alive(SampleEmployee, org_id), MdPerson.deleted_at.is_(None)).order_by(SampleEmployee.employee_no)
    return [{"id": str(identity), "employee_no": number, "employment_status_code": status, "full_name": name}
            for identity, number, status, name in (await session.exec(query)).all()]


def task_conditions(scope, project_id=None):
    conditions = [*scoped_conditions(ProjectTask, scope.user, "mini:access"),
                  *scoped_conditions(SampleProject, scope.user, "mini:access"),
                  ProjectTask.org_id == SampleProject.org_id]
    if scope.selected_org_id is not None:
        conditions.append(ProjectTask.org_id == scope.selected_org_id)
    if project_id is not None:
        conditions.append(ProjectTask.project_id == project_id)
    return conditions


async def page_tasks(session, scope, project_id=None, *, page, page_size, keyword=None, status_code=None,
                     priority_code=None, assignee_employee_id=None, tag=None):
    conditions = task_conditions(scope, project_id)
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
    rows = list((await session.exec(select(ProjectTask).join(
        SampleProject, SampleProject.id == ProjectTask.project_id).where(*conditions).order_by(
        ProjectTask.created_at.desc(), ProjectTask.id.desc()).offset((page - 1) * page_size).limit(page_size))).all())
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


async def summary(session, scope, project_id=None):
    rows = (await session.exec(select(ProjectTask.status_code, func.count(),
        func.sum(ProjectTask.estimated_hours), func.sum(ProjectTask.actual_hours)).join(
        SampleProject, SampleProject.id == ProjectTask.project_id).where(
        *task_conditions(scope, project_id)).group_by(ProjectTask.status_code))).all()
    return {"total": sum(count for _, count, _, _ in rows),
            "done": sum(count for status, count, _, _ in rows if status == "done"),
            "estimated_hours": float(sum(estimated for _, _, estimated, _ in rows)),
            "actual_hours": float(sum(actual for _, _, _, actual in rows))}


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


async def save(session, project, row, values, tags, user_id, *, participant_ids=None):
    now = utc_now()
    if row is None:
        row = ProjectTask(org_id=project.org_id, project_id=project.id, created_by=user_id)
    previous_status = row.status_code
    for key, value in values.items():
        setattr(row, key, value)
    if row.status_code != "done":
        row.completed_at = None
    elif previous_status != "done" or row.completed_at is None:
        row.completed_at = now
    row.updated_at, row.updated_by = now, user_id
    session.add(row)
    await session.flush()
    current = await tags_for_tasks(session, project.org_id, [row.id])
    for item in current:
        if item.tag_name not in tags:
            mark_deleted(session, item, user_id, now)
    existing = {item.tag_name for item in current}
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
