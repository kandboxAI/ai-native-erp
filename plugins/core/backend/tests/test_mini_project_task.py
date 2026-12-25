"""项目任务输入、组织隔离、任务归属和完成/重开事务；不访问真实数据库。"""
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import pytest
from pydantic import ValidationError
from sqlalchemy.dialects import postgresql

from app.auth.schemas import AuthenticatedUser
from app.core.exceptions import AppException
from app.modules.mini import project_task_repository as repo, project_task_service as service
from app.modules.mini.catalog import MENUS
from app.modules.mini.models import ProjectTask, ProjectTaskTag, ProjectTaskParticipant
from app.modules.mini.models import ProjectSubtask, ProjectTaskActivity
from app.modules.mini.project_task_schemas import TaskComment, SubtaskCompletion, SubtaskCreate
from app.modules.mini.project_task_schemas import ProjectTaskBody, ProjectTaskPatch
from app.modules.mini.project_task_schemas import TaskMove, ScheduleShift
from app.modules.mini.task_outline import TaskOutline
from app.modules.mini.scoped_service import BusinessScope


def run(coroutine):
    try:
        coroutine.send(None)
    except StopIteration as done:
        return done.value
    finally:
        coroutine.close()
    raise AssertionError("测试不允许真实 I/O")


@pytest.mark.parametrize("fields", [
    {"task_name": "  "}, {"status_code": "unknown"}, {"priority_code": "unknown"},
    {"estimated_hours": "-1"}, {"actual_hours": "NaN"}, {"actual_hours": "Infinity"},
    {"actual_hours": "0.001"}, {"estimated_hours": "100000000"},
    {"planned_start_at": "2026-12-12T09:00:00"},
    {"planned_start_at": "2026-12-12T09:00:00+08:00", "planned_end_at": "2026-12-12T08:59:00+08:00"},
    {"tags": [" "]}, {"tags": ["x" * 33]}, {"tags": [str(i) for i in range(21)]},
    {"org_id": str(uuid4())}, {"project_id": str(uuid4())},
])
def test_invalid_task_input(fields):
    with pytest.raises(ValidationError):
        ProjectTaskBody(**{"task_name": "需求分析", **fields})


def test_task_normalizes_tags_and_compares_timezone_instants():
    body = ProjectTaskBody(task_name=" 需求分析 ", tags=[" 开发 ", "开发", "验收"],
        planned_start_at="2026-12-12T09:00:00+08:00", planned_end_at="2026-12-12T02:00:00Z",
        estimated_hours="1.25")
    assert body.task_name == "需求分析"
    assert body.tags == ["开发", "验收"]
    assert body.estimated_hours == Decimal("1.25")


@pytest.fixture
def env(monkeypatch):
    org, project_id = uuid4(), uuid4()
    project = NS(id=project_id, org_id=org)
    user = AuthenticatedUser(auth_user_id=uuid4(), tenant_id=uuid4(), tenant_no="test",
        tenant_schema="t_test", user_id=uuid4(), org_id=org, org_ids=[org],
        permission_scopes={"mini:access": "organization"})
    session = NS(commit=AsyncMock(), flush=AsyncMock(), add=Mock())
    @asynccontextmanager
    async def context():
        yield session
    monkeypatch.setattr(service, "get_session_context", context)
    monkeypatch.setattr(repo, "project", AsyncMock(return_value=project))
    monkeypatch.setattr(repo, "employees", AsyncMock(return_value=[]))
    monkeypatch.setattr(repo, "member_ids_for_projects", AsyncMock(return_value={}))
    monkeypatch.setattr(repo, "tags_for_tasks", AsyncMock(return_value=[]))
    monkeypatch.setattr(repo, "participants_for_tasks", AsyncMock(return_value=[]))
    monkeypatch.setattr(repo, "task", AsyncMock(return_value=None))
    monkeypatch.setattr(repo, "has_children", AsyncMock(return_value=False))
    monkeypatch.setattr(service.dependencies, "neighbors", AsyncMock(return_value=[]))
    monkeypatch.setattr(service.dependencies, "linked", AsyncMock(return_value=False))
    monkeypatch.setattr(service.spec_repo, "task_in_use", AsyncMock(return_value=False))
    return NS(org=org, project=project, scope=BusinessScope(user), session=session)


def test_comment_uses_authorized_task_and_authenticated_actor(env):
    task = ProjectTask(project_id=env.project.id, org_id=env.org, task_name="核对")
    body = TaskComment(content="  确认完成  ")
    with pytest.raises(AppException) as error:
        run(service.comment(env.scope, env.project.id, task.id, body))
    assert error.value.status_code == 404
    env.session.add.assert_not_called()
    repo.task.return_value = task
    run(service.comment(env.scope, env.project.id, task.id, body))
    event = env.session.add.call_args.args[0]
    assert isinstance(event, ProjectTaskActivity)
    assert event.task_id == task.id and event.org_id == env.org
    assert event.created_by == env.scope.user_id and event.content == "确认完成"
    env.session.commit.assert_awaited_once()


def test_collaboration_rejects_empty_or_spoofed_inputs():
    with pytest.raises(ValidationError):
        TaskComment(content="  ")
    with pytest.raises(ValidationError):
        TaskComment(content="确认", created_by=uuid4())
    with pytest.raises(ValidationError):
        SubtaskCreate(title="  ")
    with pytest.raises(ValidationError):
        SubtaskCompletion(is_done="false")


def test_subtask_complete_once_and_restrict_member_deletion(env, monkeypatch):
    task = ProjectTask(project_id=env.project.id, org_id=env.org, task_name="联调")
    item = ProjectSubtask(task_id=task.id, org_id=env.org, title="确认账号")
    repo.task.return_value = task
    monkeypatch.setattr(repo, "subtask", AsyncMock(return_value=item))
    monkeypatch.setattr(repo, "manages_projects", lambda user: False)
    args = (env.scope, env.project.id, task.id, item.id)
    for _ in range(2):
        run(service.change_subtask(*args, SubtaskCompletion(is_done=True)))
    assert item.is_done and item.updated_by == env.scope.user_id
    events = [call.args[0] for call in env.session.add.call_args_list if isinstance(call.args[0], ProjectTaskActivity)]
    assert len(events) == 1 and item.title in events[0].content
    with pytest.raises(AppException) as error:
        run(service.change_subtask(*args, None))
    assert error.value.status_code == 403 and item.deleted_at is None
    env.session.commit.assert_awaited_once()


