"""项目计划草案离线测试，不连接业务库或模型。"""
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
from app.modules.mini import api, project_plan_service as service
from app.modules.mini.ai_catalog import PROVIDER
from app.modules.mini.models import (ProjectPlanDraft, ProjectDraftMember, ProjectRequirement,
                                     ProjectTask, TaskDependency, RequirementTask, MilestoneTask)
from app.modules.mini.project_plan_schemas import ApplyDraft, PatchDraft, CreateDraft, ProjectPlan, ReviseDraft
from app.modules.mini.scoped_service import BusinessScope


def run(coro):
    try:
        coro.send(None)
    except StopIteration as done:
        return done.value
    finally:
        coro.close()
    raise AssertionError("测试不允许真实 I/O")


def test_draft_contract():
    routes = {(m, r.path) for r in api.router.routes if hasattr(r, "methods")
              and "/project-plan-drafts" in r.path for m in r.methods}
    root = "/api/mini/project-plan-drafts"
    allowed = {("POST", root + "/{draft_id}/sources"), ("POST", root), ("GET", root + "/receipt"), ("GET", root + "/{draft_id}/review"),
               ("PATCH", root + "/{draft_id}/revise")}
    assert len(routes) == 13 and routes - PROVIDER.deny_routes == allowed
    assert ("PATCH", root + "/{draft_id}/revise") in PROVIDER.write_routes
    assert ("GET", root + "/{draft_id}/review") in PROVIDER.read_routes
    assert ("POST", root) in PROVIDER.write_routes
    assert ("GET", root + "/receipt") in PROVIDER.read_routes
    for model in (ProjectPlanDraft, ProjectDraftMember):
        table = model.__table__
        assert table.schema is None and table.comment and all(c.comment for c in table.columns)
        assert all(f.ondelete == "RESTRICT" for f in table.foreign_keys)
        assert "CREATE TABLE" in str(CreateTable(table).compile(dialect=dialect()))


@pytest.fixture
def plan():
    return ProjectPlan.model_validate({
        "project": {"project_name": "实施", "manager_ref": "A"},
        "members": [{"ref": "A", "employee_id": uuid4()}],
        "tasks": [
            {"ref": "T", "task_name": "测试", "parent_ref": "P", "assignee_ref": "A",
             "requirement_refs": ["R"], "predecessor_refs": ["D"], "estimated_hours": "3.25"},
            {"ref": "P", "task_name": "一期"},
            {"ref": "D", "task_name": "开发", "parent_ref": "P"}],
        "requirements": [{"ref": "R", "title": "登录", "milestone_ref": "M"}],
        "milestones": [{"ref": "M", "title": "验收", "due_date": "2027-01-01",
                        "task_refs": ["T"], "acceptance_criteria": "通过测试"}]})


@pytest.mark.parametrize("change", [
    {"parent_ref": "T"}, {"parent_ref": "X"}, {"predecessor_refs": ["P"]},
    {"predecessor_refs": ["T"]}, {"requirement_refs": ["X"]}, {"assignee_ref": "B"},
    {"priority_code": "bad"}, {"predecessor_refs": ["D", "D"]},
    {"planned_start_at": "2027-02-02T00:00:00Z", "planned_end_at": "2027-01-01T00:00:00Z"},
])
def test_bad_links_or_schedule(plan, change):
    data = plan.model_dump()
    data["tasks"][0].update(change)
    assert service.check(ProjectPlan.model_validate(data))["errors"]


def test_flat_and_unresolved_plans():
    plan = ProjectPlan(project={"project_name": "实施"}, tasks=[{"ref": "1", "task_name": "交付"}])
    assert not service.check(plan)["errors"]
    plan.questions.append("待确定交付日期")
    assert not service.check(plan)["errors"]
    assert service.check(plan)["question_count"] == 1
    with pytest.raises(ValidationError):
        PatchDraft(revision=1)
    with pytest.raises(ValidationError):
        ApplyDraft(revision=1, confirmed="true")
    with pytest.raises(ValidationError):
        ProjectPlan(project=plan.project, tasks=plan.tasks * 2)


