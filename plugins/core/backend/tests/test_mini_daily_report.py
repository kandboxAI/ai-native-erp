"""日报身份、范围、并发唯一性与关联校验；不连接真实数据库。"""
from contextlib import asynccontextmanager
from datetime import date, timedelta
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import pytest
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import IntegrityError

from app.auth.schemas import AuthenticatedUser
from app.core.exceptions import AppException
from app.modules.mini import daily_report_repository as repo, daily_report_service as service
from app.modules.mini.catalog import MENUS
from app.modules.mini.models import DailyReport
from app.modules.mini.daily_report_schemas import DailyReportBody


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
    org, employee_id, user_id = uuid4(), uuid4(), uuid4()
    user = AuthenticatedUser(auth_user_id=uuid4(), tenant_id=uuid4(), tenant_no="test", tenant_schema="t_test",
        user_id=user_id, org_id=org, org_ids=[org], enabled_plugin_keys=["mini"],
        permissions=[service.SELF_PERMISSION], permission_scopes={service.SELF_PERMISSION: "self"})
    employee = NS(id=employee_id, org_id=org, personnel_type_code="internal", employment_status_code="active")
    session = NS(commit=AsyncMock(), flush=AsyncMock(), add=Mock())
    @asynccontextmanager
    async def context():
        yield session
    monkeypatch.setattr(service, "get_session_context", context)
    monkeypatch.setattr(service.employees, "current_binding", AsyncMock(return_value=[NS(employee_id=employee_id, org_id=org)]))
    monkeypatch.setattr(service.employees, "active_employee", AsyncMock(return_value=employee))
    monkeypatch.setattr(service.employees, "own_org_name", AsyncMock(return_value="组织"))
    monkeypatch.setattr(service.employees, "display_name", AsyncMock(return_value="员工"))
    monkeypatch.setattr(repo, "same_day", AsyncMock(return_value=None))
    monkeypatch.setattr(repo, "own_report", AsyncMock(return_value=None))
    monkeypatch.setattr(repo, "employee_projects", AsyncMock(return_value=[]))
    monkeypatch.setattr(repo, "employee_tasks", AsyncMock(return_value=[]))
    monkeypatch.setattr(repo, "labels", AsyncMock(return_value={}))
    return NS(user=user, employee=employee, session=session, body=DailyReportBody(report_date=date(2026, 1, 1), work_content="完成需求分析"))


@pytest.mark.parametrize("payload", [
    {"work_content": "  "}, {"work_content": "x" * 10001}, {"next_plan": "x" * 5001},
    {"employee_id": str(uuid4())}, {"user_id": str(uuid4())}, {"org_id": str(uuid4())},
    {"task_id": str(uuid4())},
])
def test_rejects_invalid_content_and_client_identity(payload):
    with pytest.raises(ValidationError):
        DailyReportBody(**{"report_date": "2026-01-01", "work_content": "工作", **payload})


def test_self_permission_is_independent_of_reimbursement(env):
    result = run(service.save_report(env.user, None, env.body))
    row = env.session.add.call_args.args[0]
    assert row.org_id == env.employee.org_id and row.employee_id == env.employee.id
    assert row.user_id == env.user.user_id == row.created_by == row.updated_by
    assert result["can_edit"] is True and "user_id" not in result and "flex_form" not in result
    env.session.commit.assert_awaited_once()


@pytest.mark.parametrize("problem", ["binding", "org", "resigned", "outsourced", "disabled_org"])
def test_invalid_binding_blocks_submission(env, problem):
    if problem == "binding": service.employees.current_binding.return_value = []
    if problem == "org": env.employee.org_id = uuid4()
    if problem == "resigned": env.employee.employment_status_code = "resigned"
    if problem == "outsourced": env.employee.personnel_type_code = "outsourced"
    if problem == "disabled_org": service.employees.own_org_name.return_value = None
    with pytest.raises(AppException) as error:
        run(service.save_report(env.user, None, env.body))
    assert error.value.status_code == 403
    env.session.commit.assert_not_awaited()


