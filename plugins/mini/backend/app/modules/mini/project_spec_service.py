"""项目资料和需求追踪。原件授权独立于需求正文，来源始终引用指定版本。"""
from app.core.exceptions import AppException
from app.framework.db.models import utc_now
from app.framework.db.session import get_session_context
from app.modules.file.service import register_file_access, register_file_scene, service as files

from . import access_repository, milestone_repository, project_spec_repository as repo
from app.modules.knowledge import business_documents
from .knowledge_bindings import OWNER_KEY
from .project_collaboration import library_message
from . import project_task_repository as tasks
from .models import ProjectRequirement
from .project_access_service import can_manage_project, require_project
from .scoped_service import BusinessScope, PROJECT_FINANCE_PERMISSION

SCENE = "mini_project_material"
BUSINESS = "mini_material_version"
# 历史文件读取仍需场景大小限制，不再接受任何上传类型。
register_file_scene(SCENE, kinds=set(), max_bytes=20 * 1024 * 1024)


def manager(user):
    return "mini:access" in user.permissions and tasks.manages_projects(user)


async def can_read_contract(session, user, resource):
    if not manager(user) or PROJECT_FINANCE_PERMISSION not in user.permissions:
        return False
    return bool(await access_repository.organizations(session, user, resource.org_id, PROJECT_FINANCE_PERMISSION))


async def can_read_file(session, user, version_id):
    if "mini" not in user.enabled_plugin_keys:
        return False
    manages = manager(user)
    if not manages and "mini:task:self" not in user.permissions:
        return False
    material = await repo.version_owner(session, version_id)
    if not material or (not manages and not material.is_shared):
        return False
    scope = BusinessScope(user, material.org_id)
    project = await tasks.project(session, scope, material.project_id)
    if project is None or project.org_id != material.org_id:
        return False
    return material.kind_code != "contract" or await can_read_contract(session, user, project)


register_file_access(BUSINESS, can_read_file)


async def material_list(session, project, pairs):
    attachments = await files.list_for_business(session, BUSINESS, [v.id for _, v in pairs], scene_code=SCENE)
    by_version = {file.business_id: file for file in attachments if file.org_id == project.org_id}
    groups = {}
    for material, version in pairs:
        group = groups.setdefault(material.id, {
            "id": material.id, "title": material.title, "kind_code": material.kind_code,
            "is_shared": material.is_shared, "versions": [],
        })
        file = by_version.get(version.id)
        group["versions"].append({
            "id": version.id, "version_no": version.version_no, "created_at": version.created_at,
            "change_note": version.change_note, "file_id": file.id if file else None,
            "file_name": file.original_file_name if file else None, "file_size": file.file_size if file else None,
        })
    return list(groups.values())


async def knowledge_sources(session, user, project, version_ids, *, lock=False):
    return await business_documents.owner_library(
        session, user, owner_key=OWNER_KEY, entity_id=project.id, org_id=project.org_id,
        version_ids=version_ids, lock=lock)


async def specification(scope, project_id):
    async with get_session_context() as session:
        project = await require_project(session, scope, project_id)
        manages = await can_manage_project(session, scope, project)
        rows = await repo.requirements(session, project, manages)
        historical = {row.source_version_id for row in rows if row.source_version_id}
        pairs = await repo.versions(
            session, project, manager=manager(scope.user), version_ids=historical,
            contracts=await can_read_contract(session, scope.user, project),
        ) if historical else []
        materials = await material_list(session, project, pairs) if pairs else []
        versions = {v.id for _, v in pairs}
        pending = await repo.draft_versions(session, project,
            {r.draft_source_id for r in rows if manages and r.draft_source_id})
        library, references = await knowledge_sources(session, scope.user, project,
            {r.knowledge_version_id for r in rows if r.knowledge_version_id} | set(pending.values()))
        # 受限资料的未共享需求只向有原件权限的管理人员展示。
        rows = [row for row in rows if row.is_shared or
                (manages and (not row.source_version_id or row.source_version_id in versions)
                 and (not row.knowledge_version_id or row.knowledge_version_id in references))]
        links = await repo.task_links(session, project, [row.id for row in rows])
        task_map = await milestone_repository.tasks(session, scope, project, {l.task_id for l in links})
        grouped = {row.id: [] for row in rows}
        for link in links:
            task = task_map.get(link.task_id)
            if task:
                grouped[link.requirement_id].append({"id": task.id, "task_name": task.task_name,
                                                     "status_code": task.status_code})
        marks = await milestone_repository.milestones(session, project)
        requirements = []
        for row in rows:
            reference = references.get(row.knowledge_version_id)
            restricted = ((row.source_version_id is not None and row.source_version_id not in versions)
                          or (row.knowledge_version_id is not None and not reference))
            requirements.append({
                "id": row.id, "requirement_no": row.requirement_no, "title": row.title,
                "description": row.description, "acceptance_criteria": row.acceptance_criteria,
                "is_shared": row.is_shared, "updated_at": row.updated_at, "milestone_id": row.milestone_id,
                "suggested_source": references.get(pending.get(row.draft_source_id)),
                "knowledge_source": reference, "knowledge_version_id": reference["version_id"] if reference else None,
                "source_restricted": restricted, "source_version_id": None if restricted else row.source_version_id,
                "source_location": None if restricted else row.source_location, "tasks": grouped[row.id],
            })
        return {
            "knowledge_base": library,
            "library_message": None if library else await library_message(session, project, scope.user),
            "can_manage": manages, "materials": materials,
            "requirements": requirements,
            "milestones": [{"id": m.id, "title": m.title, "status_code": m.status_code} for m in marks],
        }