@pytest.fixture
def env(plan, monkeypatch):
    org = uuid4()
    user = AuthenticatedUser(auth_user_id=uuid4(), user_id=uuid4(), tenant_id=uuid4(),
        tenant_no="test", tenant_schema="t_test", org_id=org, org_ids=[org],
        permissions=["mini:access"], permission_scopes={"mini:access": "organization"})
    scope = BusinessScope(user, org)
    session = NS(add=Mock(), add_all=Mock(), commit=AsyncMock(), flush=AsyncMock(), rollback=AsyncMock())

    @asynccontextmanager
    async def context():
        yield session

    monkeypatch.setattr(service, "get_session_context", context)
    monkeypatch.setattr(service, "list_flex_fields", AsyncMock(return_value=[]))
    monkeypatch.setattr(service.scoped_service, "new_org", AsyncMock(return_value=org))
    monkeypatch.setattr(service.repo, "sources", AsyncMock(return_value=[]))
    monkeypatch.setattr(service.repo, "name_exists", AsyncMock(return_value=False))
    monkeypatch.setattr(service.repo, "active_members", AsyncMock(return_value={plan.members[0].employee_id}))
    monkeypatch.setattr(service.business, "save_project_in_session", AsyncMock(return_value=NS(id=uuid4())))
    return NS(scope=scope, org=org, session=session)


def saved(env, plan, monkeypatch):
    result = run(service.save(env.scope, CreateDraft(org_id=env.org, plan=plan)))
    draft, member = [c.args[0] for c in env.session.add.call_args_list]
    assert result["revision"] == 1 and result["project_id"] is None
    assert "members" not in draft.plan_config and str(member.employee_id) not in str(draft.plan_config)
    monkeypatch.setattr(service.repo, "get", AsyncMock(return_value=draft))
    monkeypatch.setattr(service.repo, "members", AsyncMock(return_value=[member]))
    env.session.commit.reset_mock()
    return draft


def test_agent_request_and_receipt(env, plan, monkeypatch):
    from app.framework.harness_context import model_request_context
    from app.integrations.harness_navigation import NavigationRequest, resolve_target
    with model_request_context():
        with pytest.raises(AppException):
            run(api.create_draft(CreateDraft(plan=plan), env.scope))
        body = CreateDraft(plan=plan, request_no="plan-test-42")
        created = run(api.create_draft(body, env.scope))["data"]
        draft = env.session.add.call_args_list[0].args[0]
        assert draft.request_no == body.request_no
        monkeypatch.setattr(service.repo, "receipt", AsyncMock(return_value=draft))
        receipt = run(api.draft_receipt(body.request_no, env.scope))["data"]
        assert receipt == {"id": created["id"], "revision": 1, "is_applied": False}
    menus = [dict(menu_key="MiniProject", path="/mini/project", menu_type_code="menu", permission_key="mini:access")]
    target = resolve_target(menus, NavigationRequest(menu_key="MiniProject",
        query={"draft_id": str(receipt["id"])}), env.scope.user)
    assert target["path"] == "/mini/project" and target["query"]["draft_id"] == str(draft.id)


def test_receipt_scope_and_missing(env, monkeypatch):
    env.session.exec = AsyncMock(return_value=NS(first=lambda: None))
    with pytest.raises(AppException) as err:
        run(service.receipt(env.scope, "plan-123"))
    assert err.value.status_code == 404
    sql = str(env.session.exec.call_args.args[0].compile(dialect=dialect()))
    assert "created_by =" in sql and "org_id =" in sql and "deleted_at IS NULL" in sql
    assert "request_no =" in sql and "plan_config" not in sql


def test_member_names_restricted_to_draft(env, plan):
    env.session.exec = AsyncMock(return_value=NS(all=lambda: [(plan.members[0].employee_id, "E1", "成员")]))
    assert run(service.repo.member_labels(env.session, env.org, plan.members)) == {"A": "成员（E1）"}
    sql = str(env.session.exec.call_args.args[0].compile(dialect=dialect()))
    assert "org_id =" in sql and "deleted_at IS NULL" in sql and "id IN" in sql