def test_no_permission_or_disabled_plugin_blocks_access(env):
    env.user.permissions = []
    with pytest.raises(AppException): run(service.options(env.user))
    env.user.permissions = [service.SELF_PERMISSION]
    env.user.enabled_plugin_keys = []
    with pytest.raises(AppException): run(service.save_report(env.user, None, env.body))


def test_options_allow_bound_employee_to_create(env):
    result = run(service.options(env.user))
    assert result["can_write"] is True
    assert result["write_unavailable_reason"] == ""


def test_options_explain_missing_binding_without_breaking_page(env):
    service.employees.current_binding.return_value = []
    result = run(service.options(env.user))
    assert result["can_write"] is False
    assert "账号绑定" in result["write_unavailable_reason"]
    repo.employee_projects.assert_not_awaited()
    repo.employee_tasks.assert_not_awaited()
    with pytest.raises(AppException): run(service.save_report(env.user, None, env.body))
    env.session.commit.assert_not_awaited()


def test_options_explain_missing_self_permission_to_manager(env, monkeypatch):
    env.user.permissions = ["mini:access"]
    env.user.permission_scopes["mini:access"] = "organization"
    monkeypatch.setattr(repo, "managed_projects", AsyncMock(return_value=[]))
    result = run(service.options(env.user))
    assert result["can_view_all"] is True and result["can_write"] is False
    assert "本人日报权限" in result["write_unavailable_reason"]
    service.employees.current_binding.assert_not_awaited()
    with pytest.raises(AppException): run(service.save_report(env.user, None, env.body))
    env.session.commit.assert_not_awaited()


def test_options_do_not_hide_unexpected_errors(env):
    service.employees.current_binding.side_effect = AppException("服务暂不可用", status_code=500)
    with pytest.raises(AppException) as error: run(service.options(env.user))
    assert error.value.status_code == 500


def test_cannot_edit_other_person_even_as_manager(env):
    env.user.permissions.append("mini:access")
    env.user.permission_scopes["mini:access"] = "all"
    identity = uuid4()
    with pytest.raises(AppException) as error:
        run(service.save_report(env.user, identity, env.body))
    assert error.value.status_code == 404
    repo.own_report.assert_awaited_once_with(env.session, env.user.user_id, env.employee.id, identity)
    env.session.commit.assert_not_awaited()


def test_duplicate_date_is_conflict(env):
    repo.same_day.return_value = uuid4()
    with pytest.raises(AppException) as error: run(service.save_report(env.user, None, env.body))
    assert error.value.status_code == 409
    env.session.add.assert_not_called()


def test_concurrent_duplicate_translates_unique_violation(env):
    env.session.flush.side_effect = IntegrityError("insert", {}, Exception("uk_mini_daily_report_employee_id_report_date"))
    with pytest.raises(AppException) as error: run(service.save_report(env.user, None, env.body))
    assert error.value.status_code == 409
    env.session.commit.assert_not_awaited()


def test_future_date_and_invalid_range_rejected(env):
    env.body.report_date = service.local_now().date() + timedelta(days=1)
    with pytest.raises(AppException) as error: run(service.save_report(env.user, None, env.body))
    assert error.value.status_code == 422
    with pytest.raises(AppException):
        run(service.list_reports(env.user, start_date=date(2026, 2, 1), end_date=date(2026, 1, 1)))


def test_project_and_task_must_belong_to_employee_and_project(env):
    project, task = uuid4(), uuid4()
    body = env.body.model_copy(update={"project_id": project, "task_id": task})
    with pytest.raises(AppException): run(service.save_report(env.user, None, body))
    repo.employee_projects.return_value = [(project, "项目")]
    repo.employee_tasks.return_value = [(task, uuid4(), "其他项目的任务")]
    with pytest.raises(AppException): run(service.save_report(env.user, None, body))
    repo.employee_tasks.return_value = [(task, project, "任务")]
    assert run(service.save_report(env.user, None, body))["task_id"] == str(task)


