"""日报身份、范围、并发唯一性与关联校验；不连接真实数据库。"""
from contextlib import asynccontextmanager
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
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
from app.modules.mini.models import DailyReport, DailyReportReview, ProjectTask
from app.modules.mini.daily_report_schemas import DailyReportBody, LinkedTaskStatusBody, ReportConfirmation, TaskFeedback
from app.modules.mini.progress_ai import content_hash, match_tasks, parse_review, parse_review_result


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
    monkeypatch.setattr(repo, "latest_review", AsyncMock(return_value=None))
    monkeypatch.setattr(repo, "links_for_reports", AsyncMock(return_value={}))
    monkeypatch.setattr(repo, "replace_task_links", AsyncMock())
    monkeypatch.setattr(repo, "clear_task_links", AsyncMock())
    monkeypatch.setattr(repo, "applied_tasks", AsyncMock(return_value=set()))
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


def sql_text(query):
    return str(query.compile(dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True}))


def test_linked_task_status_only_accepts_known_status():
    assert LinkedTaskStatusBody(status_code="done").status_code == "done"
    with pytest.raises(ValidationError):
        LinkedTaskStatusBody(status_code="archived")
    with pytest.raises(ValidationError):
        LinkedTaskStatusBody(status_code="done", task_name="登录接口")


def test_report_task_status_requires_owner_or_participant():
    session = NS(exec=AsyncMock(return_value=NS(first=lambda: None)))
    run(repo.assigned_task(session, NS(id=uuid4(), org_id=uuid4()), uuid4()))
    compiled = sql_text(session.exec.call_args.args[0])
    assert "assignee_employee_id" in compiled and "mini_project_task_participant" in compiled
    assert "mini_project_employee" not in compiled and "FOR UPDATE" in compiled


def test_report_status_change_records_completion_and_reopen(env, monkeypatch):
    from app.modules.mini import dependency_repository
    monkeypatch.setattr(dependency_repository, "neighbors", AsyncMock(return_value=[]))
    row = ProjectTask(org_id=env.employee.org_id, project_id=uuid4(), task_name="登录接口", status_code="in_progress")
    monkeypatch.setattr(repo, "assigned_task", AsyncMock(return_value=row))
    result = run(service.update_task_status(env.user, row.id, "done"))
    assert result == {"id": str(row.id), "status_code": "done"}
    assert row.completed_at is not None and row.updated_by == env.user.user_id
    run(service.update_task_status(env.user, row.id, "in_progress"))
    assert row.status_code == "in_progress" and row.completed_at is None
    assert env.session.commit.await_count == 2


def test_report_cannot_skip_unfinished_predecessor(env, monkeypatch):
    from app.modules.mini import dependency_repository
    row = ProjectTask(org_id=env.employee.org_id, project_id=uuid4(), task_name="开发")
    monkeypatch.setattr(repo, "assigned_task", AsyncMock(return_value=row))
    link = NS(task_id=row.id, predecessor_task_id=uuid4())
    monkeypatch.setattr(dependency_repository, "neighbors",
                        AsyncMock(return_value=[(link, "设计", "todo", "开发", "todo")]))
    with pytest.raises(AppException) as error:
        run(service.update_task_status(env.user, row.id, "done"))
    assert error.value.status_code == 409 and row.status_code == "todo"
    env.session.commit.assert_not_awaited()


def test_report_status_change_rejects_unrelated_task(env, monkeypatch):
    monkeypatch.setattr(repo, "assigned_task", AsyncMock(return_value=None))
    with pytest.raises(AppException) as error:
        run(service.update_task_status(env.user, uuid4(), "done"))
    assert error.value.status_code == 404
    env.session.commit.assert_not_awaited()


def test_manager_cannot_change_task_status_from_report_without_self_binding(env, monkeypatch):
    env.user.permissions = ["mini:access"]
    env.user.permission_scopes = {"mini:access": "organization"}
    assigned = AsyncMock()
    monkeypatch.setattr(repo, "assigned_task", assigned)
    with pytest.raises(AppException) as error:
        run(service.update_task_status(env.user, uuid4(), "done"))
    assert error.value.status_code == 403
    assigned.assert_not_awaited()