def test_duplicate_request_rolls_back(env, plan):
    from sqlalchemy.exc import IntegrityError
    env.session.flush.side_effect = IntegrityError("insert", {}, NS(sqlstate="23505"))
    with pytest.raises(AppException) as err:
        run(service.save(env.scope, CreateDraft(plan=plan, request_no="plan-test-42")))
    assert err.value.status_code == 409
    env.session.rollback.assert_awaited_once()
    env.session.commit.assert_not_called()


def test_scope_and_lock(env):
    env.session.exec = AsyncMock(return_value=NS(first=lambda: None))
    with pytest.raises(AppException) as err:
        run(service.load(env.session, env.scope, uuid4()))
    assert err.value.status_code == 404
    sql = str(env.session.exec.call_args.args[0].compile(dialect=dialect()))
    assert "created_by =" in sql and "org_id =" in sql and "deleted_at IS NULL" in sql and "FOR UPDATE" in sql


def test_apply_only_once_with_all_links(env, plan, monkeypatch):
    draft = saved(env, plan, monkeypatch)
    body = ApplyDraft(revision=1, confirmed=True)
    result = run(service.apply(env.scope, draft.id, body))
    assert result["project_id"] and run(service.apply(env.scope, draft.id, body)) == result
    env.session.commit.assert_awaited_once()
    service.business.save_project_in_session.assert_awaited_once()
    rows = [r for call in env.session.add_all.call_args_list for r in call.args[0]]
    tasks = {r.task_name: r for r in rows if isinstance(r, ProjectTask)}
    assert tasks["测试"].parent_task_id == tasks["一期"].id
    assert tasks["测试"].assignee_employee_id == plan.members[0].employee_id
    assert all(r.org_id == env.org for r in rows)
    assert next(r for r in rows if isinstance(r, TaskDependency)).predecessor_task_id == tasks["开发"].id
    req = next(r for r in rows if isinstance(r, ProjectRequirement))
    assert not req.is_shared and req.milestone_id == next(r for r in rows if isinstance(r, MilestoneTask)).milestone_id
    assert next(r for r in rows if isinstance(r, RequirementTask)).requirement_id == req.id
    with pytest.raises(AppException):
        run(service.discard(env.scope, draft.id, 1))


def test_patch_and_stale_confirm(env, plan, monkeypatch):
    draft = saved(env, plan, monkeypatch)
    result = run(service.save(env.scope, PatchDraft(revision=1, questions=["未确认"]), draft.id))
    assert result["revision"] == 2 and len(draft.plan_config["tasks"]) == 3
    for version, confirmed, status in [(1, True, 409), (2, False, 422)]:
        with pytest.raises(AppException) as err:
            run(service.apply(env.scope, draft.id, ApplyDraft(revision=version, confirmed=confirmed)))
        assert err.value.status_code == status
    service.business.save_project_in_session.assert_not_called()
    result = run(service.apply(env.scope, draft.id, ApplyDraft(revision=2, confirmed=True)))
    assert result["project_id"] and draft.plan_config["questions"] == ["未确认"]


