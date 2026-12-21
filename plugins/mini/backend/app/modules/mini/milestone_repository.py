from sqlmodel import select

from .models import MilestoneTask, ProjectMilestone, ProjectTask, SampleProject
from .project_task_repository import alive, task_conditions


async def milestones(session, project):
    query = select(ProjectMilestone).where(
        *alive(ProjectMilestone, project.org_id), ProjectMilestone.project_id == project.id,
    ).order_by(ProjectMilestone.due_date, ProjectMilestone.id)
    return (await session.exec(query)).all()


async def links(session, project, milestone_ids, now):
    if not milestone_ids:
        return []
    query = select(MilestoneTask).join(ProjectMilestone, ProjectMilestone.id == MilestoneTask.milestone_id).where(
        *alive(ProjectMilestone, project.org_id), ProjectMilestone.project_id == project.id,
        MilestoneTask.org_id == project.org_id, MilestoneTask.milestone_id.in_(milestone_ids),
        MilestoneTask.valid_from <= now, MilestoneTask.valid_to.is_(None),
    )
    return (await session.exec(query)).all()


async def linked_task(session, project, task_id):
    query = select(MilestoneTask.id).join(ProjectMilestone, ProjectMilestone.id == MilestoneTask.milestone_id).where(
        *alive(ProjectMilestone, project.org_id), ProjectMilestone.project_id == project.id,
        MilestoneTask.org_id == project.org_id, MilestoneTask.task_id == task_id,
        MilestoneTask.valid_to.is_(None))
    return (await session.exec(query.limit(1))).first() is not None


async def tasks(session, scope, project, ids, *, lock=False):
    if not ids:
        return {}
    query = select(ProjectTask.id, ProjectTask.task_name, ProjectTask.status_code).join(
        SampleProject, SampleProject.id == ProjectTask.project_id,
    ).where(*task_conditions(scope, project.id), ProjectTask.org_id == project.org_id,
            ProjectTask.id.in_(ids)).order_by(ProjectTask.id)
    if lock:
        query = query.with_for_update(of=ProjectTask)
    return {row.id: row for row in (await session.exec(query)).all()}


async def save(session, row, user_id, now):
    row.updated_at, row.updated_by = now, user_id
    session.add(row)
    await session.flush()


async def replace_links(session, row, current, wanted, user_id, now):
    for link in current:
        if link.task_id not in wanted:
            link.valid_to = now
            link.updated_at, link.updated_by = now, user_id
            session.add(link)
    for identity in wanted - {link.task_id for link in current}:
        session.add(MilestoneTask(org_id=row.org_id, milestone_id=row.id, task_id=identity,
                                  valid_from=now, created_by=user_id, updated_by=user_id))
    await session.flush()