def test_collaboration_queries_keep_parent_and_organization(env):
    task = ProjectTask(project_id=env.project.id, org_id=env.org, task_name="测试")
    session = NS(exec=AsyncMock(return_value=NS(all=lambda: [], first=lambda: None)))
    run(repo.subtask(session, task, uuid4()))
    run(repo.subtasks(session, task))
    cursor = uuid4()
    run(repo.activities(session, task, cursor, 31))
    queries = [sql(call.args[0]) for call in session.exec.call_args_list]
    assert all(str(task.id) in query and str(env.org) in query for query in queries)
    assert all("deleted_at IS NULL" in query for query in queries[:2])
    assert str(cursor) in queries[2] and "LIMIT 31" in queries[2]


def test_unauthorized_project_stops_reads_and_writes(env):
    repo.project.return_value = None
    for action in [service.list_tasks(env.scope, env.project.id, page=1, page_size=20),
                   service.save_task(env.scope, env.project.id, None, ProjectTaskBody(task_name="任务")),
                   service.delete_task(env.scope, env.project.id, uuid4())]:
        with pytest.raises(AppException) as error:
            run(action)
        assert error.value.status_code == 404
    repo.employees.assert_not_awaited()
    env.session.commit.assert_not_awaited()


def test_other_project_task_cannot_be_updated_or_deleted(env):
    task_id = uuid4()
    for action in [service.save_task(env.scope, env.project.id, task_id, ProjectTaskBody(task_name="任务")),
                   service.delete_task(env.scope, env.project.id, task_id)]:
        with pytest.raises(AppException):
            run(action)
    assert repo.task.call_args.args == (env.session, env.org, env.project.id, task_id)
    env.session.commit.assert_not_awaited()


def test_employee_can_change_status_but_not_other_task_fields(env, monkeypatch):
    user = AuthenticatedUser(
        auth_user_id=uuid4(), tenant_id=uuid4(), tenant_no="test", tenant_schema="t_test",
        user_id=uuid4(), org_id=env.org, org_ids=[env.org], permissions=["mini:task:self"],
        permission_scopes={"mini:task:self": "self"},
    )
    scope = BusinessScope(user)
    employee = NS(id=uuid4(), org_id=env.org, employment_status_code="active")
    env.project.manager_employee_id = uuid4()
    monkeypatch.setattr(service.employees, "current_binding", AsyncMock(return_value=[NS(employee_id=employee.id, org_id=env.org)]))
    monkeypatch.setattr(service.employees, "active_employee", AsyncMock(return_value=employee))
    row = ProjectTask(org_id=env.org, project_id=env.project.id, task_name="任务", status_code="todo")
    repo.task.return_value = row
    with pytest.raises(AppException) as denied:
        run(service.save_task(scope, env.project.id, row.id, ProjectTaskPatch(status_code="done")))
    assert denied.value.status_code == 403
    row.assignee_employee_id = employee.id
    with pytest.raises(AppException) as error:
        run(service.save_task(scope, env.project.id, row.id, ProjectTaskPatch(priority_code="high")))
    assert error.value.status_code == 403 and row.status_code == "todo"
    result = run(service.save_task(scope, env.project.id, row.id, ProjectTaskPatch(status_code="in_progress")))
    assert result["status_code"] == "in_progress" and row.status_code == "in_progress"
    env.session.commit.assert_awaited_once()


def test_assignee_must_be_project_member(env, monkeypatch):
    employee = uuid4()
    repo.employees.return_value = [{"id": str(employee), "employment_status_code": "active", "full_name": "甲", "employee_no": "E1"}]
    monkeypatch.setattr(repo, "is_project_member", AsyncMock(return_value=False))
    with pytest.raises(AppException) as error:
        run(service.save_task(env.scope, env.project.id, None,
            ProjectTaskBody(task_name="任务", assignee_employee_id=employee)))
    assert error.value.status_code == 422 and "成员" in error.value.message
    env.session.commit.assert_not_awaited()


def test_new_assignee_must_be_active_and_in_project_org(env):
    employee = uuid4()
    for people in [[], [{"id": str(employee), "employment_status_code": "resigned"}]]:
        repo.employees.return_value = people
        with pytest.raises(AppException) as error:
            run(service.save_task(env.scope, env.project.id, None,
                ProjectTaskBody(task_name="任务", assignee_employee_id=employee)))
        assert error.value.status_code == 422
    env.session.commit.assert_not_awaited()


def test_create_inherits_project_org_records_completion_and_tags(env):
    result = run(service.save_task(env.scope, env.project.id, None,
        ProjectTaskBody(task_name="交付验收", status_code="done", tags=["验收"], actual_hours="2.50")))
    assert result["org_id"] == str(env.org) and result["project_id"] == str(env.project.id)
    assert result["completed_at"] is not None and result["actual_hours"] == 2.5
    tag = next(call.args[0] for call in env.session.add.call_args_list if isinstance(call.args[0], ProjectTaskTag))
    assert tag.task_id == result["id"] or str(tag.task_id) == result["id"]
    assert tag.org_id == env.org and tag.tag_name == "验收"
    repo.project.assert_awaited_once_with(env.session, env.scope, env.project.id, lock=True)
    env.session.commit.assert_awaited_once()


def test_completion_time_preserved_and_cleared_when_reopened(env):
    completed = datetime(2026, 12, 1, tzinfo=UTC)
    row = ProjectTask(org_id=env.org, project_id=env.project.id, task_name="任务", status_code="done", completed_at=completed)
    run(repo.save(env.session, env.project, row, {"status_code": "done"}, [], env.scope.user_id))
    assert row.completed_at == completed
    run(repo.save(env.session, env.project, row, {"status_code": "in_progress"}, [], env.scope.user_id))
    assert row.completed_at is None


def test_delete_soft_deletes_task_and_tags_in_same_commit(env):
    task = ProjectTask(org_id=env.org, project_id=env.project.id, task_name="任务")
    tag = ProjectTaskTag(org_id=env.org, task_id=task.id, tag_name="标签")
    repo.task.return_value = task
    repo.tags_for_tasks.return_value = [tag]
    participant = ProjectTaskParticipant(org_id=env.org, task_id=task.id, employee_id=uuid4())
    repo.participants_for_tasks.return_value = [participant]
    run(service.delete_task(env.scope, env.project.id, task.id))
    assert task.deleted_at == tag.deleted_at and task.deleted_at is not None
    assert task.deleted_by == tag.deleted_by == env.scope.user_id
    assert participant.deleted_at == task.deleted_at and participant.deleted_by == env.scope.user_id
    env.session.commit.assert_awaited_once()


