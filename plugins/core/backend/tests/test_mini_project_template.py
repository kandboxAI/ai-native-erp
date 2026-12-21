"""项目模板离线回归：独立定义、权限边界、日期及事务。"""
from contextlib import asynccontextmanager
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import pytest
from pydantic import ValidationError
from sqlalchemy.dialects.postgresql import dialect
from sqlalchemy.schema import CreateTable

from app.auth.schemas import AuthenticatedUser
from app.core.exceptions import AppException
from app.modules.mini import project_template_service as templates, service
from app.modules.mini.ai_catalog import PROVIDER
from app.modules.mini.models import ProjectTask, ProjectMilestone, ProjectTemplate, SampleProject
from app.modules.mini.project_template_schemas import TemplatePlan
from app.modules.mini.scoped_service import BusinessScope
from app.modules.mini.task_outline import TaskOutline


def run(coro):
    try:
        coro.send(None)
    except StopIteration as done:
        return done.value
    finally:
        coro.close()
    raise AssertionError("测试不允许真实 I/O")


@pytest.fixture
def env(monkeypatch):
    org, user = uuid4(), uuid4()
    project = SampleProject(org_id=org, project_name="源项目", planned_start_date=date(2026, 1, 1))
    common = dict(org_id=org, project_id=project.id)
    root = ProjectTask(**common, task_name="实施")
    first = ProjectTask(**common, parent_task_id=root.id, task_name="设计", estimated_hours=Decimal("2.50"),
                        actual_hours=Decimal("8"), status_code="done", assignee_employee_id=uuid4(),
                        planned_start_at=datetime(2026, 1, 1, 16, 30, tzinfo=UTC), description="客户资料")
    last = ProjectTask(**common, parent_task_id=root.id, task_name="验收", priority_code="high",
                       planned_end_at=datetime(2026, 1, 3, 8, tzinfo=UTC))
    mark = ProjectMilestone(**common, title="终验", due_date=date(2026, 1, 5), status_code="accepted",
                            acceptance_criteria="确认交付", review_note="不带入新项目")
    tree = TaskOutline([root, first, last])
    edges = [(first.id, last.id)]
    links = [NS(milestone_id=mark.id, task_id=last.id)]
    definition = templates.snapshot(project, tree, edges, [mark], links)
    row = ProjectTemplate(org_id=org, template_name="实施模板", plan_config=definition.model_dump(mode="json"))
    session = NS(add_all=Mock(), flush=AsyncMock(), commit=AsyncMock())

    @asynccontextmanager
    async def context():
        yield session

    monkeypatch.setattr(service, "get_session_context", context)
    monkeypatch.setattr(templates.repo, "get", AsyncMock(return_value=row))
    monkeypatch.setattr(service.repository, "list_projects", AsyncMock(return_value=[]))
    monkeypatch.setattr(service.repository, "list_flex_fields", AsyncMock(return_value=[]))
    monkeypatch.setattr(service.repository, "project_member_map", AsyncMock(return_value={}))
    session.add = Mock()
    payload = {"project_name": "新项目", "template_id": row.id, "template_updated_at": row.updated_at,
               "planned_start_date": date(2028, 2, 28)}
    return NS(org=org, user=user, project=project, tree=tree, edges=edges, mark=mark, links=links,
              row=row, session=session, payload=payload)


def test_template_creates_independent_graph_and_shifts_across_leap_day(env):
    result = run(service.save_project(env.org, env.user, None, env.payload))
    env.session.commit.assert_awaited_once()
    env_args = (env.session, env.org, env.row.id)
    templates.repo.get.assert_awaited_once_with(*env_args, lock=True)
    assert str(result["planned_end_date"]) == "2028-03-03"
    root, a, b, mark = env.session.add_all.call_args_list[0].args[0]
    edge, link = env.session.add_all.call_args_list[1].args[0]
    assert a.parent_task_id == b.parent_task_id == root.id and root.id not in env.tree.tasks
    assert a.status_code == "todo" and a.actual_hours == 0 and a.estimated_hours == Decimal("2.50")
    assert a.assignee_employee_id is None and a.description is None and a.completed_at is None
    assert a.planned_start_at.isoformat() == "2028-02-29T00:30:00+08:00" and a.planned_end_at is None
    assert b.planned_end_at.isoformat() == "2028-03-01T16:00:00+08:00" and b.priority_code == "high"
    assert mark.status_code == "active" and mark.review_note is None and mark.due_date == date(2028, 3, 3)
    assert mark.acceptance_criteria == env.mark.acceptance_criteria
    assert (edge.predecessor_task_id, edge.task_id) == (a.id, b.id)
    assert link.task_id == b.id and link.milestone_id == mark.id
    assert all(row.org_id == env.org and row.created_by == env.user for row in (root, a, b, mark, link, edge))
    assert all(str(row.project_id) == str(result["id"]) for row in (root, a, b, mark))
    assert not any(str(key) in str(env.row.plan_config) for key in env.tree.tasks)


