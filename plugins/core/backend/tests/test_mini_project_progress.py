"""项目进展只归纳授权范围内的任务和已提交日报，空项目不调用模型。"""
from contextlib import asynccontextmanager
from types import SimpleNamespace as NS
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
