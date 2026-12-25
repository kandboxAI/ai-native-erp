"""里程碑验收与任务范围的离线回归。"""
import asyncio
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import pytest
from pydantic import ValidationError
from sqlalchemy.dialects import postgresql

from app.core.exceptions import AppException
from app.modules.mini import milestone_service as service
from app.modules.mini.milestone_schemas import MilestoneAction, MilestoneBody
from app.modules.mini.models import ProjectMilestone


NOW = datetime(2027, 1, 2, 16, 30, tzinfo=timezone.utc)


@pytest.fixture
def milestone():
    return ProjectMilestone(org_id=uuid4(), project_id=uuid4(), title="交付", due_date=date(2027, 1, 1),
                            acceptance_criteria="完成联调", updated_at=NOW)


def action(name, note=None):
    return MilestoneAction(action=name, updated_at=NOW, note=note)


def test_submit_recheck_reject_and_accept(milestone):
    actor = uuid4()
    task = NS(status_code="blocked")
    with pytest.raises(AppException):
        service.transition(milestone, action("submit"), [task], actor, NOW)
    task.status_code = "done"
    service.transition(milestone, action("submit"), [task], actor, NOW)
    assert milestone.submitted_by == actor and milestone.status_code == "submitted"
    task.status_code = "in_progress"
    with pytest.raises(AppException):
        service.transition(milestone, action("accept"), [task], actor, NOW)
    service.transition(milestone, action("reject", "重新测试"), [task], actor, NOW)
    assert milestone.submitted_at is None and milestone.review_note == "重新测试"
    task.status_code = "done"
    service.transition(milestone, action("submit"), [task], actor, NOW)
    service.transition(milestone, action("accept", "验收完成"), [task], actor, NOW)
    assert milestone.status_code == "accepted" and milestone.reviewed_by == actor
    with pytest.raises(AppException):
        service.require_active(milestone)
    with pytest.raises(AppException):
        service.transition(milestone, action("reject", "退回"), [task], actor, NOW)


def test_revision_and_input_validation(milestone):
    with pytest.raises(AppException) as error:
        service.existing([milestone], milestone.id, NOW - timedelta(seconds=1))
    assert error.value.status_code == 409
    with pytest.raises(ValidationError):
        action("reject", "  ")
    with pytest.raises(ValidationError):
        MilestoneBody(title="节点", due_date=NOW.date(), acceptance_criteria="  ", task_ids=[])
    service.transition(milestone, action("submit"), [], uuid4(), NOW)
    assert milestone.status_code == "submitted"


@pytest.fixture
def session(monkeypatch, milestone):
    db = NS(commit=AsyncMock(), add=Mock(), flush=AsyncMock())

    @asynccontextmanager
    async def context():
        yield db

    project = NS(id=milestone.project_id, org_id=milestone.org_id)
    monkeypatch.setattr(service, "get_session_context", context)
    monkeypatch.setattr(service, "require_project", AsyncMock(return_value=project))
    monkeypatch.setattr(service.repo, "milestones", AsyncMock(return_value=[milestone]))
    monkeypatch.setattr(service.repo, "tasks", AsyncMock(return_value={}))
    return db


def test_other_project_task_cannot_be_linked(session, milestone):
    body = MilestoneBody(title="验收", due_date=NOW.date(), acceptance_criteria="通过", task_ids=[uuid4()])
    scope = NS(user_id=uuid4())
    with pytest.raises(AppException) as error:
        asyncio.run(service.save(scope, milestone.project_id, None, body))
    assert error.value.status_code == 422
    service.require_project.assert_awaited_once_with(session, scope, milestone.project_id, lock=True, manage=True)
    session.commit.assert_not_awaited()


def test_timeline_counts_and_shanghai_submission_date(session, milestone, monkeypatch):
    milestone.submitted_at = NOW
    milestone.status_code = "submitted"
    tasks = [NS(id=uuid4(), task_name=status, status_code=status) for status in ["done", "blocked"]]
    links = [NS(task_id=task.id, milestone_id=milestone.id) for task in tasks]
    monkeypatch.setattr(service.repo, "links", AsyncMock(return_value=links))
    service.repo.tasks.return_value = {task.id: task for task in tasks}
    row, = asyncio.run(service.timeline(NS(), milestone.project_id))
    assert row["late_days"] == 2 and row["done"] == 1 and len(row["tasks"]) == 2


def test_task_query_locks_visible_rows_in_same_org_and_project(monkeypatch):
    project = NS(id=uuid4(), org_id=uuid4())
    scope = NS(user=NS(user_id=uuid4()), selected_org_id=project.org_id)
    from app.modules.mini import project_task_repository
    monkeypatch.setattr(project_task_repository, "manages_projects", lambda user: False)
    session = NS(exec=AsyncMock(return_value=NS(all=lambda: [])))
    asyncio.run(service.repo.tasks(session, scope, project, [uuid4()], lock=True))
    query = str(session.exec.call_args.args[0].compile(
        dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True}))
    assert str(project.id) in query and str(project.org_id) in query and str(scope.user.user_id) in query
    assert "mini_project_task.deleted_at IS NULL" in query
    assert "mini_project.deleted_at IS NULL" in query and "FOR UPDATE OF mini_project_task" in query
