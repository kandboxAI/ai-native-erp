from sqlalchemy import func
from sqlmodel import select

from app.auth.scope_filters import scoped_conditions
from app.framework.db.models import utc_now

from .models import ProjectTemplate


async def catalog(session, scope):
    t = ProjectTemplate
    query = select(
        t.id, t.org_id, t.template_name, t.is_active, t.updated_at,
        func.jsonb_array_length(t.plan_config["tasks"]).label("task_count"),
        func.jsonb_array_length(t.plan_config["milestones"]).label("milestone_count"),
    ).where(*scoped_conditions(t, scope.user, "mini:access"))
    if scope.selected_org_id is not None:
        query = query.where(t.org_id == scope.selected_org_id)
    rows = (await session.exec(query.order_by(t.is_active.desc(), t.template_name, t.id))).all()
    return [dict(row._mapping) for row in rows]


async def get(session, org_id, identity, *, lock=False):
    query = select(ProjectTemplate).where(
        ProjectTemplate.id == identity, ProjectTemplate.org_id == org_id,
        ProjectTemplate.deleted_at.is_(None))
    return (await session.exec(query.with_for_update() if lock else query)).first()


async def save(session, org_id, user_id, row, body):
    if row is None:
        row = ProjectTemplate(org_id=org_id, created_by=user_id)
    row.template_name = body.template_name
    row.is_active = body.is_active
    row.plan_config = body.plan_config.model_dump(mode="json")
    row.updated_at, row.updated_by = utc_now(), user_id
    session.add(row)
    await session.flush()
    return row


async def generate(session, tasks, milestones, links):
    # 任务已按父级在前排列，所有引用均指向本次新建的实体。
    session.add_all([*tasks, *milestones])
    await session.flush()
    session.add_all(links)
    await session.flush()
