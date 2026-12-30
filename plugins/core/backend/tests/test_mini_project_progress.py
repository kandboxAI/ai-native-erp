"""项目进展只归纳授权范围内的任务和已提交日报，空项目不调用模型。"""
from contextlib import asynccontextmanager
from datetime import date, datetime, timezone
from types import SimpleNamespace as NS

import pytest
from sqlalchemy.dialects import postgresql
from app.core.exceptions import AppException
from app.modules.mini import project_access_service as access
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

from app.auth.schemas import AuthenticatedUser
from app.modules.mini import project_progress_service as service
from app.modules.mini.models import ProjectProgressBrief, ProjectProgressSource
from app.modules.mini.progress_ai import parse_brief
from app.modules.mini.scoped_service import BusinessScope


def run(coro):
    try:
        coro.send(None)
    except StopIteration as done:
        return done.value
    finally:
        coro.close()
    raise AssertionError("测试不允许真实 I/O")


def test_one_report_updates_all_actual_task_dates_but_counts_only_once():
    today = date(2027, 3, 1)
    report = NS(id=uuid4(), task_id=None, report_date=today, work_content="工作", blockers=None)
    tasks = [NS(id=uuid4(), task_name=name, status_code="todo", planned_end_at=None, actual_hours=0)
             for name in ["开发", "联调", "明天测试"]]
    rows = [NS(id=report.id, report_date=today, task_name=t.task_name, task_id=t.id,
               is_work=True, is_blocker=False, work_content=report.work_content, reported_hours=2) for t in tasks[:2]]
    prepared, _, reports, ids = service._prepare(tasks, rows, datetime(2027, 3, 1, tzinfo=timezone.utc), today, today)
    assert len(reports) == 1 and reports[0]["work_tasks"] == ["开发", "联调"]
    assert ids == [report.id]
    assert service._facts(prepared, reports)["reported_hours"] == "4"
    assert [t["last_report_date"] for t in prepared] == [today.isoformat(), today.isoformat(), None]


def test_empty_project_progress_does_not_call_model(monkeypatch):
    org, project_id, user_id = uuid4(), uuid4(), uuid4()
    user = AuthenticatedUser(auth_user_id=uuid4(), tenant_id=uuid4(), tenant_no="test", tenant_schema="t_test",
        user_id=user_id, org_id=org, org_ids=[org], permissions=["mini:access"],
        permission_scopes={"mini:access": "organization"})
    session = NS(commit=AsyncMock(), flush=AsyncMock(), add=Mock())
    @asynccontextmanager
    async def context():
        yield session
    monkeypatch.setattr(service, "get_session_context", context)
    monkeypatch.setattr(service.tasks, "project", AsyncMock(return_value=NS(id=project_id, org_id=org, project_name="示例项目")))
    monkeypatch.setattr(service.evidence, "project_evidence", AsyncMock(return_value=([], [])))
    summarize = AsyncMock()
    monkeypatch.setattr(service, "summarize_project", summarize)
    result = run(service.brief(BusinessScope(user), project_id, ""))
    summarize.assert_not_awaited()
    assert "没有任务" in result["summary_text"] and result["task_count"] == 0
    added = [call.args[0] for call in session.add.call_args_list]
    assert isinstance(added[0], ProjectProgressBrief)
    assert not any(isinstance(item, ProjectProgressSource) for item in added)
    assert parse_brief('{"summary":"整体按计划推进","blocked":["接口联调：等待对方"],"stale":[]}') == (
        "整体按计划推进\n\n卡点：\n- 接口联调：等待对方"
    )