def test_conversation_revises_only_named_fields(env, plan, monkeypatch):
    plan.questions.extend(["是否精确匹配", "确认测试数据"])
    draft = saved(env, plan, monkeypatch)
    original = draft.plan_config
    changes = ReviseDraft(revision=1, resolved_questions=[1],
        requirements=[{"ref": "R", "acceptance_criteria": "订单号精确匹配"}],
        tasks=[{"ref": "T", "estimated_hours": "4.25"}])
    result = run(service.save(env.scope, changes, draft.id))
    assert result["id"] == draft.id and result["revision"] == 2
    assert draft.plan_config["questions"] == ["确认测试数据"]
    assert draft.plan_config["requirements"][0] == {
        **original["requirements"][0], "acceptance_criteria": "订单号精确匹配"}
    assert draft.plan_config["tasks"][0] == {**original["tasks"][0], "estimated_hours": "4.25"}
    assert draft.plan_config["tasks"][1:] == original["tasks"][1:]
    assert original["questions"] == plan.questions
    with pytest.raises(AppException) as stale:
        run(service.save(env.scope, changes, draft.id))
    assert stale.value.status_code == 409
    run(service.save(env.scope, ReviseDraft(revision=2, remove_tasks=["D"],
        tasks=[{"ref": "T", "predecessor_refs": []}]), draft.id))
    assert draft.revision == 3 and len(draft.plan_config["tasks"]) == 2
    draft.project_id = uuid4()
    with pytest.raises(AppException) as applied:
        run(service.save(env.scope, ReviseDraft(revision=3, resolved_questions=[1]), draft.id))
    assert applied.value.status_code == 409


@pytest.mark.parametrize("change", [
    {"remove_tasks": ["D"]}, {"resolved_questions": [1]}, {"tasks": [{"ref": "missing"}]},
    {"tasks": [{"ref": "D", "predecessor_refs": ["T"]}]}, {"remove_tasks": ["unknown"]}, {},
])
def test_invalid_revision_never_replaces_plan(env, plan, monkeypatch, change):
    draft = saved(env, plan, monkeypatch)
    with pytest.raises(AppException):
        run(service.save(env.scope, ReviseDraft(revision=1, **change), draft.id))
    assert draft.revision == 1 and draft.plan_config == plan.model_dump(mode="json", exclude={"members"})
    env.session.commit.assert_not_called()


def test_review_hides_sensitive_fields_and_caps_results(env, plan, monkeypatch):
    plan.questions.append("敏感合同内容")
    plan.project.goal = "敏感目标"
    plan.tasks[0].requirement_refs.append("13900000000")
    draft = saved(env, plan, monkeypatch)
    review = {key: run(service.review(env.scope, draft.id, key, 1))
              for key in ["summary", "tasks", "requirements", "milestones"]}
    assert review["summary"]["question_count"] == 1 and review["summary"]["errors_count"] == 1
    assert review["tasks"]["items"][0]["requirement_refs"] == ["R", None]
    for text in ["敏感", "登录", "实施", "测试", "13900000000", str(plan.members[0].employee_id)]:
        assert text not in str(review)
    assert run(service.review(env.scope, draft.id, "tasks", 2))["items"] == []
    draft.project_id = uuid4()
    assert run(service.review(env.scope, draft.id, "summary", 1)) == {
        "id": draft.id, "revision": 1, "is_applied": True}


def test_agent_cannot_change_personnel_or_flex_fields():
    for change in [{"members": []}, {"project": {"flex_form": {}}},
                   {"tasks": [{"ref": "T", "assignee_ref": "A"}]},
                   {"tasks": [{"ref": "T"}], "remove_tasks": ["T"]}]:
        with pytest.raises(ValidationError):
            ReviseDraft(revision=1, **change)


def test_recheck_members_and_no_partial_commit(env, plan, monkeypatch):
    draft = saved(env, plan, monkeypatch)
    body = ApplyDraft(revision=1, confirmed=True)
    service.repo.active_members.return_value = set()
    with pytest.raises(AppException):
        run(service.apply(env.scope, draft.id, body))
    service.business.save_project_in_session.assert_not_called()
    service.repo.active_members.return_value = {plan.members[0].employee_id}
    env.session.add_all.side_effect = [None, None, RuntimeError("模拟关联写入失败")]
    with pytest.raises(RuntimeError):
        run(service.apply(env.scope, draft.id, body))
    env.session.commit.assert_not_called()
    assert draft.project_id is None