def test_report_projects_follow_task_owner_or_participant():
    session = NS(exec=AsyncMock(return_value=NS(all=lambda: [])))
    employee = NS(id=uuid4(), org_id=uuid4())
    run(repo.employee_projects(session, employee))
    compiled = sql_text(session.exec.call_args.args[0])
    assert "assignee_employee_id" in compiled and "mini_project_task_participant" in compiled
    assert "mini_project_employee" not in compiled


def test_project_progress_reports_require_task_role():
    task = NS(id=uuid4())
    session = NS(exec=AsyncMock(side_effect=[NS(all=lambda: [task]), NS(all=lambda: [])]))
    run(repo.project_evidence(session, NS(id=uuid4(), org_id=uuid4()), since=date(2026, 1, 1)))
    compiled = sql_text(session.exec.call_args_list[1].args[0])
    assert "assignee_employee_id" in compiled and "mini_project_task_participant" in compiled
    assert "mini_project_employee" not in compiled
    assert "is_work IS true" in compiled and "is_blocker IS true" in compiled


def test_three_sections_merge_model_and_exact_matches_without_false_completion():
    _, mentions = parse_review_result('{"review":"核对","work_content":["A","invalid"],'
                                      '"next_plan":["B"],"blockers":["A"]}')
    rows = [{"id": key, "task_name": name, "status_code": "todo", "project_name": "试点"}
            for key, name in [("A", "订单导出"), ("B", "验收"), ("C", "报表")]]
    linked, other = match_tasks(rows, mentions, "做了一部分", "继续订单导出和检查", "客户未确认")
    assert [(r["id"], r["sections"]) for r in linked] == [
        ("A", ["work_content", "next_plan", "blockers"]), ("B", ["next_plan"])]
    assert other == [rows[2]]
    linked, _ = match_tasks(rows, mentions, "", "", "")
    assert linked == []


def test_task_insert_disambiguates_projects_with_identical_names():
    rows = [{"id": p, "task_name": "导出", "status_code": "todo", "project_name": p} for p in ["甲", "乙"]]
    linked, pending = match_tasks(rows, [], "", "<p>【甲】导出</p>", "")
    assert linked == [{**rows[0], "sections": ["next_plan"]}] and pending == rows[1:]


def test_previous_plan_authorization_and_legacy_recovery(env, monkeypatch):
    row = NS(id=uuid4(), report_date=date(2025, 12, 31), next_plan="<p>验收登录</p>")
    previous = AsyncMock(return_value=row)
    monkeypatch.setattr(repo, "previous_report", previous)
    linked = [{"id": str(uuid4()), "project_name": "试点", "task_name": title, "sections": sections}
              for title, sections in [("开发", ["next_plan"]), ("登录", []), ("无关", [])]]
    repo.links_for_reports.return_value = {row.id: {"linked_tasks": linked}}
    exclude = uuid4()
    result = run(service.previous_plan(env.user, env.body.report_date, exclude))
    assert [item["task_name"] for item in result["tasks"]] == ["开发", "登录"]
    previous.assert_awaited_once_with(env.session, env.user, env.employee, env.body.report_date, exclude)
    repo.links_for_reports.assert_awaited_once_with(env.session, [row.id], employee=env.employee, planned_only=True)
    previous.return_value = None
    assert run(service.previous_plan(env.user, env.body.report_date)) is None
    env.user.permissions = ["mini:access"]
    env.user.permission_scopes["mini:access"] = "organization"
    with pytest.raises(AppException):
        run(service.previous_plan(env.user, env.body.report_date))


def test_previous_plan_sql_and_scoped_dependencies():
    session = NS(exec=AsyncMock(return_value=NS(first=lambda: None, all=lambda: [])))
    user, employee = NS(user_id=uuid4()), NS(id=uuid4(), org_id=uuid4())
    run(repo.previous_report(session, user, employee, date(2026, 2, 2), uuid4()))
    statement = sql_text(session.exec.call_args.args[0])
    assert all(text in statement for text in ["user_id =", "employee_id =", "org_id =", "deleted_at IS NULL",
               "report_date <", "status_code =", "ORDER BY mini_daily_report.report_date DESC"])
    run(repo.links_for_reports(session, [uuid4()], employee=employee, planned_only=True))
    statement = sql_text(session.exec.call_args.args[0])
    assert "is_plan IS true" in statement and "mini_project_task_participant" in statement
    assert "valid_to IS NULL" in statement and "assignee_employee_id" in statement
    run(repo.review_context(session, employee))
    statement = sql_text(session.exec.call_args.args[0])
    assert "estimated_hours" in statement and "predecessor_task_id" in statement


