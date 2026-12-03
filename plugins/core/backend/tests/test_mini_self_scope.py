"""经营费用报销与工资核算的本人数据范围。不连接数据库。"""
import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from sqlalchemy.dialects.postgresql import dialect

from app.core.exceptions import AppException
from app.modules.mini import repository
from app.modules.mini import employee_mcp_repository as claims_repo
from app.modules.mini import scoped_service
from app.modules.mini.viewer_context import MiniViewerProfile, coerce_mini_viewer


def run(coro):
    return asyncio.run(coro)


def compiled_sql(session):
    statement = session.exec.await_args.args[0]
    compiled = statement.compile(dialect=dialect())
    return str(compiled), compiled.params


def test_coerce_mini_viewer_dict_supports_item_and_attribute_access():
    me = uuid4()
    org = uuid4()
    uid = uuid4()
    user = SimpleNamespace(user_id=uid)
    raw = {
        "mode": "self",
        "employee_id": me,
        "employee_name": "测试",
        "org_id": org,
        "org_name": "甲公司",
        "user": user,
    }
    profile = coerce_mini_viewer(raw)
    assert isinstance(profile, MiniViewerProfile)
    assert profile["mode"] == "self" and profile.employee_id == me
    assert profile["user"].user_id == uid


def test_add_own_files_accepts_dict_viewer(monkeypatch):
    from contextlib import asynccontextmanager

    me = uuid4()
    org_id = uuid4()
    rid = uuid4()
    uid = uuid4()
    row = SimpleNamespace(org_id=org_id)
    captured = {}

    @asynccontextmanager
    async def session_context():
        yield object()

    async def get_row(_session, _employee_id, _rid):
        return row

    async def add_files(target_org, user_id, reimbursement_id, payload, *, actor=None):
        captured.update(org=target_org, user_id=user_id, actor=actor)

    monkeypatch.setattr(scoped_service, "get_session_context", session_context)
    monkeypatch.setattr(repository, "get_employee_reimbursement", get_row)
    monkeypatch.setattr(scoped_service.business, "add_reimbursement_files", add_files)
    user = SimpleNamespace(user_id=uid)
    run(scoped_service.add_own_reimbursement_files(
        {"mode": "self", "employee_id": me, "org_id": org_id, "org_name": "", "user": user},
        rid,
        {"file_ids": [uuid4()]},
    ))
    assert captured["user_id"] == uid and captured["actor"] is user


def test_catalog_opens_shared_pages_without_retired_self_menus():
    from app.framework.catalog import default_menu_permissions, retired_menu_keys
    from app.modules.mini.catalog import MENUS

    removed = {"MiniSelfRoot", "MiniSelfHome", "MiniSelfExpense", "MiniSelfSoftware", "MiniSelfAi"}
    keys = {item.key for item in MENUS}
    assert {"MiniAiConnect", "MiniPayroll", "MiniCashClaims"} <= keys
    assert not keys.intersection(removed)
    assert not removed.intersection(retired_menu_keys())
    defaults = default_menu_permissions()
    for key in ("MiniAiConnect", "MiniPayroll", "MiniCashClaims"):
        assert "mini:reimbursement:self" in defaults[key]
    ai = next(item for item in MENUS if item.key == "MiniAiConnect")
    home = next(item for item in MENUS if item.key == "MiniHome")
    assert ai.parent_key == "MiniRoot" and ai.sort_no < home.sort_no


def test_reimbursement_page_can_limit_to_one_employee():
    session = SimpleNamespace(exec=AsyncMock(return_value=SimpleNamespace(all=lambda: [], one=lambda: 0)))
    employee_id = uuid4()
    total, rows = run(repository.page_reimbursements(
        session, None, page=1, page_size=20, employee_id=employee_id))
    assert total == 0 and rows == []
    sql, params = compiled_sql(session)
    assert "employee_id =" in sql and "deleted_at IS NULL" in sql
    assert "org_id IN" not in sql
    assert employee_id in params.values()


def test_reimbursement_page_for_admin_stays_org_wide():
    session = SimpleNamespace(exec=AsyncMock(return_value=SimpleNamespace(all=lambda: [], one=lambda: 0)))
    org_id = uuid4()
    run(repository.page_reimbursements(session, [org_id], page=1, page_size=20))
    sql, params = compiled_sql(session)
    assert "org_id IN" in sql and "employee_id =" not in sql
    assert org_id in params["org_id_1"]


def test_software_claim_page_can_limit_to_one_employee():
    session = SimpleNamespace(exec=AsyncMock(return_value=SimpleNamespace(all=lambda: [], one=lambda: 0)))
    employee_id = uuid4()
    period = __import__("datetime").date(2026, 1, 1)
    total, rows = run(claims_repo.page_software_claims_for_orgs(
        session, [], period, page=1, page_size=20, employee_id=employee_id))
    assert total == 0 and rows == []
    sql, params = compiled_sql(session)
    assert "employee_id =" in sql and "org_id IN" not in sql
    assert employee_id in params.values()