def test_self_scope_is_not_widened_and_manager_scope_filters_org(env):
    forged_org = uuid4()
    statement = select(DailyReport).where(*repo.conditions(env.user, env.employee, False, org_id=forged_org, keyword="%_"))
    compiled = statement.compile(dialect=postgresql.dialect())
    assert "mini_daily_report.user_id =" in str(compiled) and "mini_daily_report.employee_id =" in str(compiled)
    assert "deleted_at IS NULL" in str(compiled)
    assert forged_org in compiled.params.values() and env.user.user_id in compiled.params.values()
    assert "%\\%\\_%" in compiled.params.values()
    env.user.permissions.append("mini:access")
    env.user.permission_scopes["mini:access"] = "organization"
    compiled = select(DailyReport).where(*repo.conditions(env.user, None, True)).compile(dialect=postgresql.dialect())
    assert "mini_daily_report.org_id =" in str(compiled) and env.employee.org_id in compiled.params.values()
    env.user.permission_scopes["mini:access"] = "self"
    assert service.can_view_all(env.user) is False


def test_menu_and_model_contract():
    menu = next(item for item in MENUS if item.key == "MiniDailyReport")
    assert menu.parent_key == "MiniProjectManagement"
    assert service.SELF_PERMISSION in menu.default_permissions_any
    assert service.SELF_PERMISSION in menu.flex_form["route"]["meta"]["permissions"]
    table = DailyReport.__table__
    assert table.schema is None and "tenant_id" not in table.c
    assert all(column.comment for column in table.c)
    assert all(column.foreign_keys for column in table.c if column.name.endswith("_id"))
    assert all(len(obj.name) <= 63 for obj in [*table.indexes, *table.constraints] if obj.name)


def test_detail_uses_same_scope_and_hides_missing_rows(env, monkeypatch):
    report_id = uuid4()
    detail = AsyncMock(return_value=None)
    monkeypatch.setattr(repo, "detail", detail)
    with pytest.raises(AppException) as error:
        run(service.get_report(env.user, report_id))
    assert error.value.status_code == 404
    detail.assert_awaited_once_with(env.session, env.user, env.employee, False, report_id)
    row = DailyReport(id=report_id, employee_id=env.employee.id, org_id=env.employee.org_id,
                      user_id=env.user.user_id, report_date=env.body.report_date, work_content="<p>已完成</p>")
    detail.return_value = row
    result = run(service.get_report(env.user, report_id))
    assert result["can_edit"] is True and result["work_content"] == "<p>已完成</p>"
    env.session.commit.assert_not_awaited()


def test_detail_manager_without_binding_can_read_scoped_report(env, monkeypatch):
    env.user.permissions = ["mini:access"]
    env.user.permission_scopes["mini:access"] = "organization"
    row = DailyReport(id=uuid4(), employee_id=uuid4(), org_id=env.employee.org_id,
                      user_id=uuid4(), report_date=env.body.report_date, work_content="工作")
    detail = AsyncMock(return_value=row)
    monkeypatch.setattr(repo, "detail", detail)
    assert run(service.get_report(env.user, row.id))["can_edit"] is False
    detail.assert_awaited_once_with(env.session, env.user, None, True, row.id)


def test_detail_repository_applies_scope_and_soft_delete(env):
    captured = []
    class Result:
        def first(self): return None
    async def execute(statement):
        captured.append(statement)
        return Result()
    env.session.exec = execute
    report_id = uuid4()
    run(repo.detail(env.session, env.user, env.employee, False, report_id))
    compiled = captured.pop().compile(dialect=postgresql.dialect())
    assert report_id in compiled.params.values()
    assert env.user.user_id in compiled.params.values()
    assert env.employee.id in compiled.params.values()
    assert "deleted_at IS NULL" in str(compiled)