def sql(query):
    return str(query.compile(dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True}))


def test_project_lookup_reuses_scope_and_selected_org():
    own, other = uuid4(), uuid4()
    user = AuthenticatedUser(auth_user_id=uuid4(), tenant_id=uuid4(), tenant_no="test", tenant_schema="t_test",
        user_id=uuid4(), org_id=own, org_ids=[own], permission_scopes={"mini:access": "organization"})
    session = NS(exec=AsyncMock(return_value=NS(first=lambda: None)))
    run(repo.project(session, BusinessScope(user, other), uuid4()))
    query = sql(session.exec.call_args.args[0])
    assert "deleted_at IS NULL" in query and "mini_project.org_id =" in query
    assert str(own) in query and str(other) in query


def test_employee_task_list_does_not_evaluate_management_scope(env, monkeypatch):
    user = AuthenticatedUser(
        auth_user_id=uuid4(), tenant_id=uuid4(), tenant_no="test", tenant_schema="t_test",
        user_id=uuid4(), org_id=env.org, org_ids=[env.org], permissions=["mini:task:self"],
        permission_scopes={"mini:task:self": "self"},
    )
    env.project.project_name = "本人项目"
    monkeypatch.setattr(service.employees, "current_binding", AsyncMock(return_value=[]))
    monkeypatch.setattr(repo, "page_tasks", AsyncMock(return_value=(0, [])))
    monkeypatch.setattr(repo, "projects", AsyncMock(return_value=[env.project]))
    monkeypatch.setattr(repo, "summary", AsyncMock(return_value={"total": 0, "done": 0, "estimated_hours": 0, "actual_hours": 0}))
    monkeypatch.setattr(repo, "project_tags", AsyncMock(return_value=[]))
    monkeypatch.setattr(repo, "organizations_for_projects", AsyncMock(return_value=[{"id": env.org, "org_name": "组织A"}]))
    organizations = AsyncMock(side_effect=AppException("data scope is not configured for permission: mini:access", status_code=403))
    monkeypatch.setattr(service.access_repository, "organizations", organizations)
    result = run(service.list_tasks(BusinessScope(user), page=1, page_size=20))
    assert result["total"] == 0
    assert result["projects"][0]["org_name"] == "组织A"
    organizations.assert_not_awaited()
    repo.employees.return_value = [{"id": "member"}, {"id": "other"}]
    repo.member_ids_for_projects.return_value = {env.project.id: ["member"]}
    options = run(service.task_options(BusinessScope(user)))
    assert [item["id"] for item in options["assignees"]] == ["member"]


def test_employee_org_names_come_from_visible_projects_only():
    session = NS(exec=AsyncMock(return_value=NS(all=lambda: [])))
    org_id = uuid4()
    run(repo.organizations_for_projects(session, [NS(org_id=org_id)]))
    query = sql(session.exec.call_args.args[0])
    assert "sys_org" in query and str(org_id) in query
    assert "deleted_at IS NULL" in query and "is_active" in query
    session.exec.reset_mock()
    assert run(repo.organizations_for_projects(session, [])) == []
    session.exec.assert_not_called()


def test_employee_task_queries_only_member_projects():
    user_id, org = uuid4(), uuid4()
    user = AuthenticatedUser(
        auth_user_id=uuid4(), tenant_id=uuid4(), tenant_no="test", tenant_schema="t_test",
        user_id=user_id, org_id=org, org_ids=[org], permissions=["mini:task:self"],
        permission_scopes={"mini:task:self": "self"},
    )
    session = NS(exec=AsyncMock(return_value=NS(all=lambda: [], one=lambda: 0)))
    scope = BusinessScope(user)
    run(repo.projects(session, scope))
    project_sql = sql(session.exec.call_args.args[0])
    assert "mini_project_employee" in project_sql and str(user_id) in project_sql
    assert "employment_status_code" in project_sql and "mini_employee_user.org_id" in project_sql
    assert str(org) not in project_sql
    session.exec.reset_mock()
    run(repo.page_tasks(session, scope, None, page=1, page_size=20))
    queries = [sql(call.args[0]) for call in session.exec.call_args_list]
    assert queries
    for query in queries:
        assert "mini_project_employee" in query and str(user_id) in query
        assert "mini_project_task.deleted_at IS NULL" in query
        assert str(org) not in query


def test_task_query_requires_same_parent_and_org():
    session = NS(exec=AsyncMock(return_value=NS(first=lambda: None)))
    org, project, task = uuid4(), uuid4(), uuid4()
    run(repo.task(session, org, project, task))
    query = sql(session.exec.call_args.args[0])
    assert all(str(value) in query for value in [org, project, task])
    assert "deleted_at IS NULL" in query and "FOR UPDATE" in query


def test_project_menu_moves_known_defaults_into_project_management_and_preserves_custom_parent():
    from app.modules.system.tenant_template import relocate_catalog_menu
    definition = next(menu for menu in MENUS if menu.key == "MiniProject")
    parent = NS(id=uuid4(), menu_key="MiniRoot")
    target = NS(id=uuid4(), menu_key="MiniProjectManagement", deleted_at=None)
    row = NS(parent_id=parent.id, sort_no=4)
    assert definition.parent_key == "MiniProjectManagement"
    assert relocate_catalog_menu(row, definition, {target.menu_key: target}, {parent.id: parent})
    assert row.parent_id == target.id and row.sort_no == 1
    row.parent_id = None
    assert relocate_catalog_menu(row, definition, {target.menu_key: target}, {})
    assert row.parent_id == target.id
    parent.menu_key = "CustomerCustom"
    row.parent_id = parent.id
    assert not relocate_catalog_menu(row, definition, {}, {parent.id: parent})
    assert row.parent_id == parent.id