def test_self_payroll_hides_other_people(monkeypatch):
    me = uuid4()
    other = uuid4()
    org_id = uuid4()

    async def payroll_lines(_org_id, _month, employee_id=None):
        return {
            "payroll_id": "batch",
            "status_code": "draft",
            "lines": [
                {"employee_id": str(me), "net_amount": 1},
                {"employee_id": str(other), "net_amount": 9},
            ],
        }

    monkeypatch.setattr(scoped_service.business, "payroll_lines", payroll_lines)
    viewer = SimpleNamespace(org_id=org_id, org_name="甲公司", employee_id=me)
    result = run(scoped_service.self_payroll_lines(viewer, "2026-01"))
    assert [row["employee_id"] for row in result["lines"]] == [str(me)]
    assert result["lines"][0]["net_amount"] == 1
    assert result["status_code"] == "draft"


def test_self_reimbursement_page_uses_dict_viewer_employee_only(monkeypatch):
    from contextlib import asynccontextmanager

    me = uuid4()
    org_id = uuid4()
    captured = {}

    @asynccontextmanager
    async def session_context():
        yield object()

    async def page(_session, org_ids, rows_args):
        captured["org_ids"] = org_ids
        captured["args"] = rows_args
        return 0, [], {}, {}

    monkeypatch.setattr(scoped_service, "get_session_context", session_context)
    monkeypatch.setattr(scoped_service, "_reimbursement_page", page)
    result = run(scoped_service.self_page_reimbursements(
        {"mode": "self", "employee_id": me, "org_id": org_id, "org_name": "甲公司", "user": object()},
        page=1, page_size=20,
    ))
    assert result["total"] == 0
    assert captured["org_ids"] is None
    assert captured["args"]["employee_id"] == me


def test_create_own_reimbursement_ignores_client_employee(monkeypatch):
    me = uuid4()
    other = uuid4()
    org_id = uuid4()
    captured = {}

    async def create_reimbursement(target_org, user_id, payload, *, claimant_org_id=None, actor=None):
        captured.update(org=target_org, payload=payload, claimant=claimant_org_id, actor=actor)
        return {"id": "new"}

    monkeypatch.setattr(scoped_service.business, "create_reimbursement", create_reimbursement)
    viewer = SimpleNamespace(
        org_id=org_id, employee_id=me, user=SimpleNamespace(user_id=uuid4()))
    run(scoped_service.create_own_reimbursement(viewer, {
        "employee_id": other, "org_id": other, "subject": "交通", "amount": "12.00",
        "occurred_on": "2026-01-02",
    }))
    assert captured["payload"]["employee_id"] == me
    assert "org_id" not in captured["payload"]
    assert captured["org"] == org_id and captured["claimant"] == org_id


def test_submit_own_accepts_dict_viewer(monkeypatch):
    from contextlib import asynccontextmanager

    me = uuid4()
    org_id = uuid4()
    rid = uuid4()
    uid = uuid4()
    row = SimpleNamespace(org_id=org_id)
    captured = {}

    @asynccontextmanager
    async def session_context():
        yield object()

    async def get_row(_session, _employee_id, _rid):
        return row if _rid == rid else None

    async def submit_action(target_org, user_id, reimbursement_id, action, account_id):
        captured.update(org=target_org, user_id=user_id, rid=reimbursement_id, action=action)
        return {"ok": True}

    monkeypatch.setattr(scoped_service, "get_session_context", session_context)
    monkeypatch.setattr(repository, "get_employee_reimbursement", get_row)
    monkeypatch.setattr(scoped_service.business, "reimbursement_action", submit_action)
    user = SimpleNamespace(user_id=uid)
    run(scoped_service.submit_own_reimbursement(
        {"mode": "self", "employee_id": me, "org_id": org_id, "org_name": "", "user": user},
        rid,
    ))
    assert captured["user_id"] == uid and captured["action"] == "submit"


def test_submit_own_missing_reimbursement_is_not_found(monkeypatch):
    from contextlib import asynccontextmanager

    @asynccontextmanager
    async def session_context():
        yield object()

    async def missing(*_args, **_kwargs):
        return None

    monkeypatch.setattr(scoped_service, "get_session_context", session_context)
    monkeypatch.setattr(repository, "get_employee_reimbursement", missing)
    viewer = SimpleNamespace(employee_id=uuid4(), user=SimpleNamespace(user_id=uuid4()))
    with pytest.raises(AppException, match="报销单不存在"):
        run(scoped_service.submit_own_reimbursement(viewer, uuid4()))


def test_self_cannot_reject_or_run_payroll_admin_routes():
    from app.modules.mini.api import act_reimbursement, router

    body = SimpleNamespace(action="reject", account_id=None)
    with pytest.raises(AppException, match="无权执行该操作"):
        run(act_reimbursement(uuid4(), body, {"mode": "self"}))

    closed = {
        "/api/mini/payrolls/calculate",
        "/api/mini/payrolls/close",
        "/api/mini/payrolls/export",
        "/api/mini/payslips/{payslip_id}",
    }
    shared = {"/api/mini/reimbursements", "/api/mini/payrolls", "/api/mini/software-claims", "/api/mini/viewer"}
    for route in router.routes:
        path = getattr(route, "path", None)
        dependant = getattr(route, "dependant", None)
        if dependant is None:
            continue
        marks = [
            getattr(item.call, "__harness_permissions__", None)
            for item in dependant.dependencies
        ]
        marks = [item for item in marks if item]
        if path in closed:
            assert ("all", ("mini:access",)) in marks
        if path in shared:
            assert ("any", ("mini:access", "mini:reimbursement:self")) in marks