def test_week_boundaries_and_current_risks():
    today = date(2027, 3, 1)
    assert service.period_bounds("this_week", today) == (today, today)
    start, end = service.period_bounds("last_week", today)
    assert (start, end) == (date(2027, 2, 22), date(2027, 2, 28))
    rows = [NS(id=uuid4(), task_name="测试", status_code="done", planned_end_at=None,
               completed_at=datetime(2027, 2, 28, hour, tzinfo=timezone.utc)) for hour in (15, 16)]
    rows.append(NS(id=uuid4(), task_name="发布", status_code="blocked",
                   planned_end_at=datetime(2027, 2, 28, 16, tzinfo=timezone.utc)))
    prepared, *_ = service._prepare(rows, [], datetime(2027, 3, 1, tzinfo=timezone.utc), start, end)
    facts = service._facts(prepared, [])
    assert facts["done"] == 2 and facts["completed"] == 1
    assert facts["overdue"] == 1 and facts["blocked"] == 1


def test_project_manager_analysis_rejects_other_members_and_falls_back(monkeypatch):
    project = NS(id=uuid4(), org_id=uuid4(), manager_employee_id=uuid4(), project_name="试点")
    scope = BusinessScope(NS(user_id=uuid4(), permissions=["mini:task:self"]))
    binding = NS(employee_id=project.manager_employee_id, org_id=uuid4())
    session = NS(commit=AsyncMock(), flush=AsyncMock(), add=Mock())

    @asynccontextmanager
    async def context():
        yield session

    monkeypatch.setattr(service, "get_session_context", context)
    monkeypatch.setattr(service.tasks, "project", AsyncMock(return_value=project))
    monkeypatch.setattr(service.tasks, "manages_projects", lambda user: False)
    monkeypatch.setattr(access.employees, "current_binding", AsyncMock(return_value=[binding]))
    monkeypatch.setattr(access.employees, "active_employee", AsyncMock(return_value=NS(
        id=project.manager_employee_id, org_id=project.org_id, employment_status_code="active")))
    task = NS(id=uuid4(), task_name="联调", status_code="blocked", planned_end_at=None)
    evidence = AsyncMock(return_value=([task], []))
    monkeypatch.setattr(service.evidence, "project_evidence", evidence)
    monkeypatch.setattr(service, "summarize_project", AsyncMock(side_effect=AppException("模型不可用", 503)))
    with pytest.raises(AppException) as exc:
        run(service.brief(scope, project.id, "", "last_week"))
    assert exc.value.status_code == 403
    evidence.assert_not_awaited()
    binding.org_id = project.org_id
    result = run(service.brief(scope, project.id, "", "last_week"))
    assert evidence.await_args.kwargs["report_viewer"] is None
    assert "项目周报" in result["summary_text"] and "系统汇总" in result["warning"]
    assert result["risks"][0]["task_id"] == str(task.id)


def test_weekly_query_scopes_report_body_and_does_not_load_names():
    org = uuid4()
    user = AuthenticatedUser(auth_user_id=uuid4(), tenant_id=uuid4(), tenant_no="test", tenant_schema="t_test",
        user_id=uuid4(), org_id=org, org_ids=[org], permissions=["mini:access"],
        permission_scopes={"mini:access": "organization"})
    for viewer in (None, user):
        session = NS(exec=AsyncMock(side_effect=[NS(all=lambda: [NS(id=uuid4())]), NS(all=lambda: [])]))
        run(service.evidence.project_evidence(session, NS(id=uuid4(), org_id=org),
            since=date(2027, 2, 22), until=date(2027, 2, 28), report_viewer=viewer))
        sql = str(session.exec.call_args_list[1].args[0].compile(dialect=postgresql.dialect()))
        assert "report_date <=" in sql and "report_date >=" in sql and "full_name" not in sql
        assert "next_plan" not in sql
        assert ("work_content" in sql) == (viewer is not None)
        if viewer:
            assert "CASE WHEN" in sql and "NOT IN" in sql