def test_task_menu_and_independent_form_routes_are_declared():
    menus = {item.key: item for item in MENUS}
    assert menus["MiniProject"].name == "项目中心"
    assert menus["MiniTask"].name == "我的任务"
    space = menus["MiniProjectSpace"]
    assert not space.is_visible and space.permission_key == "mini:access"
    assert space.flex_form["route"]["meta"]["activePath"] == "/mini/project"
    assert menus["MiniProjectManagement"].parent_key is None
    assert {menus[key].parent_key for key in ["MiniProject", "MiniTask"]} == {"MiniProjectManagement"}
    assert menus["MiniTask"].component == "mini/task"
    for key in ["MiniTaskCreate", "MiniTaskEdit"]:
        assert menus[key].component == "mini/task-form"
        assert menus[key].permission_key == "mini:access"
        assert not menus[key].is_visible
        assert menus[key].flex_form["route"]["meta"]["activePath"] == "/mini/task"


def test_create_from_requirement_preserves_links_and_rejects_stale_version(env, monkeypatch):
    from app.modules.mini.models import RequirementTask
    env.scope.user.permissions = ["mini:access"]
    version = datetime.now(UTC)
    requirement = NS(id=uuid4(), org_id=env.org, updated_at=version, source_version_id=None)
    previous = NS(task_id=uuid4(), valid_to=None)
    monkeypatch.setattr(service.spec_repo, "requirement", AsyncMock(return_value=requirement))
    monkeypatch.setattr(service.spec_repo, "task_links", AsyncMock(return_value=[previous]))
    body = ProjectTaskBody(task_name="验证交付物")
    with pytest.raises(AppException) as error:
        run(service.save_task(env.scope, env.project.id, None, body, requirement_id=requirement.id,
                              requirement_version=version - timedelta(seconds=1)))
    assert error.value.status_code == 409
    env.session.add.assert_not_called()
    result = run(service.save_task(env.scope, env.project.id, None, body,
                                   requirement_id=requirement.id, requirement_version=version))
    links = [c.args[0] for c in env.session.add.call_args_list if isinstance(c.args[0], RequirementTask)]
    assert len(links) == 1 and links[0].requirement_id == requirement.id
    assert str(links[0].task_id) == result["id"] and previous.valid_to is None
    env.session.commit.assert_awaited_once()


def test_task_requirement_visibility_and_scope(env):
    session = NS(exec=AsyncMock(return_value=NS(all=lambda: [])))
    task = ProjectTask(project_id=env.project.id, org_id=env.org, task_name="交付")
    for manager, contracts in [(False, False), (True, False), (True, True)]:
        run(service.spec_repo.task_requirements(session, task, manager, contracts))
        query = sql(session.exec.call_args.args[0])
        assert "is_shared IS true" in query
        assert ("EXISTS" in query) == manager
        assert ("kind_code != 'contract'" in query) == (manager and not contracts)
        assert "deleted_at IS NULL" in query and "valid_to IS NULL" in query
        assert "project_id =" in query and "org_id =" in query and "task_id =" in query


def test_global_task_page_filters_both_task_and_project_scope_and_soft_delete(env):
    session = NS(exec=AsyncMock(side_effect=[NS(one=lambda: 0), NS(all=lambda: [])]))
    project_id, employee_id = uuid4(), uuid4()
    run(repo.page_tasks(session, env.scope, project_id, page=2, page_size=20,
                       assignee_employee_id=employee_id, tag="开发", keyword="a%b"))
    queries = [sql(call.args[0]) for call in session.exec.call_args_list]
    for query in queries:
        assert "mini_project_task.deleted_at IS NULL" in query
        assert "mini_project.deleted_at IS NULL" in query
        assert "mini_project_task.org_id = mini_project.org_id" in query
        assert str(env.org) in query and str(project_id) in query and str(employee_id) in query
        assert "mini_project_task_tag.deleted_at IS NULL" in query
    assert "LIMIT 20 OFFSET 20" in queries[1]


def test_my_work_requires_current_employee_binding(env, monkeypatch):
    monkeypatch.setattr(service.employees, "current_binding", AsyncMock(return_value=[]))
    with pytest.raises(AppException) as error:
        run(service.list_tasks(env.scope, work_view="mine", page=1, page_size=20))
    assert error.value.status_code == 403
    service.employees.current_binding.assert_awaited_once_with(env.session, env.scope.user_id)


def test_today_list_and_summary_apply_same_person_and_deadline(env, monkeypatch):
    employee = NS(id=uuid4(), org_id=env.org, employment_status_code="active")
    binding = NS(employee_id=employee.id, org_id=env.org)
    monkeypatch.setattr(service.employees, "current_binding", AsyncMock(return_value=[binding]))
    monkeypatch.setattr(service.employees, "active_employee", AsyncMock(return_value=employee))
    from app.framework.datetime_local import LOCAL_TIMEZONE
    monkeypatch.setattr(service, "local_now", lambda: datetime(2026, 12, 31, 23, 55, tzinfo=LOCAL_TIMEZONE))
    personal = run(service.work_scope(env.session, env.scope, "today"))
    assert personal["due_before"] == datetime(2027, 1, 1, tzinfo=LOCAL_TIMEZONE)
    session = NS(exec=AsyncMock(side_effect=[NS(one=lambda: 0), NS(all=lambda: []), NS(all=lambda: [])]))
    run(repo.page_tasks(session, env.scope, page=1, page_size=20, **personal))
    run(repo.summary(session, env.scope, **personal))
    for call in session.exec.call_args_list:
        query = sql(call.args[0])
        assert str(employee.id) in query and str(env.org) in query
        assert "assignee_employee_id" in query and "mini_project_task_participant.deleted_at IS NULL" in query
        assert "planned_end_at <" in query and "2027-01-01" in query
        assert "done" in query and "cancelled" in query


def test_task_insights_exclude_free_text_and_identity(env):
    row = ProjectTask(org_id=env.org, project_id=env.project.id, task_name="内部标题",
                      description="内部正文", assignee_employee_id=uuid4())
    repo.task.return_value = row
    result = run(service.task_insights(env.scope, env.project.id, row.id, "all"))
    assert result["id"] == str(row.id)
    assert not {"task_name", "description", "assignee_employee_id", "created_by", "flex_form"} & result.keys()
    repo.project.return_value = None
    with pytest.raises(AppException) as error:
        run(service.task_insights(env.scope, env.project.id, row.id, "all"))
    assert error.value.status_code == 404


