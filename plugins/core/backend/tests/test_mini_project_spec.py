"""项目资料原件、需求可见范围和版本引用。全部为离线测试。"""
from contextlib import asynccontextmanager
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import pytest
from pydantic import ValidationError
from sqlalchemy.dialects.postgresql import dialect
from sqlalchemy.schema import CreateTable

from app.auth.schemas import AuthenticatedUser
from app.core.exceptions import AppException
from app.framework.db.models import utc_now
from app.modules.file.models import STATUS_BOUND
from app.modules.file.service import scene
from app.modules.mini import api, project_spec_service as spec
from app.modules.mini.ai_catalog import PROVIDER
from app.modules.mini.models import MaterialVersion, ProjectMaterial, ProjectRequirement, RequirementTask
from app.modules.mini.project_spec_schemas import RequirementBody
from app.modules.mini.scoped_service import BusinessScope


def run(coro):
    try:
        coro.send(None)
    except StopIteration as done:
        return done.value
    finally:
        coro.close()
    raise AssertionError("不允许真实 I/O")


@pytest.fixture
def env(monkeypatch):
    org = uuid4()
    user = AuthenticatedUser(auth_user_id=uuid4(), tenant_id=uuid4(), tenant_no="test", tenant_schema="t_test",
        user_id=uuid4(), org_id=org, org_ids=[org], enabled_plugin_keys=["mini"],
        permissions=["mini:access"], permission_scopes={"mini:access": "organization"})
    project = NS(org_id=org, id=uuid4())
    session = NS(add=Mock(), flush=AsyncMock(), commit=AsyncMock())

    @asynccontextmanager
    async def context():
        yield session

    monkeypatch.setattr(spec, "get_session_context", context)
    monkeypatch.setattr(spec.tasks, "project", AsyncMock(return_value=project))
    monkeypatch.setattr(spec.access_repository, "organizations", AsyncMock(return_value=[]))
    monkeypatch.setattr(spec.milestone_repository, "milestones", AsyncMock(return_value=[]))
    monkeypatch.setattr(spec.milestone_repository, "tasks", AsyncMock(return_value={}))
    monkeypatch.setattr(spec.repo, "task_links", AsyncMock(return_value=[]))
    monkeypatch.setattr(spec.repo, "next_number", AsyncMock(return_value="REQ-0001"))
    material = ProjectMaterial(org_id=org, project_id=project.id, title="规格说明书", kind_code="requirement")
    version = MaterialVersion(org_id=org, material_id=material.id, version_no=1)
    return NS(org=org, user=user, project=project, scope=BusinessScope(user), session=session,
              material=material, version=version)


def test_model_names_access_rules_and_scene():
    for model in (ProjectMaterial, MaterialVersion, ProjectRequirement, RequirementTask):
        table = model.__table__
        assert table.schema is None and table.comment and all(col.comment for col in table.columns)
        assert all(key.ondelete == "RESTRICT" for key in table.foreign_keys)
        assert all(len(i.name.encode()) <= 63 for i in table.indexes)
        assert "CREATE TABLE" in str(CreateTable(table).compile(dialect=dialect()))
    policy = scene(spec.SCENE)
    assert not policy.content_types() and policy.max_bytes == 20 * 1024 * 1024
    routes = {(method, route.path) for route in api.router.routes if hasattr(route, "methods")
              for method in route.methods if any(p in route.path for p in ("/materials", "/requirements", "/specification"))}
    assert ("POST", "/api/mini/projects/{project_id}/requirements/{requirement_id}/tasks") in routes
    assert all("/materials" not in path for _, path in routes)
    assert len(routes) == 5 and routes <= PROVIDER.deny_routes


def test_library_guidance_respects_binding_and_permissions(env, monkeypatch):
    from app.modules.mini import project_collaboration as collab

    env.project.status_code = "active"
    env.user.enabled_plugin_keys.append("knowledge")
    monkeypatch.setattr(collab, "project_base", AsyncMock(return_value=None))
    monkeypatch.setattr(collab, "members", AsyncMock(return_value={}))
    args = env.session, env.project, env.user
    assert "缺少知识库授权管理权限" in run(spec.library_message(*args))
    env.user.permissions.append(collab.service.AUTHORIZATION)
    assert "开启「关联知识库」" in run(spec.library_message(*args))
    collab.members.return_value = {env.user.user_id: NS(role_key="reader")}
    assert "仅项目知识管理员" in run(spec.library_message(*args))
    collab.project_base.return_value = NS()
    assert "已关联知识库" in run(spec.library_message(*args))