def test_link_flags_persist_once_and_restore_multiple_sections():
    session = NS(exec=AsyncMock(return_value=NS(all=lambda: [])), add=Mock(), flush=AsyncMock())
    report, task_id = NS(id=uuid4(), org_id=uuid4()), uuid4()
    task = {"id": task_id, "sections": ["work_content", "next_plan"]}
    run(repo.replace_task_links(session, report, [task], [task], uuid4()))
    session.add.assert_called_once()
    row = session.add.call_args.args[0]
    assert row.is_work and row.is_plan and not row.is_blocker
    session.exec.return_value = NS(all=lambda: [(report.id, "linked", task_id, "开发", "todo", "项目",
                                                True, True, False, "normal", None, 4, 2)])
    item = run(repo.links_for_reports(session, [report.id]))[report.id]["linked_tasks"][0]
    assert item["sections"] == task["sections"] and item["pending_predecessors"] == 2
    assert item["estimated_hours"] == "4"


def test_analysis_matches_written_tasks_and_leaves_open_tasks_unreported(env, monkeypatch):
    task_id, quiet_id, done_id = uuid4(), uuid4(), uuid4()
    rows = [
        (task_id, "甲项目", "登录接口", "in_progress", "normal", None, 0, 3, 0, 0, None),
        (quiet_id, "甲项目", "支付对账", "in_progress", "normal", None, 0, 5, 1, 0, None),
        (done_id, "甲项目", "已完成需求", "done", "normal", None, 0, 2, 0, 0, None),
    ]
    monkeypatch.setattr(repo, "review_context", AsyncMock(return_value=([], rows)))

    async def fake_review(_user, report, projects, tasks):
        assert report["project_name"] == "" and report["task_name"] == ""
        assert [item["id"] for item in tasks] == [str(task_id), str(quiet_id), str(done_id)]
        return "请核对计划", [str(task_id)]

    monkeypatch.setattr(service, "review_daily_report", fake_review)
    outcome = run(service.complete_review(env.user, {
        "work_content": "<p>推进中</p>", "next_plan": "登录接口预计周五完成", "blockers": "",
    }))
    assert outcome.review == "请核对计划"
    assert [item["id"] for item in outcome.linked] == [str(task_id)]
    assert [item["task_name"] for item in outcome.unreported] == ["支付对账"]
    assert outcome.linked[0]["sections"] == ["next_plan"]
    assert outcome.unreported[0]["pending_predecessors"] == 1


def test_plan_mention_counts_as_reported_and_closed_tasks_stay_out():
    running, planned, finished, waiting = uuid4(), uuid4(), uuid4(), uuid4()
    candidates = [
        {"id": running, "task_name": "支付对账", "project_name": "甲", "status_code": "in_progress"},
        {"id": planned, "task_name": "登录接口", "project_name": "甲", "status_code": "in_progress"},
        {"id": finished, "task_name": "已完成需求", "project_name": "甲", "status_code": "done"},
        {"id": waiting, "task_name": "待开始事项", "project_name": "甲", "status_code": "todo"},
    ]
    linked, unreported = match_tasks(candidates, [], "今天没有写任务名", "登录接口预计12月20日完成", "")
    assert [item["id"] for item in linked] == [planned]
    assert [item["id"] for item in unreported] == [running, waiting]
    linked, unreported = match_tasks(candidates, [str(finished), str(uuid4())], "", "", "")
    assert [item["id"] for item in linked] == [finished]
    assert [item["id"] for item in unreported] == [running, planned, waiting]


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


