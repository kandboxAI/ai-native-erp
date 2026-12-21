"""项目财务查看授权、组织范围及普通编辑回归；不访问真实数据库。"""
from contextlib import asynccontextmanager
from datetime import date
from decimal import Decimal
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.auth.dependencies import get_current_user
from app.auth.schemas import AuthenticatedUser
from app.core.exceptions import AppException
from app.modules.mini import api, deletion_service, scoped_service as scoped, service
from app.modules.mini.models import SampleProject


def run(coroutine):
    try:
        coroutine.send(None)
    except StopIteration as done:
        return done.value
    finally:
        coroutine.close()
    raise AssertionError("测试不允许真实 I/O")


@pytest.fixture
def env(monkeypatch):
    org, other = uuid4(), uuid4()
    user = AuthenticatedUser(auth_user_id=uuid4(), tenant_id=uuid4(), tenant_no="test",
        tenant_schema="t_test", user_id=uuid4(), org_id=org, org_ids=[org],
        permissions=["mini:access"], permission_scopes={"mini:access": "all"})
    scope = scoped.BusinessScope(user)
    session = NS(commit=AsyncMock(), add=Mock())

    @asynccontextmanager
    async def context():
        yield session

    async def organizations(_scope, permission="mini:access"):
        if permission == scoped.PROJECT_FINANCE_PERMISSION:
            return [{"id": org, "org_name": "本组织"}]
        return [{"id": org, "org_name": "本组织"}, {"id": other, "org_name": "其他组织"}]

    monkeypatch.setattr(scoped, "organizations", organizations)
    monkeypatch.setattr(scoped, "owner", AsyncMock(return_value=org))
    monkeypatch.setattr(scoped, "new_org", AsyncMock(return_value=org))
    monkeypatch.setattr(service, "get_session_context", context)
<<<<<<< Updated upstream
=======
    monkeypatch.setattr(scoped, "get_session_context", context)
    monkeypatch.setattr(scoped.project_task_repository, "project_counts", AsyncMock(return_value={}))
>>>>>>> Stashed changes
    monkeypatch.setattr(service.repository, "project_member_map", AsyncMock(return_value={}))
    monkeypatch.setattr(deletion_service, "get_session_context", context)
    return NS(org=org, other=other, user=user, scope=scope, session=session)


def financial_row():
    return {"id": str(uuid4()), "project_name": "项目", "status_code": "active",
        **{key: 123 for key in scoped.PROJECT_FINANCIAL_FIELDS}}


def test_project_plan_preserves_existing_fields_and_checks_partial_dates(env):
    current = SampleProject(org_id=env.org, project_name="旧项目", status_code="closed",
                            priority_code="high", phase_name="验收", goal="完成交付",
                            description="<p>内部说明</p>", planned_end_date=date(2027, 1, 5))
    plan = service.project_plan(current, {"planned_start_date": date(2027, 1, 5)})
    assert plan["priority_code"] == "high" and plan["status_code"] == "closed"
    assert plan["phase_name"] == "验收" and plan["goal"] == "完成交付"
    assert not {"description", "goal"} & service.repository.dump_model(current).keys()
    assert service.project_plan(current, {"goal": None})["goal"] is None
    for fields in ({"planned_start_date": date(2027, 1, 6)}, {"priority_code": "invalid"},
                   {"actual_start_date": date(2027, 2, 1), "actual_end_date": date(2027, 1, 1)}):
        with pytest.raises(AppException) as error:
            service.project_plan(current, fields)
        assert error.value.status_code == 422


def test_project_rejects_manager_outside_members_and_removing_current_manager(env, monkeypatch):
    manager = uuid4()
    current = SampleProject(org_id=env.org, project_name="交付", status_code="active", manager_employee_id=manager)
    monkeypatch.setattr(service.repository, "get_project", AsyncMock(return_value=current))
    for identity, values in [(None, {"manager_employee_id": manager}), (current.id, {})]:
        with pytest.raises(AppException) as error:
            run(service.save_project(env.org, env.user.user_id, identity, {
                "project_name": "交付", "member_employee_ids": [uuid4()], **values,
            }))
        assert error.value.status_code == 422
    env.session.commit.assert_not_awaited()