def test_source_upload_private_idempotent_and_locked(env, plan, monkeypatch):
    from app.modules.mini.project_plan_schemas import DraftUpload
    from app.modules.mini.models import ProjectDraftSource
    draft = saved(env, plan, monkeypatch)
    src = service.sources
    monkeypatch.setattr(src, "get_session_context", service.get_session_context)
    upload = AsyncMock(return_value={"id": str(uuid4())})
    monkeypatch.setattr(src.files, "upload_bytes", upload)
    monkeypatch.setattr(src.files, "bind", AsyncMock())
    body = DraftUpload(file_name="test.pdf", source_no="F1", content_type="application/pdf",
                       content_base64="JVBERi0xLjcK", kind_code="contract")
    env.scope.user.enabled_plugin_keys = ["mini", "knowledge"]
    assert run(src.stage(env.scope, draft.id, body)) == {"revision": 2}
    source = next(c.args[0] for c in env.session.add.call_args_list if isinstance(c.args[0], ProjectDraftSource))
    assert source.draft_id == draft.id and source.created_by == env.scope.user_id
    service.repo.sources.return_value = [source]
    assert run(src.stage(env.scope, draft.id, body)) == {"revision": 2}
    with pytest.raises(AppException):
        run(src.stage(env.scope, draft.id, body.model_copy(update={"content_base64": "YWJj"})))
    with pytest.raises(AppException):
        run(src.stage(env.scope, draft.id, body.model_copy(update={"source_no": "F2"})))
    with pytest.raises(AppException):
        run(src.select_sources(env.session, draft, [uuid4()], uuid4()))
    with pytest.raises(AppException):
        run(src.select_sources(env.session, draft, [source.id], None))
    draft.project_id = uuid4()
    with pytest.raises(AppException):
        run(src.stage(env.scope, draft.id, body))
    upload.assert_awaited_once()
    assert "CREATE TABLE" in str(CreateTable(ProjectDraftSource.__table__).compile(dialect=dialect()))


def test_archive_failure_after_apply_and_replay(env, plan, monkeypatch):
    from app.modules.mini import project_collaboration
    draft = saved(env, plan, monkeypatch)
    source = NS(id=uuid4(), source_no="F1", knowledge_base_id=None)
    draft.plan_config["requirements"][0]["source_no"] = "F1"
    service.repo.sources.return_value = [source]
    base = NS(id=uuid4())
    monkeypatch.setattr(service.sources, "can_create", lambda *_: True)
    monkeypatch.setattr(project_collaboration, "enable", AsyncMock(return_value=base))
    monkeypatch.setattr("app.modules.mini.project_team_service.sync", AsyncMock())
    async def fail(*args):
        assert draft.project_id and source.knowledge_base_id == base.id
        assert env.session.commit.await_count == 2
        assert env.session.add_all.call_args_list[1].args[0][0].draft_source_id == source.id
        raise AppException("送审失败", 409)
    archive = AsyncMock(side_effect=fail)
    monkeypatch.setattr(service.sources, "archive_one", archive)
    body = ApplyDraft(revision=1, confirmed=True, create_knowledge_base=True, archive_ids=[source.id])
    result = run(service.apply(env.scope, draft.id, body))
    assert result["archive_failed"] == 1 and result["project_id"] == draft.project_id
    assert run(service.apply(env.scope, draft.id, body))["project_id"] == draft.project_id
    service.business.save_project_in_session.assert_awaited_once()
    archive.assert_awaited_once()