def test_project_summary_counts_all_scoped_statuses(env):
    rows = [("done", 4, 10, 8, 0), ("blocked", 2, 5, 3, 90), ("cancelled", 1, 1, 0, 0)]
    session = NS(exec=AsyncMock(return_value=NS(all=lambda: rows)))
    project_id = uuid4()
    result = run(repo.summary(session, env.scope, project_id))
    assert result == {
        "total": 7, "done": 4, "progress_rate": 70, "estimated_hours": 16, "actual_hours": 11,
        "status_counts": {"done": 4, "blocked": 2, "cancelled": 1},
    }
    query = sql(session.exec.call_args.args[0])
    assert str(project_id) in query and str(env.org) in query
    assert "mini_project_task.deleted_at IS NULL" in query
    assert "mini_project.deleted_at IS NULL" in query
    assert "GROUP BY mini_project_task.status_code" in query
    assert "parent_task_id = mini_project_task.id" in query
    assert "mini_project_task_1.deleted_at IS NULL" in query


def outline_task(env, parent=None, **values):
    return ProjectTask(org_id=env.org, project_id=env.project.id, task_name="任务",
                       parent_task_id=parent.id if parent else None, **values)


def test_gantt_exposes_only_leaf_schedules_scoped_edges_and_milestone_labels(env, monkeypatch):
    from app.modules.mini.models import ProjectMilestone
    from app.modules.mini.ai_catalog import PROVIDER
    parent = outline_task(env)
    first = outline_task(env, parent, planned_start_at=datetime(2027, 1, 1, tzinfo=UTC))
    other = outline_task(env)
    mark = ProjectMilestone(org_id=env.org, project_id=env.project.id, title="验收",
                            due_date=datetime(2027, 2, 1).date(), acceptance_criteria="内部说明")
    monkeypatch.setattr(repo, "outline_rows", AsyncMock(return_value=[parent, first, other]))
    monkeypatch.setattr(service.dependencies, "graph", AsyncMock(return_value=[(first.id, other.id), (uuid4(), other.id)]))
    monkeypatch.setattr(service.milestone_repository, "milestones", AsyncMock(return_value=[mark]))
    data = run(service.gantt(env.scope, env.project.id))
    assert set(data["schedule"]) == {str(first.id), str(other.id)}
    assert data["dependencies"] == [{"from_id": first.id, "to_id": other.id}]
    assert data["milestones"][0]["due_date"] == "2027-02-01"
    assert "acceptance_criteria" not in data["milestones"][0]
    assert ("GET", "/api/mini/projects/{project_id}/gantt") in PROVIDER.deny_routes
    assert ("PATCH", "/api/mini/projects/{project_id}/gantt/{task_id}") in PROVIDER.deny_routes


def test_gantt_shift_lock_duration_history_and_stale_write(env):
    start = datetime(2028, 2, 28, 16, 35, 4, 123456, tzinfo=UTC)
    duration = timedelta(hours=32, minutes=10)
    row = outline_task(env, planned_start_at=start, planned_end_at=start + duration,
                       updated_at=datetime(2026, 1, 1, tzinfo=UTC))
    repo.task.return_value = row
    shift = ScheduleShift(days=2, updated_at=row.updated_at)
    run(service.shift_schedule(env.scope, env.project.id, row.id, shift))
    repo.project.assert_awaited_once_with(env.session, env.scope, env.project.id, lock=True)
    assert row.planned_start_at == start + timedelta(days=2)
    assert row.planned_end_at - row.planned_start_at == duration
    assert row.updated_by == env.scope.user_id and row.status_code == "todo"
    assert env.session.add.call_args.args[0].event_key == "rescheduled"
    with pytest.raises(AppException) as error:
        run(service.shift_schedule(env.scope, env.project.id, row.id, shift))
    assert error.value.status_code == 409
    env.session.commit.assert_awaited_once()


def test_gantt_shift_rejects_parent_incomplete_foreign_and_readonly(env, monkeypatch):
    row = outline_task(env)
    shift = ScheduleShift(days=-1, updated_at=row.updated_at)
    args = env.scope, env.project.id, row.id, shift
    repo.task.side_effect = [None, row, row]
    repo.has_children.side_effect = [True, False]
    for code in (404, 409, 422):
        with pytest.raises(AppException) as error:
            run(service.shift_schedule(*args))
        assert error.value.status_code == code
    monkeypatch.setattr(repo, "manages_projects", lambda user: False)
    with pytest.raises(AppException) as error:
        run(service.shift_schedule(*args))
    assert error.value.status_code == 403
    env.session.commit.assert_not_awaited()


@pytest.mark.parametrize("days", [0, 0.5, True, -3661, 3661])
def test_gantt_invalid_shift(days):
    with pytest.raises(ValidationError):
        ScheduleShift(days=days, updated_at="2027-01-01T00:00:00Z")


def test_dependency_graph_rejects_direct_indirect_and_duplicate_edges():
    edges = [(1, 2), (2, 3), (1, 4), (4, 3)]
    for first, last in [(2, 2), (3, 1), (2, 1), (1, 4)]:
        with pytest.raises(AppException):
            service.check_dependency_graph(edges, first, last)
    service.check_dependency_graph(edges, 4, 2)
    service.check_dependency_graph([(i, i + 1) for i in range(1500)], 2000, 0)


def test_dependency_queries_scope_both_ends_and_omit_deleted(env):
    from app.modules.mini.models import TaskDependency
    for fields in [(), (TaskDependency.predecessor_task_id, TaskDependency.task_id)]:
        query = sql(service.dependencies.active_pairs(env.org, env.project.id, *fields))
        assert query.count(str(env.org)) == 3 and query.count(str(env.project.id)) == 2
        assert query.count("deleted_at IS NULL") == 2 and "valid_to IS NULL" in query
    table = TaskDependency.__table__
    assert table.comment and all(c.comment for c in table.columns)
    assert all(fk.ondelete == "RESTRICT" for fk in table.foreign_keys)
    assert any(i.unique and i.dialect_options["postgresql"]["where"] is not None for i in table.indexes)


def test_dependency_create_remove_and_reverse_view(env, monkeypatch):
    from app.modules.mini.models import TaskDependency
    a, b = outline_task(env), outline_task(env)
    repo.task.side_effect = [b, a, b, a]
    monkeypatch.setattr(service.dependencies, "graph", AsyncMock(return_value=[]))
    args = (env.scope, env.project.id, b.id, a.id)
    run(service.change_dependency(*args))
    link, source_event, target_event = [call.args[0] for call in env.session.add.call_args_list]
    assert isinstance(link, TaskDependency) and link.org_id == env.org
    assert link.task_id == b.id and link.predecessor_task_id == a.id
    assert {source_event.task_id, target_event.task_id} == {a.id, b.id}
    service.dependencies.neighbors.return_value = [(link, "设计", "todo", "开发", "todo")]
    assert run(service.task_links(env.session, b))["predecessors"][0]["id"] == str(a.id)
    assert run(service.task_links(env.session, a))["successors"][0]["id"] == str(b.id)
    run(service.change_dependency(*args, remove=True))
    assert link.valid_to >= link.valid_from and env.session.commit.await_count == 2
    repo.project.assert_called_with(env.session, env.scope, env.project.id, lock=True)


