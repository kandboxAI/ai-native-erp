"""核对休学/复学办理：状态、账号与休学退宿；不连接业务数据库。"""
import asyncio
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from app.core.exceptions import AppException
from app.modules.education import status_repository as repo


@pytest.fixture
def now(monkeypatch):
    stamp = datetime(2026, 10, 28, tzinfo=timezone.utc)
    monkeypatch.setattr(repo, "utc_now", lambda: stamp)
    monkeypatch.setattr(repo, "local_now", lambda: stamp)
    return stamp


def _session():
    saved = []
    return SimpleNamespace(add=saved.append, saved=saved), saved


@pytest.mark.parametrize(
    "change,old_status,new_status",
    [
        ("suspend", "enrolled", "suspended"),
        ("resume", "suspended", "enrolled"),
    ],
)
def test_execution_updates_student_registration_and_account_together(monkeypatch, now, change, old_status, new_status):
    account = AsyncMock()
    checkout = AsyncMock()
    ensure_class = AsyncMock()
    monkeypatch.setattr(
        "app.modules.education.student_account.set_student_account_active",
        account,
    )
    monkeypatch.setattr(
        "app.modules.education.dormitory_service.dormitory_service.checkout_on_suspend",
        checkout,
    )
    monkeypatch.setattr(repo, "_ensure_resume_class", ensure_class)

    row = SimpleNamespace(
        registration_id="reg",
        change_type_code=change,
        effective_date=now.date(),
        flex_form={},
    )
    reg = SimpleNamespace(id="reg", status_code=old_status, valid_to=None)
    student = SimpleNamespace(
        id=uuid4(), org_id=uuid4(), party_id="person", status_code=old_status, is_active=True
    )
    session, saved = _session()
    user = SimpleNamespace(user_id="actor", permissions=["registration_change:execute"])

    asyncio.run(repo.execute(session, row, reg, student, user.user_id, user))

    assert student.status_code == reg.status_code == new_status
    assert student.updated_by == reg.updated_by == user.user_id
    assert student.updated_at == reg.updated_at == now
    assert student.is_active
    assert row.flex_form["execution_status"] == "completed"
    assert saved == [reg, student, row]
    account.assert_awaited_once_with(session, "person", change == "resume", user)
    if change == "suspend":
        checkout.assert_awaited_once()
        ensure_class.assert_not_awaited()
    else:
        ensure_class.assert_awaited_once_with(session, student)
        checkout.assert_not_awaited()


@pytest.mark.parametrize("future,completed", [(True, False), (False, True)])
def test_future_or_repeated_execution_does_not_modify_student(monkeypatch, now, future, completed):
    monkeypatch.setattr(repo, "_ensure_resume_class", AsyncMock())
    row = SimpleNamespace(
        registration_id="reg",
        change_type_code="suspend",
        effective_date=now.date() + timedelta(days=int(future)),
        flex_form={"execution_status": "completed" if completed else "pending"},
    )
    reg = SimpleNamespace(id="reg", status_code="enrolled", valid_to=None)
    student = SimpleNamespace(status_code="enrolled", is_active=True)
    session, saved = _session()
    with pytest.raises(AppException):
        asyncio.run(repo.execute(session, row, reg, student, "actor"))
    assert student.status_code == reg.status_code == "enrolled"
    assert saved == []


def test_validate_suspend_requires_enrolled_and_end_date(monkeypatch, now):
    stu = SimpleNamespace(is_active=True, status_code="enrolled")
    reg = SimpleNamespace(status_code="enrolled", valid_from=date(2026, 1, 1), id=uuid4())
    payload = SimpleNamespace(
        change_type_code="suspend",
        effective_date=date(2026, 9, 1),
        end_date=None,
    )
    monkeypatch.setattr(repo, "local_now", lambda: now)

    class Empty:
        def first(self):
            return None

    session = SimpleNamespace(exec=AsyncMock(return_value=Empty()))
    with pytest.raises(AppException) as missing_end:
        asyncio.run(repo.validate_target(session, stu, reg, payload))
    assert "结束日期" in missing_end.value.message

    payload.end_date = date(2026, 8, 1)
    with pytest.raises(AppException) as bad_end:
        asyncio.run(repo.validate_target(session, stu, reg, payload))
    assert "结束日期" in bad_end.value.message

    reg.status_code = "suspended"
    payload.end_date = date(2026, 12, 1)
    with pytest.raises(AppException) as already:
        asyncio.run(repo.validate_target(session, stu, reg, payload))
    assert "在籍" in already.value.message
