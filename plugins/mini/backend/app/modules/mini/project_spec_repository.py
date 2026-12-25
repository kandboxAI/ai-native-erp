"""项目已由 Service 验证授权；资料、版本、需求和关联再次限定项目与组织。"""
from sqlalchemy import func
from sqlmodel import select
from app.framework.db.models import utc_now

from .models import MaterialVersion, ProjectMaterial, ProjectRequirement, RequirementTask


def owned(model, project):
    return (model.project_id == project.id, model.org_id == project.org_id, model.deleted_at.is_(None))


def version_pairs():
    return select(ProjectMaterial, MaterialVersion).join(
        MaterialVersion, MaterialVersion.material_id == ProjectMaterial.id,
    ).where(ProjectMaterial.deleted_at.is_(None), MaterialVersion.org_id == ProjectMaterial.org_id)


async def version_owner(session, version_id):
    pair = (await session.exec(version_pairs().where(MaterialVersion.id == version_id))).first()
    return pair[0] if pair else None


async def versions(session, project, *, manager, contracts, version_ids=None):
    query = version_pairs().where(*owned(ProjectMaterial, project))
    if version_ids is not None:
        query = query.where(MaterialVersion.id.in_(version_ids))
    if not manager:
        query = query.where(ProjectMaterial.is_shared.is_(True))
    if not contracts or not manager:
        query = query.where(ProjectMaterial.kind_code != "contract")
    return (await session.exec(query.order_by(ProjectMaterial.updated_at.desc(), ProjectMaterial.id,
                                              MaterialVersion.version_no.desc()))).all()


async def requirements(session, project, manager):
    query = select(ProjectRequirement).where(*owned(ProjectRequirement, project))
    if not manager:
        query = query.where(ProjectRequirement.is_shared.is_(True))
    return (await session.exec(query.order_by(ProjectRequirement.id.desc()))).all()


async def requirement(session, project, identity):
    query = select(ProjectRequirement).where(*owned(ProjectRequirement, project), ProjectRequirement.id == identity)
    return (await session.exec(query.with_for_update())).first()


async def next_number(session, project):
    # 项目行已加锁。编号分配特意包含已软删除的记录，避免历史编号被复用。
    query = select(func.count()).select_from(ProjectRequirement).where(
        ProjectRequirement.project_id == project.id, ProjectRequirement.org_id == project.org_id)
    return f"REQ-{(await session.exec(query)).one() + 1:04d}"


def active_links(project):
    return select(RequirementTask).join(
        ProjectRequirement, ProjectRequirement.id == RequirementTask.requirement_id,
    ).where(*owned(ProjectRequirement, project), RequirementTask.org_id == project.org_id,
            RequirementTask.valid_from <= utc_now(), RequirementTask.valid_to.is_(None))


async def task_links(session, project, ids):
    if not ids:
        return []
    query = active_links(project).where(RequirementTask.requirement_id.in_(ids))
    return (await session.exec(query.order_by(RequirementTask.task_id))).all()


async def task_requirements(session, task, manager, contracts):
    query = select(ProjectRequirement).join(
        RequirementTask, RequirementTask.requirement_id == ProjectRequirement.id,
    ).where(ProjectRequirement.org_id == task.org_id, ProjectRequirement.project_id == task.project_id,
            ProjectRequirement.deleted_at.is_(None), RequirementTask.org_id == task.org_id,
            RequirementTask.task_id == task.id, RequirementTask.valid_from <= utc_now(),
            RequirementTask.valid_to.is_(None))
    if not manager:
        query = query.where(ProjectRequirement.is_shared.is_(True))
    else:
        sources = version_pairs().where(
            ProjectMaterial.project_id == task.project_id, ProjectMaterial.org_id == task.org_id,
            MaterialVersion.id == ProjectRequirement.source_version_id)
        if not contracts:
            sources = sources.where(ProjectMaterial.kind_code != "contract")
        query = query.where(ProjectRequirement.is_shared.is_(True) |
                            ProjectRequirement.source_version_id.is_(None) | sources.exists())
    return (await session.exec(query.order_by(ProjectRequirement.requirement_no))).all()


async def task_in_use(session, project, identity):
    query = active_links(project).where(RequirementTask.task_id == identity)
    return (await session.exec(query.limit(1))).first() is not None


async def milestone_in_use(session, project, identity):
    query = select(ProjectRequirement.id).where(*owned(ProjectRequirement, project),
                                                ProjectRequirement.milestone_id == identity)
    return (await session.exec(query.limit(1))).first() is not None


async def save_requirement(session, row, values, current, wanted, user_id, now):
    for field, value in values.items():
        setattr(row, field, value)
    row.updated_by, row.updated_at = user_id, now
    session.add(row)
    await session.flush()
    for link in current:
        if link.task_id not in wanted:
            link.valid_to = link.updated_at = now
            link.updated_by = user_id
            session.add(link)
    for task_id in wanted - {link.task_id for link in current}:
        session.add(RequirementTask(org_id=row.org_id, requirement_id=row.id, task_id=task_id,
                                    valid_from=now, created_by=user_id, updated_by=user_id))
    await session.flush()


async def draft_versions(session, project, source_ids):
    """仅解析本项目已确认归档的草案来源。知识阅读权由调用方另行验证。"""
    if not source_ids:
        return {}
    from .models import ProjectDraftSource as Source, ProjectPlanDraft as Draft
    rows = await session.exec(select(Source.id, Source.knowledge_version_id).join(
        Draft, Draft.id == Source.draft_id).where(
        Source.id.in_(source_ids), Source.org_id == project.org_id, Draft.org_id == project.org_id,
        Draft.project_id == project.id, Draft.deleted_at.is_(None), Source.knowledge_version_id.is_not(None)))
    return {key: value for key, value in rows.all()}
