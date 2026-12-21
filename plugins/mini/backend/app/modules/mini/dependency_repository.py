"""按已授权的项目和组织读取任务依赖，两端均校验项目归属。"""
from sqlalchemy import or_
from sqlalchemy.orm import aliased
from sqlmodel import select

from .models import ProjectTask, TaskDependency


def active_pairs(org_id, project_id, *columns):
    first = aliased(ProjectTask)
    last = aliased(ProjectTask)
    fields = columns or (TaskDependency, first.task_name, first.status_code, last.task_name, last.status_code)
    return select(*fields).select_from(TaskDependency).join(
        first, first.id == TaskDependency.predecessor_task_id,
    ).join(last, last.id == TaskDependency.task_id).where(
        TaskDependency.org_id == org_id, TaskDependency.valid_to.is_(None),
        first.org_id == org_id, last.org_id == org_id,
        first.project_id == project_id, last.project_id == project_id,
        first.deleted_at.is_(None), last.deleted_at.is_(None),
    )


def touches(identity):
    return or_(TaskDependency.task_id == identity, TaskDependency.predecessor_task_id == identity)


async def linked(session, project, identity):
    query = active_pairs(project.org_id, project.id, TaskDependency.id).where(touches(identity))
    return (await session.exec(query.limit(1))).first() is not None


async def graph(session, project):
    query = active_pairs(project.org_id, project.id, TaskDependency.predecessor_task_id, TaskDependency.task_id)
    return (await session.exec(query)).all()


async def neighbors(session, task):
    query = active_pairs(task.org_id, task.project_id).where(touches(task.id)).order_by(TaskDependency.id)
    return (await session.exec(query)).all()


def add(session, task, predecessor, user_id, now):
    session.add(TaskDependency(org_id=task.org_id, task_id=task.id, predecessor_task_id=predecessor.id,
                               valid_from=now, created_by=user_id, updated_by=user_id))


def close(session, link, user_id, now):
    link.valid_to = link.updated_at = now
    link.updated_by = user_id
    session.add(link)