def test_project_card_counts_follow_scoped_task_aggregate(env, monkeypatch):
    first, second = financial_row(), financial_row()
    monkeypatch.setattr(service, "projects", AsyncMock(side_effect=[[first], [second]]))
    scoped.project_task_repository.project_counts.return_value = {first["id"]: (7, 3)}
    rows = run(scoped.projects(env.scope))
    assert [(row["task_count"], row["completed_task_count"]) for row in rows] == [(7, 3), (0, 0)]
    scoped.project_task_repository.project_counts.assert_awaited_once_with(env.session, env.scope)


def test_project_list_omits_all_financial_fields_without_permission(env, monkeypatch):
    rows = AsyncMock(return_value=[financial_row()])
    monkeypatch.setattr(service, "projects", rows)
    result = run(scoped.projects(env.scope))
    assert len(result) == 2
    for row in result:
        assert not row["can_view_financial"]
        assert not scoped.PROJECT_FINANCIAL_FIELDS.intersection(row)
        assert row["project_name"] == "项目"
    assert all(call.kwargs == {"include_financial": False} for call in rows.await_args_list)


def test_financial_permission_only_reveals_authorized_organizations(env, monkeypatch):
    env.user.permissions.append(scoped.PROJECT_FINANCE_PERMISSION)
    rows = AsyncMock(return_value=[financial_row()])
    monkeypatch.setattr(service, "projects", rows)
    result = run(scoped.projects(env.scope))
    assert result[0]["can_view_financial"] and result[0]["labor_cost"] == 123
    assert not result[1]["can_view_financial"]
    assert not scoped.PROJECT_FINANCIAL_FIELDS.intersection(result[1])
    assert [call.kwargs["include_financial"] for call in rows.await_args_list] == [True, False]


def test_basic_project_list_does_not_query_financial_records(env, monkeypatch):
    project = SampleProject(org_id=env.org, project_name="项目", pipeline_amount=Decimal("900"))
    monkeypatch.setattr(service.repository, "list_projects", AsyncMock(return_value=[project]))
    queries = ["list_contracts", "list_receipts_for", "list_costs", "labor_cost_by_project"]
    for name in queries:
        monkeypatch.setattr(service.repository, name, AsyncMock())
    result = run(service.projects(env.org, include_financial=False))
    assert "pipeline_amount" not in result[0]
    for name in queries:
        getattr(service.repository, name).assert_not_awaited()


@pytest.mark.parametrize("name,args", [
    ("project_detail", lambda: (uuid4(),)),
    ("add_contract", lambda: (uuid4(), uuid4(), {})),
    ("add_plan", lambda: (uuid4(), uuid4(), {})),
    ("add_project_receipt", lambda: (uuid4(), uuid4(), {})),
    ("add_project_cost", lambda: (uuid4(), uuid4(), {})),
])
@pytest.mark.parametrize("outside_org", [False, True])
def test_financial_operations_reject_missing_permission_or_outside_scope(env, monkeypatch, name, args, outside_org):
    if outside_org:
        env.user.permissions.append(scoped.PROJECT_FINANCE_PERMISSION)
        scoped.owner.return_value = env.other
    operation = AsyncMock()
    monkeypatch.setattr(service, name, operation)
    with pytest.raises(AppException) as error:
        run(scoped.invoke(name, env.scope, *args()))
    assert error.value.status_code == 403
    operation.assert_not_awaited()


@pytest.mark.parametrize("resource", ["contracts", "project-costs", "receipt-plans"])
def test_financial_deletion_requires_permission_before_locking_or_writing(env, monkeypatch, resource):
    monkeypatch.setattr(deletion_service.access_repository, "record_org", AsyncMock(return_value=env.org))
    monkeypatch.setattr(deletion_service, "lock_org", AsyncMock())
    with pytest.raises(AppException) as error:
        run(deletion_service.delete_record(env.scope, resource, uuid4()))
    assert error.value.status_code == 403
    deletion_service.lock_org.assert_not_awaited()
    env.session.commit.assert_not_awaited()