def test_version_queries_scope_project_org_and_visibility(env):
    session = NS(exec=AsyncMock(return_value=NS(all=lambda: [])))
    run(spec.repo.versions(session, env.project, manager=False, contracts=False))
    query = str(session.exec.call_args.args[0].compile(dialect=dialect(), compile_kwargs={"literal_binds": True}))
    assert str(env.org) in query and str(env.project.id) in query
    assert "is_shared IS true" in query and "kind_code != 'contract'" in query
    assert "mini_material_version.org_id = mini_project_material.org_id" in query
    assert "deleted_at IS NULL" in query and "version_no DESC" in query


def test_contract_requires_both_project_and_finance_access(env, monkeypatch):
    env.material.kind_code = "contract"
    monkeypatch.setattr(spec.repo, "version_owner", AsyncMock(return_value=env.material))
    row = NS(status_code=STATUS_BOUND, business_type_code=spec.BUSINESS, business_id=env.version.id)
    assert not run(spec.files.can_read(env.session, row, env.user))
    env.user.permissions.append(spec.PROJECT_FINANCE_PERMISSION)
    assert not run(spec.files.can_read(env.session, row, env.user))
    spec.access_repository.organizations.return_value = [{"id": env.org}]
    assert run(spec.files.can_read(env.session, row, env.user))
    spec.tasks.project.return_value = None
    assert not run(spec.files.can_read(env.session, row, env.user))


def test_member_file_sharing_and_no_write(env, monkeypatch):
    env.user.permissions = ["mini:task:self"]
    env.user.permission_scopes = {"mini:task:self": "self"}
    monkeypatch.setattr(spec.repo, "version_owner", AsyncMock(return_value=env.material))
    args = env.session, env.user, env.version.id
    assert not run(spec.can_read_file(*args))
    env.material.is_shared = True
    assert run(spec.can_read_file(*args))
    env.user.enabled_plugin_keys = []
    assert not run(spec.can_read_file(*args))
    with pytest.raises(AppException) as error:
        run(spec.change_requirement(env.scope, env.project.id, None, RequirementBody(title="新增")))
    assert error.value.status_code == 403


def test_historical_source_can_only_be_preserved(env, monkeypatch):
    monkeypatch.setattr(spec.repo, "versions", AsyncMock(return_value=[(env.material, env.version)]))
    row = ProjectRequirement(project_id=env.project.id, org_id=env.org, title="原需求",
                             requirement_no="REQ-0001", source_version_id=env.version.id)
    monkeypatch.setattr(spec.repo, "requirement", AsyncMock(return_value=row))
    args = env.session, env.scope, env.project
    assert run(spec.editable_requirement(*args, row.id, row.updated_at, env.version.id)) is row
    for identity, source in [(None, env.version.id), (row.id, uuid4())]:
        with pytest.raises(AppException) as error:
            run(spec.editable_requirement(*args, identity, row.updated_at, source))
        assert error.value.status_code == 422


def test_member_sees_shared_requirement_without_private_source(env, monkeypatch):
    env.user.permissions = ["mini:task:self"]
    env.user.permission_scopes = {"mini:task:self": "self"}
    row = ProjectRequirement(project_id=env.project.id, org_id=env.org, title="需求", requirement_no="REQ-0001",
                             source_version_id=env.version.id, source_location="合同第3页", is_shared=True)
    monkeypatch.setattr(spec.repo, "requirements", AsyncMock(return_value=[row]))
    monkeypatch.setattr(spec.repo, "versions", AsyncMock(return_value=[]))
    data = run(spec.specification(env.scope, env.project.id))
    item = data["requirements"][0]
    assert item["source_restricted"] and not item["source_location"] and not item["source_version_id"]
    assert not data["can_manage"] and not data["materials"]