def test_progress_history_weekly_revision_and_visibility(monkeypatch):
    from sqlalchemy import JSON, Column, MetaData, Table, create_engine
    from sqlalchemy.dialects.postgresql import JSONB
    from sqlalchemy.schema import CreateIndex
    from sqlmodel import Session
    from uuid import UUID
    from app.modules.mini.models import ProjectTask, DailyReport

    engine = create_engine("sqlite://")
    meta = MetaData()
    for model in (ProjectProgressBrief, ProjectProgressSource, ProjectTask, DailyReport):
        Table(model.__tablename__, meta, *(Column(c.name, JSON if isinstance(c.type, JSONB) else c.type,
              primary_key=c.primary_key, nullable=c.nullable) for c in model.__table__.columns))
    meta.create_all(engine)
    index = next(i for i in ProjectProgressBrief.__table__.indexes if i.unique)
    ddl = str(CreateIndex(index).compile(dialect=postgresql.dialect())).lower()
    assert "project_id, period_start" in ddl and "finalized_at is not null" in ddl

    @asynccontextmanager
    async def context():
        with Session(engine) as db:
            async def execute(stmt):
                return db.exec(stmt)
            yield NS(add=db.add, exec=execute, flush=AsyncMock(side_effect=db.flush),
                     commit=AsyncMock(side_effect=db.commit))

    project = NS(id=uuid4(), org_id=uuid4(), project_name="试点")
    scopes = [BusinessScope(NS(user_id=uuid4(), permissions=["mini:access"],
                              permission_scopes={"mini:access": "organization"})) for _ in range(2)]
    owner, other = scopes
    task = NS(id=uuid4(), task_name="发布", status_code="blocked", planned_end_at=None)
    report = NS(id=uuid4(), task_id=task.id, task_name=task.task_name, report_date=date(2027, 3, 1),
                is_work=True, is_blocker=True, work_content="私人日报原文", blockers="隐私")
    monkeypatch.setattr(service, "get_session_context", context)
    monkeypatch.setattr(service.tasks, "project", AsyncMock(return_value=project))
    monkeypatch.setattr(service.evidence, "project_evidence", AsyncMock(return_value=([task], [report])))
    monkeypatch.setattr(service, "summarize_project", AsyncMock(return_value="初稿"))
    monkeypatch.setattr(service, "local_now", lambda: datetime(2027, 3, 4, tzinfo=timezone.utc))
    pid = project.id
    draft = run(service.brief(owner, pid, "重点关注", "this_week"))
    bid = UUID(draft["id"])
    assert run(service.history(other, pid, "all", 1, 10))["total"] == 0
    with pytest.raises(AppException):
        run(service.history_detail(other, pid, bid))
    edit = NS(summary_text="校对稿", revision=1, finalize=False)
    saved = run(service.save(owner, pid, bid, edit))
    assert saved["revision"] == 2 and saved["summary_text"] == "校对稿"
    with pytest.raises(AppException):
        run(service.save(owner, pid, bid, edit))
    edit.revision, edit.finalize = 2, True
    assert not run(service.save(owner, pid, bid, edit))["can_edit"]
    detail = run(service.history_detail(other, pid, bid))
    assert detail["question"] is None and "私人日报原文" not in str(detail)
    assert detail["summary_text"] == "校对稿" and detail["tasks"][0]["name"] == "发布"
    assert detail["reports"][0]["tasks"] == "工作 · 发布；阻碍 · 发布"
    edit.revision = 3
    for actor in scopes:
        with pytest.raises(AppException):
            run(service.save(actor, pid, bid, edit))
    monkeypatch.setattr(service, "local_now", lambda: datetime(2027, 3, 9, tzinfo=timezone.utc))
    another = run(service.brief(other, pid, None, "last_week"))
    edit.revision = 1
    with pytest.raises(AppException) as conflict:
        run(service.save(other, pid, UUID(another["id"]), edit))
    assert conflict.value.status_code == 409
    analysis = run(service.brief(other, pid, None))
    with pytest.raises(AppException) as invalid:
        run(service.save(other, pid, UUID(analysis["id"]), edit))
    assert invalid.value.status_code == 422
    for kind, count in [("weekly", 2), ("analysis", 1), ("final", 1), ("all", 3)]:
        page = run(service.history(other, pid, kind, 1, 1))
        assert page["total"] == count and len(page["items"]) == 1
    service.tasks.project.return_value = NS(id=uuid4(), org_id=project.org_id)
    with pytest.raises(AppException):
        run(service.history_detail(owner, pid, bid))
    engine.dispose()
