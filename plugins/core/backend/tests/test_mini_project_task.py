"""项目任务输入、组织隔离、任务归属和完成/重开事务；不访问真实数据库。"""
from contextlib import asynccontextmanager
from datetime import UTC, datetime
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
from app.modules.mini.project_task_schemas import ProjectTaskBody, ProjectTaskPatch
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
    return NS(org=org, project=project, scope=BusinessScope(user), session=session)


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


def test_employee_can_change_status_but_not_other_task_fields(env):
    user = AuthenticatedUser(
        auth_user_id=uuid4(), tenant_id=uuid4(), tenant_no="test", tenant_schema="t_test",
        user_id=uuid4(), org_id=env.org, org_ids=[env.org], permissions=["mini:task:self"],
        permission_scopes={"mini:task:self": "self"},
    )
    scope = BusinessScope(user)
    row = ProjectTask(org_id=env.org, project_id=env.project.id, task_name="任务", status_code="todo")
    repo.task.return_value = row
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
    assert menus["MiniProjectManagement"].parent_key is None
    assert {menus[key].parent_key for key in ["MiniProject", "MiniTask"]} == {"MiniProjectManagement"}
    assert menus["MiniTask"].component == "mini/task"
    for key in ["MiniTaskCreate", "MiniTaskEdit"]:
        assert menus[key].component == "mini/task-form"
        assert menus[key].permission_key == "mini:access"
        assert not menus[key].is_visible
        assert menus[key].flex_form["route"]["meta"]["activePath"] == "/mini/task"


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