@pytest.mark.parametrize("first_status", ["todo", "blocked", "cancelled", "in_progress"])
def test_dependency_blocks_start_finish_split_and_delete(env, first_status):
    a, b = outline_task(env, status_code=first_status), outline_task(env)
    repo.task.return_value = b
    link = NS(task_id=b.id, predecessor_task_id=a.id)
    service.dependencies.neighbors.return_value = [(link, "设计", first_status, "开发", "todo")]
    service.dependencies.linked.return_value = True
    for status in ["in_progress", "done"]:
        with pytest.raises(AppException) as error:
            run(service.save_task(env.scope, env.project.id, b.id, ProjectTaskPatch(status_code=status)))
        assert error.value.status_code == 409
    with pytest.raises(AppException):
        run(service.delete_task(env.scope, env.project.id, b.id))
    with pytest.raises(AppException):
        run(service.check_split(env.session, env.project, a.id))
    env.session.commit.assert_not_awaited()
    service.dependencies.neighbors.return_value = [(link, "设计", "done", "开发", "in_progress")]
    run(service.check_dependency_status(env.session, b, "in_progress"))
    a.status_code = "done"
    with pytest.raises(AppException):
        run(service.check_dependency_status(env.session, a, "todo"))


def test_dependency_rejects_foreign_parent_and_retroactive_block(env, monkeypatch):
    a, b = outline_task(env), outline_task(env, status_code="done")
    repo.task.side_effect = [b, None, b, a, b, a]
    repo.has_children.side_effect = [True, False, False]
    monkeypatch.setattr(service.dependencies, "graph", AsyncMock(return_value=[]))
    for code in (404, 422, 409):
        with pytest.raises(AppException) as error:
            run(service.change_dependency(env.scope, env.project.id, b.id, a.id))
        assert error.value.status_code == code
    env.session.commit.assert_not_awaited()


def test_outline_leaf_totals_and_original_hours(env):
    root = outline_task(env, estimated_hours=Decimal("100"), status_code="done")
    group = outline_task(env, root, actual_hours=Decimal("80"))
    a = outline_task(env, group, estimated_hours=Decimal("0.11"), status_code="done")
    b = outline_task(env, root, estimated_hours=Decimal("0.22"), actual_hours=Decimal("1.5"))
    item = TaskOutline([root, group, a, b]).items[0]
    assert item["children"][0]["children"][0]["number"] == "1.1.1"
    assert item["children"][1]["number"] == "1.2"
    assert item["done"] == 1 and item["total"] == 2 and item["status_code"] is None
    assert item["estimated_hours"] == Decimal("0.33") and item["actual_hours"] == Decimal("1.5")
    assert root.estimated_hours == 100 and group.actual_hours == 80
    restored = TaskOutline([root]).items[0]
    assert restored["estimated_hours"] == 100 and restored["done"] == restored["total"] == 1


def test_outline_query_scopes_project_and_loads_both_parents_and_leaves(env):
    session = NS(exec=AsyncMock(return_value=NS(all=lambda: [])))
    run(repo.outline_rows(session, env.scope, env.project))
    query = sql(session.exec.call_args.args[0])
    assert str(env.project.id) in query and str(env.org) in query
    assert "mini_project_task.deleted_at IS NULL" in query and "mini_project.deleted_at IS NULL" in query
    assert "mini_project_task.description" not in query and "NOT (EXISTS" not in query
    assert "ORDER BY mini_project_task.sort_order, mini_project_task.id" in query


def test_outline_model_and_ai_boundary():
    from app.modules.mini.ai_catalog import PROVIDER
    table = ProjectTask.__table__
    parent = table.c.parent_task_id
    fk = next(iter(parent.foreign_keys))
    assert parent.nullable and fk.column is table.c.id and fk.ondelete == "RESTRICT"
    assert table.c.sort_order.server_default is not None and not table.c.sort_order.nullable
    assert parent.comment and table.c.sort_order.comment
    path = "/api/mini/projects/{project_id}/wbs"
    assert {("GET", path), ("POST", path + "/{parent_id}/children"),
            ("PATCH", path + "/{task_id}")} <= PROVIDER.deny_routes


def test_outline_rejects_cycles_foreign_ids_stale_order_and_deep_subtree(env):
    chain = [outline_task(env)]
    for _ in range(4):
        chain.append(outline_task(env, chain[-1]))
    other = outline_task(env)
    child = outline_task(env, other)
    tree = TaskOutline([*chain, other, child])
    tree.check_parent(chain[2].id, other.id)
    for parent, identity in [(chain[0].id, chain[0].id), (child.id, other.id),
                             (chain[3].id, other.id), (uuid4(), other.id), (chain[4].id, None)]:
        with pytest.raises(AppException):
            tree.check_parent(parent, identity)
    with pytest.raises(AppException):
        tree.move_order(other.id, TaskMove(parent_task_id=None, before_task_id=child.id, revision=tree.revision))
    with pytest.raises(AppException) as error:
        tree.move_order(other.id, TaskMove(parent_task_id=None, revision="0" * 64))
    assert error.value.status_code == 409
    with pytest.raises(AppException):
        TaskOutline([child])


def test_outline_move_reorders_under_project_lock(env, monkeypatch):
    a, b = outline_task(env), outline_task(env)
    c = outline_task(env, a)
    rows = [a, b, c]
    monkeypatch.setattr(repo, "outline_rows", AsyncMock(return_value=rows))
    body = TaskMove(parent_task_id=None, before_task_id=b.id, revision=TaskOutline(rows).revision)
    run(service.move_task(env.scope, env.project.id, c.id, body))
    assert c.parent_task_id is None and [a.sort_order, c.sort_order, b.sort_order] == [1, 2, 3]
    repo.project.assert_awaited_once_with(env.session, env.scope, env.project.id, lock=True)
    env.session.commit.assert_awaited_once()
    assert TaskOutline(rows).revision != body.revision