def test_harness_large_original_requires_approval_and_cannot_apply(env, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.auth.dependencies import get_current_user
    from app.framework.router import framework_router
    from app.integrations import harness_api, harness_api_policy, harness_http_catalog
    app = FastAPI()
    app.include_router(framework_router)
    # 用当前路由编译内存快照，避免要求本机先生成部署目录。
    registry = harness_api_policy.http_registry(app.routes)
    operation = registry.operations[("POST", "/api/mini/project-plan-drafts/{draft_id}/sources")]
    assert operation.mode == "write" and operation.max_request_bytes == 28_000_000
    assert ("POST", "/api/mini/project-plan-drafts/{draft_id}/apply") not in registry.operations
    monkeypatch.setattr(harness_http_catalog, "static_operations",
                        lambda *_: [harness_http_catalog.operation_document(operation)])
    user = env.scope.user
    user.enabled_plugin_keys = ["mini", "knowledge"]
    app.dependency_overrides[get_current_user] = lambda: user
    stage = AsyncMock(return_value={"revision": 2})
    monkeypatch.setattr(service.sources, "stage", stage)
    monkeypatch.setattr(harness_api, "issue_grant", lambda *_: "test-token")
    monkeypatch.setattr(harness_api, "consume_grant", AsyncMock())
    path = f"/api/mini/project-plan-drafts/{uuid4()}"
    request = {"method": "POST", "path": path + "/sources", "body": {
        "file_name": "private.pdf", "content_type": "application/pdf",
        "source_no": "F1", "content_base64": "QUJD" * 50000}}
    with TestClient(app) as client:
        from urllib.parse import urlencode
        query = {"method": "GET", "path": "/api/harness/upload-policy?" + urlencode({"path": path + "/sources"})}
        spec = client.post("/api/harness/api", json=query).json()["data"]["data"]
        assert spec["path"] == path + "/sources" and spec["max_files"] == 10
        assert spec["types"]["pdf"] == "application/pdf" and spec["with_metadata"]
        assert client.post("/api/harness/api", json=query, headers={"x-harness-read-only": "1"}).status_code == 403
        bad = {**request, "body": {**request["body"], "file_name": "wrong.xls"}}
        assert client.post("/api/harness/write-approval", json=bad).status_code == 422
        assert client.post("/api/harness/api", json=bad).status_code == 422
        assert client.post("/api/harness/api", json=request).status_code == 409
        stage.assert_not_awaited()
        grant = client.post("/api/harness/write-approval", json=request)
        assert grant.status_code == 200
        response = client.post("/api/harness/api", json={**request, "write_approval": "test-token"})
        assert response.status_code == 200 and response.json()["data"]["ok"]
        assert "private.pdf" not in response.text and "QUJD" not in response.text
        stage.assert_awaited_once()
        for suffix in ("/apply", f"/sources/{uuid4()}/retry"):
            assert client.post("/api/harness/api", json={"method": "POST", "path": path + suffix}).status_code == 403


def test_archive_retry_checks_original_and_commits_receipt_once(env, plan, monkeypatch):
    import hashlib
    src = service.sources
    draft = saved(env, plan, monkeypatch)
    draft.project_id = uuid4()
    project = NS(id=draft.project_id, org_id=env.org, status_code="active")
    original = NS(id=uuid4(), org_id=env.org)
    row = NS(id=uuid4(), file_id=original.id, org_id=env.org, knowledge_base_id=uuid4(),
             knowledge_version_id=None, content_hash=hashlib.sha256(b"pdf").hexdigest())
    service.repo.sources.return_value = [row]
    monkeypatch.setattr(src, "get_session_context", service.get_session_context)
    monkeypatch.setattr(src, "require_project", AsyncMock(return_value=project))
    reader = AsyncMock(return_value=(original, b"changed"))
    monkeypatch.setattr(src.files, "read_bound_for_ingest", reader)
    monkeypatch.setattr(src.files, "remove_bound_reference", AsyncMock(return_value=original))
    monkeypatch.setattr(src.files, "delete_storage_object", AsyncMock())
    submit = AsyncMock(return_value=uuid4())
    monkeypatch.setattr(src.governance, "submit_owner_original", submit)
    with pytest.raises(AppException):
        run(src.archive_one(env.scope, draft.id, row.id))
    submit.assert_not_awaited()
    reader.return_value = (original, b"pdf")
    run(src.archive_one(env.scope, draft.id, row.id))
    run(src.archive_one(env.scope, draft.id, row.id))
    submit.assert_awaited_once()
    assert submit.await_args.kwargs["base_id"] == row.knowledge_base_id
    assert row.file_id is None and row.knowledge_version_id == submit.return_value
    src.files.delete_storage_object.assert_awaited_once_with(original)