@pytest.mark.parametrize("creating", [False, True])
def test_basic_save_response_does_not_disclose_stored_amount(env, monkeypatch, creating):
    save = AsyncMock(return_value=financial_row())
    monkeypatch.setattr(service, "save_project", save)
    result = run(scoped.save_project(env.scope, env.user.user_id, None if creating else uuid4(), {"project_name": "改名"}))
    assert not result["can_view_financial"]
    assert not scoped.PROJECT_FINANCIAL_FIELDS.intersection(result)
    save.assert_awaited_once()


def test_authorized_detail_retains_financial_data(env, monkeypatch):
    env.user.permissions.append(scoped.PROJECT_FINANCE_PERMISSION)
    detail = AsyncMock(return_value={"id": str(uuid4()), "labor_cost": 123,
        "contracts": [{"total_amount": 900}], "costs": [{"amount": 50}]})
    monkeypatch.setattr(service, "project_detail", detail)
    result = run(scoped.project_detail(env.scope, uuid4()))
    assert result["can_view_financial"]
    assert result["labor_cost"] == 123
    assert result["contracts"][0]["total_amount"] == 900
    assert result["costs"][0]["amount"] == 50
    detail.assert_awaited_once()


def test_unauthorized_project_amount_update_is_rejected(env, monkeypatch):
    save = AsyncMock()
    monkeypatch.setattr(service, "save_project", save)
    with pytest.raises(AppException) as error:
        run(scoped.save_project(env.scope, env.user.user_id, uuid4(), {"pipeline_amount": 0}))
    assert error.value.status_code == 403
    save.assert_not_awaited()


@pytest.mark.parametrize("amount,expected", [(None, Decimal("900")), (0, Decimal("0"))])
def test_save_preserves_omitted_pipeline_amount_and_accepts_explicit_zero(env, monkeypatch, amount, expected):
    project = SampleProject(org_id=env.org, project_name="项目", pipeline_amount=Decimal("900"))
    monkeypatch.setattr(service.repository, "get_project", AsyncMock(return_value=project))
    monkeypatch.setattr(service.repository, "list_projects", AsyncMock(return_value=[project]))
    monkeypatch.setattr(service.repository, "list_flex_fields", AsyncMock(return_value=[]))
    save = AsyncMock(return_value=project)
    monkeypatch.setattr(service.repository, "save_project", save)
    payload = {"project_name": "改名", "status_code": "active"}
    if amount is not None:
        payload["pipeline_amount"] = amount
    run(service.save_project(env.org, env.user.user_id, project.id, payload))
    assert save.await_args.args[3]["pipeline_amount"] == expected
    env.session.commit.assert_awaited_once()


def test_http_contract_rejects_financial_access_but_allows_basic_save(env, monkeypatch):
    app = FastAPI()
    app.include_router(api.router)
    app.dependency_overrides[get_current_user] = lambda: env.user
    app.dependency_overrides[api.business_user] = lambda: env.scope
    save = AsyncMock(return_value={"id": str(uuid4()), "project_name": "项目"})
    monkeypatch.setattr(scoped, "save_project", save)
    identity = str(uuid4())
    with TestClient(app) as client:
        assert client.get(f"/api/mini/projects/{identity}").status_code == 403
        for path in [f"projects/{identity}/contracts", f"contracts/{identity}/plans",
                     f"contracts/{identity}/receipts", f"projects/{identity}/costs"]:
            assert client.post(f"/api/mini/{path}", json={}).status_code == 403
        assert client.put(f"/api/mini/projects/{identity}", json={"project_name": "项目"}).status_code == 200
    assert "pipeline_amount" not in save.await_args.args[-1]