def test_child_creation_reuses_save_and_respects_milestones(env, monkeypatch):
    parent = outline_task(env)
    monkeypatch.setattr(repo, "outline_rows", AsyncMock(return_value=[parent]))
    linked = AsyncMock(return_value=True)
    monkeypatch.setattr(service.milestone_repository, "linked_task", linked)
    body = ProjectTaskBody(task_name="下级")
    with pytest.raises(AppException) as error:
        run(service.save_task(env.scope, env.project.id, None, body, parent_id=parent.id))
    assert error.value.status_code == 409
    env.session.commit.assert_not_awaited()
    linked.return_value = False
    result = run(service.save_task(env.scope, env.project.id, None, body, parent_id=parent.id))
    assert result["parent_task_id"] == str(parent.id)
    env.session.commit.assert_awaited_once()


def test_parent_cannot_be_deleted_or_have_hours_or_status_overwritten(env):
    row = outline_task(env)
    repo.task.return_value = row
    repo.has_children.return_value = True
    for action in [service.delete_task(env.scope, env.project.id, row.id),
                   service.save_task(env.scope, env.project.id, row.id, ProjectTaskPatch(actual_hours=4)),
                   service.save_task(env.scope, env.project.id, row.id, ProjectTaskPatch(status_code="done"))]:
        with pytest.raises(AppException) as error:
            run(action)
        assert error.value.status_code == 409
    env.session.commit.assert_not_awaited()


def test_task_options_only_publish_authorized_project_org_rosters(env, monkeypatch):
    env.project.project_name = "项目A"
    person = {"id": str(uuid4()), "full_name": "测试员工", "employee_no": "E01", "employment_status_code": "active"}
    monkeypatch.setattr(repo, "projects", AsyncMock(return_value=[env.project]))
    monkeypatch.setattr(repo, "project_tags", AsyncMock(return_value=[]))
    monkeypatch.setattr(service.access_repository, "organizations", AsyncMock(return_value=[{"id": env.org, "org_name": "组织A"}]))
    repo.employees.return_value = [person]
    result = run(service.task_options(env.scope))
    assert result["projects"][0]["org_id"] == str(env.org)
    assert result["assignees"][0]["employee_no"] == "E01"
    assert result["assignees"][0]["org_id"] == str(env.org)
    repo.employees.assert_awaited_once_with(env.session, env.org)


def test_roster_query_stays_on_employee_and_person_without_authentication_data():
    session = NS(exec=AsyncMock(return_value=NS(all=lambda: [])))
    org_id = uuid4()
    run(repo.employees(session, org_id))
    query = sql(session.exec.call_args.args[0])
    assert "mini_employee" in query and "md_person.full_name" in query
    assert "sys_user" not in query and "auth_user" not in query
    assert "mini_employee.deleted_at IS NULL" in query and str(org_id) in query


def test_detail_validates_project_and_task_before_loading_references(env):
    with pytest.raises(AppException) as error:
        run(service.task_detail(env.scope, env.project.id, uuid4()))
    assert error.value.status_code == 404
    repo.employees.assert_not_awaited()
    repo.tags_for_tasks.assert_not_awaited()


@pytest.mark.parametrize("changes", [{}, {"project_id": str(uuid4())}, {"task_name": "不允许行内改名"},
    {"status_code": None}, {"actual_hours": None}, {"actual_hours": "-1"}, {"estimated_hours": "0.001"},
    {"participant_employee_ids": None}, {"participant_employee_ids": ["not-a-uuid"]}])
def test_invalid_partial_update(changes):
    with pytest.raises(ValidationError):
        ProjectTaskPatch(**changes)


def test_patch_merges_with_locked_task_and_preserves_unrelated_fields(env):
    row = ProjectTask(org_id=env.org, project_id=env.project.id, task_name="原任务", description="验收要求",
                      status_code="in_progress", estimated_hours=Decimal("8.50"), actual_hours=Decimal("1.25"))
    repo.task.return_value = row
    repo.tags_for_tasks.return_value = [ProjectTaskTag(org_id=env.org, task_id=row.id, tag_name="开发")]
    employee_id = uuid4()
    repo.participants_for_tasks.return_value = [ProjectTaskParticipant(org_id=env.org, task_id=row.id, employee_id=employee_id)]
    result = run(service.save_task(env.scope, env.project.id, row.id, ProjectTaskPatch(status_code="done")))
    assert result["status_code"] == "done" and result["completed_at"]
    assert result["task_name"] == "原任务" and result["description"] == "验收要求"
    assert result["actual_hours"] == 1.25 and result["estimated_hours"] == 8.5
    assert result["tags"] == ["开发"] and result["participant_employee_ids"] == [str(employee_id)]
    env.session.commit.assert_awaited_once()


def test_partial_plan_update_validates_against_existing_other_endpoint(env):
    start = datetime(2026, 12, 12, 9, tzinfo=UTC)
    end = datetime(2026, 12, 12, 18, tzinfo=UTC)
    row = ProjectTask(org_id=env.org, project_id=env.project.id, task_name="任务", planned_start_at=start, planned_end_at=end)
    repo.task.return_value = row
    with pytest.raises(AppException) as error:
        run(service.save_task(env.scope, env.project.id, row.id,
            ProjectTaskPatch(planned_end_at=datetime(2026, 12, 12, 8, tzinfo=UTC))))
    assert error.value.status_code == 422 and "不能早于" in error.value.message
    assert row.planned_end_at == end
    env.session.commit.assert_not_awaited()


def test_participants_deduplicate_and_persist_as_relations(env):
    employee_id = uuid4()
    repo.employees.return_value = [{"id": str(employee_id), "full_name": "参与者", "employment_status_code": "active"}]
    body = ProjectTaskBody(task_name="任务", participant_employee_ids=[employee_id, employee_id])
    assert body.participant_employee_ids == [employee_id]
    result = run(service.save_task(env.scope, env.project.id, None, body))
    links = [call.args[0] for call in env.session.add.call_args_list if isinstance(call.args[0], ProjectTaskParticipant)]
    assert len(links) == 1 and links[0].employee_id == employee_id and links[0].org_id == env.org
    assert result["participant_employee_ids"] == [str(employee_id)]
    assert result["participants"] == [{"employee_id": str(employee_id), "full_name": "参与者"}]