async def editable_requirement(session, scope, project, identity, version, new_source=None, knowledge_version_id=None):
    if not await can_manage_project(session, scope, project):
        raise AppException(message="无权管理项目需求", status_code=403)
    row = await repo.requirement(session, project, identity) if identity else None
    if identity and row is None:
        raise AppException(message="需求不存在或不在本项目中", status_code=404)
    if row and row.updated_at != version:
        raise AppException(message="需求已变更，请刷新后重新编辑", status_code=409)
    if new_source and (not row or new_source != row.source_version_id):
        raise AppException("新增资料引用请从项目知识库选择已发布文档", status_code=422)
    previous = getattr(row, "knowledge_version_id", None)
    requested = {v for v in (previous, knowledge_version_id) if v}
    if requested:
        _, sources = await knowledge_sources(session, scope.user, project, requested, lock=True)
        if not requested <= sources.keys():
            raise AppException("知识来源不属于当前项目、没有正式版或无权读取", status_code=403)
        if knowledge_version_id and knowledge_version_id != previous and (
                sources[knowledge_version_id]["current_version_id"] != str(knowledge_version_id)):
            raise AppException("知识文档已有新版，请刷新后选择当前正式版", status_code=409)
    source_ids = {v for v in (row and row.source_version_id, new_source) if v}
    if source_ids:
        pairs = await repo.versions(session, project, manager=manager(scope.user),
                                    version_ids=source_ids, contracts=await can_read_contract(session, scope.user, project))
        if not source_ids <= {v.id for _, v in pairs}:
            raise AppException(message="来源资料不属于本项目或无权访问", status_code=403)
    return row


async def change_requirement(scope, project_id, identity, body, *, deleted_version=None):
    async with get_session_context() as session:
        project = await require_project(session, scope, project_id, lock=True, manage=True)
        row = await editable_requirement(session, scope, project, identity,
                                         body.updated_at if body else deleted_version,
                                         body.source_version_id if body else None,
                                         body.knowledge_version_id if body else None)
        current = await repo.task_links(session, project, [row.id]) if row else []
        now = utc_now()
        if body:
            wanted = set(body.task_ids)
            visible = await milestone_repository.tasks(session, scope, project, wanted, lock=True)
            if wanted != visible.keys():
                raise AppException(message="请关联当前项目内有效的最末级任务", status_code=422)
            if body.milestone_id and not any(m.id == body.milestone_id
                    for m in await milestone_repository.milestones(session, project)):
                raise AppException(message="验收节点不在当前项目内", status_code=422)
            values = body.model_dump(exclude={"task_ids", "updated_at"})
            if body.knowledge_version_id or body.source_version_id:
                values["draft_source_id"] = None
            if not row:
                row = ProjectRequirement(project_id=project.id, org_id=project.org_id, created_by=scope.user_id,
                                         requirement_no=await repo.next_number(session, project))
        else:
            if row is None:
                raise AppException(message="请选择需删除的需求", status_code=422)
            wanted = set()
            values = {"deleted_at": now, "deleted_by": scope.user_id}
        await repo.save_requirement(session, row, values, current, wanted, scope.user_id, now)
        result = {"id": row.id, "requirement_no": row.requirement_no}
        await session.commit()
        return result