@pytest.mark.parametrize("field", ["source", "task", "milestone"])
def test_reject_cross_project_references(env, monkeypatch, field):
    monkeypatch.setattr(spec.repo, "versions", AsyncMock(return_value=[]))
    args = {"source": {"source_version_id": uuid4()}, "task": {"task_ids": [uuid4()]},
            "milestone": {"milestone_id": uuid4()}}
    with pytest.raises(AppException):
        run(spec.change_requirement(env.scope, env.project.id, None, RequirementBody(title="需求", **args[field])))
    env.session.commit.assert_not_awaited()


def test_edit_replaces_links_preserves_history_and_checks_version(env, monkeypatch):
    row = ProjectRequirement(project_id=env.project.id, org_id=env.org, title="需求", requirement_no="REQ-0001")
    old = RequirementTask(org_id=env.org, requirement_id=row.id, task_id=uuid4(), valid_from=utc_now())
    new = uuid4()
    monkeypatch.setattr(spec.repo, "requirement", AsyncMock(return_value=row))
    spec.repo.task_links.return_value = [old]
    spec.milestone_repository.tasks.return_value = {new: NS(id=new)}
    body = RequirementBody(title="修改需求", task_ids=[new], updated_at=row.updated_at)
    args = env.scope, env.project.id, row.id, body
    run(spec.change_requirement(*args))
    assert old.valid_to is not None and env.session.add.call_args.args[0].task_id == new
    with pytest.raises(AppException) as error:
        run(spec.change_requirement(*args))
    assert error.value.status_code == 409
    env.session.commit.assert_awaited_once()


def test_knowledge_reference_requires_one_readable_current_source(env, monkeypatch):
    old, current, foreign = uuid4(), uuid4(), uuid4()
    with pytest.raises(ValidationError):
        RequirementBody(title="需求", source_version_id=env.version.id, knowledge_version_id=current)
    monkeypatch.setattr(spec, "can_manage_project", AsyncMock(return_value=True))
    refs = {v: {"current_version_id": str(current)} for v in (old, current)}
    monkeypatch.setattr(spec, "knowledge_sources", AsyncMock(return_value=({}, refs)))
    args = env.session, env.scope, env.project
    for identity, status in ((foreign, 403), (old, 409)):
        with pytest.raises(AppException) as error:
            run(spec.editable_requirement(*args, None, None, knowledge_version_id=identity))
        assert error.value.status_code == status
    row = ProjectRequirement(org_id=env.org, project_id=env.project.id, knowledge_version_id=old,
                             title="需求", requirement_no="REQ-0001")
    monkeypatch.setattr(spec.repo, "requirement", AsyncMock(return_value=row))
    for version in (old, current):
        run(spec.editable_requirement(*args, row.id, row.updated_at, knowledge_version_id=version))
    refs.clear()
    with pytest.raises(AppException) as error:
        run(spec.editable_requirement(*args, row.id, row.updated_at))
    assert error.value.status_code == 403


def test_project_library_checks_binding_and_version_visibility(env, monkeypatch):
    doc = spec.business_documents
    env.user.enabled_plugin_keys.append("knowledge")
    env.user.permissions.append(doc.access.READ)
    env.user.permission_scopes[doc.access.READ] = "organization"
    base = NS(id=uuid4(), org_id=uuid4(), knowledge_base_name="项目库", is_active=True)
    monkeypatch.setattr(doc.repo, "owner_base", AsyncMock(return_value=base))
    includes = AsyncMock(return_value=False)
    monkeypatch.setattr(doc.repo, "library_includes", includes)
    version = uuid4()
    args = env.session, env.user, env.project, {version}
    assert run(spec.knowledge_sources(*args)) == (None, {})
    includes.assert_not_awaited()
    base.org_id = env.org
    assert run(spec.knowledge_sources(*args)) == (None, {})
    includes.return_value = True
    env.session.exec = AsyncMock(return_value=NS(all=lambda: [(version, 1, uuid4(), 2, uuid4(), "需求说明", "file")]))
    library, refs = run(spec.knowledge_sources(*args))
    assert library["id"] == str(base.id) and refs[version]["current_version_no"] == 2
    sql = env.session.exec.await_args.args[0].compile(dialect=dialect())
    assert [base.id] in sql.params.values() and [version] in sql.params.values()
    assert "deleted_at IS NULL" in str(sql) and "kb_document_version" in str(sql)