def test_content_hash_changes_with_report_text():
    base = {"report_date": "2026-01-01", "work_content": "<p>甲</p>", "next_plan": None,
            "blockers": None, "project_id": None, "task_id": None}
    assert content_hash(base) != content_hash({**base, "work_content": "<p>乙</p>"})
    assert parse_review('```json\n{"review":"请补充阻碍对应的任务"}\n```') == "请补充阻碍对应的任务"


def test_analyze_keeps_draft_when_model_fails(env, monkeypatch):
    monkeypatch.setattr(service, "complete_review", AsyncMock(side_effect=AppException("AI 分析暂不可用，请稍后重试", 502)))
    repo.own_report.side_effect = lambda *_: env.session.add.call_args_list[0].args[0]
    result = run(service.analyze_report(env.user, None, env.body))
    assert result["status_code"] == "draft" and result["can_confirm"] is False
    assert result["linked_tasks"] == [] and result["unreported_tasks"] == []
    assert "暂不可用" in result["analysis_error"]
    repo.clear_task_links.assert_awaited()
    env.session.commit.assert_awaited()


def test_analyze_stores_review_without_submitting(env, monkeypatch):
    task_id = uuid4()
    outcome = service.ReportAnalysis("请核对任务状态", [{"id": task_id, "task_name": "登录接口", "project_name": "甲", "status_code": "in_progress"}], [])
    monkeypatch.setattr(service, "complete_review", AsyncMock(return_value=outcome))
    repo.own_report.side_effect = lambda *_: env.session.add.call_args_list[0].args[0]
    result = run(service.analyze_report(env.user, None, env.body))
    review = next(call.args[0] for call in env.session.add.call_args_list if isinstance(call.args[0], DailyReportReview))
    assert result["can_confirm"] is True and result["status_code"] == "draft"
    assert result["linked_tasks"][0]["task_name"] == "登录接口"
    assert review.review_text == "请核对任务状态" and review.content_hash == content_hash(result)
    repo.replace_task_links.assert_awaited()


def test_confirm_requires_matching_review_then_submits(env):
    row = DailyReport(employee_id=env.employee.id, org_id=env.employee.org_id, user_id=env.user.user_id,
                      report_date=env.body.report_date, work_content="完成需求分析", status_code="draft")
    repo.own_report.return_value = row
    repo.latest_review.return_value = NS(content_hash="0" * 64, review_text="旧意见")
    with pytest.raises(AppException) as error:
        run(service.confirm_report(env.user, row.id))
    assert error.value.status_code == 409 and row.status_code == "draft"
    repo.latest_review.return_value = NS(content_hash=content_hash(row.model_dump()), review_text="可以提交")
    result = run(service.confirm_report(env.user, row.id))
    assert row.status_code == "submitted" and result["can_confirm"] is False
    assert result["review_text"] == "可以提交"


def test_feedback_suggestions_require_actual_sections_and_valid_amounts():
    ids = [str(uuid4()) for _ in range(4)]
    now = datetime.now(UTC)
    tasks = [{"id": key, "status_code": "todo", "updated_at": now, "sections": [section]}
             for key, section in zip(ids, ("work_content", "next_plan", "blockers", "work_content"))]
    updates = [{"task_id": key, "progress_rate": 50, "added_hours": 3} for key in ids]
    updates[2]["blocker"] = "缺少测试账号"
    updates[3]["progress_rate"] = 120
    service.attach_suggestions(tasks, {"updates": updates}, set(ids))
    assert tasks[0]["suggestion"]["status_code"] == "in_progress"
    assert "suggestion" not in tasks[1] and "suggestion" not in tasks[3]
    assert tasks[2]["suggestion"]["status_code"] == "blocked"
    assert tasks[2]["suggestion"]["added_hours"] == "0" and tasks[2]["suggestion"]["progress_rate"] is None
    entry = TaskFeedback(task_id=ids[0], updated_at=now, added_hours=13)
    for other in [entry, entry.model_copy(update={"task_id": uuid4()})]:
        with pytest.raises(ValidationError):
            ReportConfirmation(review_id=uuid4(), updates=[entry, other])