def test_snapshot_fallback_and_deleted_reference(env):
    env.project.planned_start_date = None
    args = env.project, env.tree, env.edges, [env.mark], env.links
    plan = templates.snapshot(*args)
    assert plan.tasks[1].start_day == 0 and plan.milestones[0].due_day == 3
    env.links[0].task_id = uuid4()
    with pytest.raises(AppException):
        templates.snapshot(*args)


@pytest.mark.parametrize("case", ["cycle", "group", "orphan", "repeat", "identity", "time", "milestone"])
def test_template_invalid_definition(env, case):
    raw = env.row.plan_config
    parent, first, last = raw["tasks"]
    if case == "cycle":
        first["predecessors"] = [last["number"]]
    elif case == "group":
        last["predecessors"] = [parent["number"]]
    elif case == "orphan":
        first["number"] = "9.1"
    elif case == "repeat":
        first["number"] = parent["number"]
    elif case == "identity":
        first["assignee_employee_id"] = str(uuid4())
    elif case == "time":
        first["start_time"] = None
    else:
        raw["milestones"][0]["task_numbers"] = ["99"]
    with pytest.raises(ValidationError):
        TemplatePlan.model_validate(raw)


@pytest.mark.parametrize("case", ["disabled", "missing", "stale", "no_start", "overflow"])
def test_template_rejected_before_project_write(env, case):
    if case == "disabled":
        env.row.is_active = False
    elif case == "missing":
        templates.repo.get.return_value = None
    elif case == "stale":
        env.payload["template_updated_at"] -= timedelta(seconds=1)
    elif case == "no_start":
        env.payload["planned_start_date"] = None
    else:
        env.payload["planned_start_date"] = date.max
    with pytest.raises(AppException):
        run(service.save_project(env.org, env.user, None, env.payload))
    env.session.add.assert_not_called()
    env.session.commit.assert_not_awaited()


def test_link_failure_never_commits_partial_project(env):
    env.session.flush.side_effect = [None, None, RuntimeError("关联失败")]
    with pytest.raises(RuntimeError, match="关联失败"):
        run(service.save_project(env.org, env.user, None, env.payload))
    env.session.commit.assert_not_awaited()


def test_template_ddl_catalog_scope_and_route_policy():
    table = ProjectTemplate.__table__
    assert table.schema is None and table.comment and all(c.comment for c in table.columns)
    assert "plan_config JSONB NOT NULL" in str(CreateTable(table).compile(dialect=dialect()))
    assert all(fk.ondelete == "RESTRICT" for fk in table.foreign_keys)
    org = uuid4()
    user = AuthenticatedUser(auth_user_id=uuid4(), tenant_id=uuid4(), tenant_no="test", tenant_schema="t_test",
        user_id=uuid4(), org_id=org, org_ids=[org], permission_scopes={"mini:access": "organization"})
    session = NS(exec=AsyncMock(return_value=NS(all=lambda: [], first=lambda: None)))
    run(templates.repo.catalog(session, BusinessScope(user, org)))
    run(templates.repo.get(session, org, uuid4(), lock=True))
    for call in session.exec.call_args_list:
        sql = str(call.args[0].compile(dialect=dialect(), compile_kwargs={"literal_binds": True}))
        assert str(org) in sql and "mini_project_template.deleted_at IS NULL" in sql
    assert "FOR UPDATE" in sql
    assert len([path for _, path in PROVIDER.deny_routes if "template" in path]) == 6