def test_new_participant_rejects_cross_org_or_inactive_roster_member(env):
    employee_id = uuid4()
    for people in [[], [{"id": str(employee_id), "employment_status_code": "resigned"}]]:
        repo.employees.return_value = people
        with pytest.raises(AppException) as error:
            run(service.save_task(env.scope, env.project.id, None,
                ProjectTaskBody(task_name="任务", participant_employee_ids=[employee_id])))
        assert error.value.status_code == 422
    env.session.commit.assert_not_awaited()


def test_participant_removal_soft_deletes_relationship_and_keeps_other_fields(env):
    row = ProjectTask(org_id=env.org, project_id=env.project.id, task_name="任务", actual_hours=Decimal("4"))
    link = ProjectTaskParticipant(org_id=env.org, task_id=row.id, employee_id=uuid4())
    repo.task.return_value = row
    repo.participants_for_tasks.return_value = [link]
    result = run(service.save_task(env.scope, env.project.id, row.id, ProjectTaskPatch(participant_employee_ids=[])))
    assert link.deleted_at and link.deleted_by == env.scope.user_id
    assert result["participant_employee_ids"] == [] and result["actual_hours"] == 4


def test_participant_model_uses_standard_fields_scoped_foreign_keys_and_unique_active_relation():
    table = ProjectTaskParticipant.__table__
    assert table.schema is None and table.comment and all(column.comment for column in table.columns)
    assert {"org_id", "created_by", "updated_by", "deleted_at", "deleted_by", "flex_form"} <= set(table.columns.keys())
    assert all(fk.ondelete == "RESTRICT" for fk in table.foreign_keys)
    unique = next(index for index in table.indexes if index.unique)
    assert [column.name for column in unique.columns] == ["task_id", "employee_id"]
    assert "deleted_at is null" in str(unique.dialect_options["postgresql"]["where"])


def test_older_full_update_without_participant_field_preserves_existing_links(env):
    row = ProjectTask(org_id=env.org, project_id=env.project.id, task_name="任务")
    link = ProjectTaskParticipant(org_id=env.org, task_id=row.id, employee_id=uuid4())
    repo.task.return_value = row
    repo.participants_for_tasks.return_value = [link]
    result = run(service.save_task(env.scope, env.project.id, row.id, ProjectTaskBody(task_name="任务修改")))
    assert result["participant_employee_ids"] == [str(link.employee_id)]
    assert link.deleted_at is None


def test_participant_lookup_filters_parent_soft_delete_and_org_consistency():
    session = NS(exec=AsyncMock(return_value=NS(all=lambda: [])))
    org_id, task_id = uuid4(), uuid4()
    run(repo.participants_for_tasks(session, org_id, [task_id]))
    query = sql(session.exec.call_args.args[0])
    assert "mini_project_task_participant.org_id = mini_project_task.org_id" in query
    assert "mini_project_task_participant.deleted_at IS NULL" in query
    assert "mini_project_task.deleted_at IS NULL" in query
    assert str(org_id) in query and str(task_id) in query


def test_same_employee_can_manage_only_their_project_and_loses_access_on_handover(env, monkeypatch):
    employee = NS(id=uuid4(), org_id=env.org, employment_status_code="active")
    scope = BusinessScope(env.scope.user.model_copy(update={
        "permissions": ["mini:task:self"], "permission_scopes": {"mini:task:self": "self"}}))
    monkeypatch.setattr(service.employees, "current_binding", AsyncMock(return_value=[
        NS(employee_id=employee.id, org_id=env.org)]))
    monkeypatch.setattr(service.employees, "active_employee", AsyncMock(return_value=employee))
    first, second = [NS(id=uuid4(), org_id=env.org, project_no=name, project_name=name,
                        manager_employee_id=identity, status_code="active", planned_end_date=None,
                        pipeline_amount=1234) for name, identity in [("A", employee.id), ("B", uuid4())]]
    monkeypatch.setattr(repo, "employee_projects", AsyncMock(return_value=[first, second]))
    result = run(service.project_memberships(scope))
    assert [p["is_manager"] for p in result] == [True, False]
    assert all("pipeline_amount" not in p for p in result)
    repo.project.side_effect = lambda session, scope, key, **kwargs: {first.id: first, second.id: second}.get(key)
    task = ProjectTask(org_id=env.org, project_id=first.id, task_name="分解", priority_code="normal")
    repo.task.return_value = task
    patch = ProjectTaskPatch(priority_code="high")
    run(service.save_task(scope, first.id, task.id, patch))
    assert task.priority_code == "high"
    first.manager_employee_id = uuid4()
    for project in [first, second]:
        for action in (service.save_task(scope, project.id, task.id, patch),
                       service.delete_task(scope, project.id, task.id),
                       service.change_dependency(scope, project.id, task.id, uuid4())):
            with pytest.raises(AppException) as denied:
                run(action)
            assert denied.value.status_code == 403
    with pytest.raises(AppException) as missing:
        run(service.delete_task(scope, uuid4(), task.id))
    assert missing.value.status_code == 404
    env.session.commit.assert_awaited_once()


def test_member_center_query_uses_active_membership_and_excludes_financial_fields():
    employee = NS(id=uuid4(), org_id=uuid4())
    session = NS(exec=AsyncMock(return_value=NS(all=lambda: [])))
    run(repo.employee_projects(session, employee))
    query = sql(session.exec.call_args.args[0])
    assert str(employee.id) in query and str(employee.org_id) in query
    assert "mini_project_employee.deleted_at IS NULL" in query and "mini_project.deleted_at IS NULL" in query
    assert "pipeline_amount" not in query and "manager_employee_id" in query


def test_progress_rollup_and_status_transitions():
    root = ProjectTask(org_id=uuid4(), project_id=uuid4(), task_name="父任务", status_code="done")
    def child(parent, status, rate):
        return ProjectTask(org_id=root.org_id, project_id=root.project_id, task_name="子任务",
                           parent_task_id=parent.id, status_code=status, progress_rate=rate)
    branch = child(root, "todo", 0)
    done = child(branch, "done", 0)
    partial = child(branch, "blocked", 50)
    waiting = child(root, "todo", 0)
    tree = service.TaskOutline([root, branch, done, partial, waiting])
    assert tree.items[0]["progress_rate"] == 50
    assert tree.items[0]["children"][0]["progress_rate"] == 75
    repo.apply_task_status(partial, "done", uuid4(), datetime.now(UTC))
    assert partial.progress_rate == 100
    repo.apply_task_status(partial, "in_progress", uuid4(), datetime.now(UTC))
    assert partial.progress_rate == 0