def test_confirm_applies_selected_work_once_with_history(env, monkeypatch):
    from app.modules.mini.models import ProjectTaskActivity
    row = DailyReport(employee_id=env.employee.id, org_id=env.employee.org_id, user_id=env.user.user_id,
                      report_date=env.body.report_date, work_content="完成一半", status_code="draft")
    task = ProjectTask(project_id=uuid4(), org_id=row.org_id, task_name="联调", status_code="in_progress",
                       progress_rate=20, actual_hours=Decimal("1.50"), updated_at=datetime.now(UTC))
    review = NS(id=uuid4(), content_hash=content_hash(row.model_dump()), review_text="核对")
    repo.own_report.return_value = row
    repo.latest_review.return_value = review
    link = NS(task_id=task.id, is_work=True)
    monkeypatch.setattr(repo, "feedback_links", AsyncMock(return_value=[link]))
    monkeypatch.setattr(repo, "assigned_task", AsyncMock(return_value=task))
    entry = TaskFeedback(task_id=task.id, updated_at=task.updated_at, progress_rate=50, added_hours="2.25")
    body = ReportConfirmation(review_id=review.id, updates=[entry])
    def confirm():
        return run(service.confirm_report(env.user, row.id, body))
    body.review_id = uuid4()
    with pytest.raises(AppException):
        confirm()
    body.review_id = review.id
    entry.updated_at -= timedelta(minutes=1)
    with pytest.raises(AppException):
        confirm()
    entry.updated_at = task.updated_at
    link.is_work = False
    with pytest.raises(AppException):
        confirm()
    link.is_work = True
    assert row.status_code == "draft" and task.actual_hours == Decimal("1.50")
    confirm()
    assert task.progress_rate == 50 and task.actual_hours == Decimal("3.75")
    event, = [c.args[0] for c in env.session.add.call_args_list if isinstance(c.args[0], ProjectTaskActivity)]
    assert event.report_id == row.id and event.reported_hours == Decimal("2.25")
    assert "20% → 50%" in event.content
    with pytest.raises(AppException):
        confirm()
    row.status_code = "draft"
    repo.applied_tasks.return_value = {task.id}
    with pytest.raises(AppException):
        confirm()
    env.session.commit.assert_awaited_once()
    assert task.actual_hours == Decimal("3.75")


def test_feedback_query_requires_work_or_blocker_and_same_organization():
    session = NS(exec=AsyncMock(return_value=NS(all=lambda: [])))
    run(repo.feedback_links(session, NS(id=uuid4(), org_id=uuid4()), [uuid4()]))
    query = sql_text(session.exec.call_args.args[0])
    assert "is_work IS true" in query and "is_blocker IS true" in query
    assert "mini_project_task.org_id" in query and "mini_daily_report_task.org_id" in query


def test_feedback_storage_contract():
    from app.modules.mini.models import ProjectTaskActivity
    from sqlalchemy.schema import CreateIndex
    activity = ProjectTaskActivity.__table__
    assert activity.c.report_id.nullable and activity.c.reported_hours.nullable
    assert next(iter(activity.c.report_id.foreign_keys)).target_fullname == "mini_daily_report.id"
    unique, = [i for i in activity.indexes if i.unique and "report_id" in i.columns]
    assert "WHERE report_id IS NOT NULL" in str(CreateIndex(unique).compile(dialect=postgresql.dialect()))
    assert all(c.comment for c in (activity.c.report_id, activity.c.reported_hours, ProjectTask.__table__.c.progress_rate))
    assert all(len(i.name.encode()) <= 63 for i in activity.indexes)
    assert not ProjectTask.__table__.c.progress_rate.nullable


def test_analyze_discards_late_response_after_edit(env, monkeypatch):
    row = DailyReport(employee_id=env.employee.id, org_id=env.employee.org_id, user_id=env.user.user_id,
                      report_date=env.body.report_date, work_content="另一个窗口已更新", status_code="draft")
    repo.own_report.return_value = row
    monkeypatch.setattr(service, "complete_review", AsyncMock(return_value=service.ReportAnalysis("评审", [], [])))
    with pytest.raises(AppException) as stale:
        run(service.analyze_report(env.user, None, env.body))
    assert stale.value.status_code == 409
    repo.replace_task_links.assert_not_awaited()
    repo.clear_task_links.assert_not_awaited()
