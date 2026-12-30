"""经营财务结构化查询的离线授权、聚合与关联验证。"""
import asyncio
from contextlib import asynccontextmanager
from dataclasses import replace
from datetime import date
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy import Column, MetaData, Table, create_engine

from app.auth.schemas import AuthenticatedUser
from app.framework.db.models import utc_now
from app.framework.db.tenant import use_tenant_schema
from app.integrations import harness_query_repository as repo, harness_plan_repository as plans
from app.integrations.erp_discovery.catalog import authorized_catalog, compile_catalog, validate_query
from app.integrations.harness_query_schemas import QueryRequest
from app.integrations.harness_relations import relation_id
from app.modules.mini.ai_catalog import FINANCE_FIELDS
from app.modules.organization.models import SysOrg
from resource_query.models import QueryPlan


@pytest.fixture
def user():
    return AuthenticatedUser(auth_user_id=uuid4(), tenant_id=uuid4(), tenant_no="demo", tenant_schema="t_demo",
        user_id=uuid4(), org_id=uuid4(), permissions=["mini:access"], enabled_plugin_keys=["mini"],
        permission_scopes={"mini:access": "organization"})


@pytest.fixture(scope="module")
def docs():
    return [d for d in compile_catalog() if d.get("plugin_key") == "mini" and d["kind"] in {"resource", "metric"}]


def test_catalog_and_scope(user, docs):
    resources = {d["id"]: d for d in docs if d["kind"] == "resource"}
    assert set(resources) == {"resource:" + name for name in FINANCE_FIELDS}
    assert len(resources) == 16
    assert len(authorized_catalog(docs, user)) == 16
    scopes = {**user.permission_scopes, "mini:project:finance:view": "organization"}
    full = user.model_copy(update={"permissions": list(scopes), "permission_scopes": scopes})
    assert len(authorized_catalog(docs, full)) == len(docs) == 20
    for name, fields in FINANCE_FIELDS.items():
        assert {f["name"] for f in resources["resource:" + name]["fields"]} == {"id", "org_id", *fields}
        assert not set(repo.RESOURCES[name].ai_fields) & {
            "account_hash", "account_name", "employee_id", "bank_extra_masked", "payment_note", "subject", "remark",
            "contribution_reason", "created_by", "updated_by", "deleted_at", "flex_form"}
    for update in (dict(enabled_plugin_keys=[]), dict(permissions=["mini:reimbursement:self"]),
                   *(dict(permission_scopes={"mini:access": scope}) for scope in ["self", "related"]),
                   dict(permission_scopes={})):
        principal = user.model_copy(update=update)
        assert not authorized_catalog(docs, principal)
        with pytest.raises(HTTPException) as error:
            validate_query(QueryRequest(operation="query", resource="mini_cash_entry"), principal)
        assert error.value.status_code == 403


@pytest.mark.parametrize("kwargs", [
    {"fields": ["flex_form"]}, {"filters": [{"field": "source_id", "op": "eq", "value": "test"}]},
    {"order": [{"field": "source_id", "direction": "asc"}]},
    {"aggregate": {"function": "max", "field": "flex_form"}},
    {"group_by": ["created_by"], "aggregate": {"function": "count"}},
])
def test_hidden_fields_denied_on_all_query_paths(user, kwargs):
    with pytest.raises(HTTPException) as error:
        validate_query(QueryRequest(operation="query", resource="mini_cash_entry", **kwargs), user)
    assert error.value.status_code == 400


@pytest.fixture
def ledger(monkeypatch, user):
    metadata = MetaData()
    models = [SysOrg] + [repo.RESOURCES[n].table_model for n in
                          ("mini_cash_entry", "mini_reimbursement", "mini_payroll", "mini_payslip")]
    for model in models:
        original = model.__table__
        fields = {"id", "is_active"} if model is SysOrg else set(repo.RESOURCES[original.name].ai_fields)
        Table(original.name, metadata, *(Column(c.name, c.type, primary_key=c.primary_key)
              for c in original.columns if c.name in fields | {"deleted_at"}))
    engine = create_engine("sqlite://")
    metadata.create_all(engine)
    with engine.begin() as conn:
        conn.info["tables"] = metadata.tables

        def insert(name, **values):
            identity = uuid4()
            conn.execute(metadata.tables[name].insert().values(id=identity, **values))
            return identity

        other, inactive = uuid4(), uuid4()
        for org in (user.org_id, other, inactive):
            conn.execute(metadata.tables["sys_org"].insert().values(id=org, is_active=org != inactive))
        for org, value, deleted in ((user.org_id, "10.25", None), (user.org_id, "2.10", None),
                                    (other, "500", None), (inactive, "800", None), (user.org_id, "900", utc_now())):
            insert("mini_cash_entry", org_id=org, direction_code="expense", amount=Decimal(value),
                   occurred_on=date(2026, 3, 2), deleted_at=deleted)
        insert("mini_cash_entry", org_id=user.org_id, direction_code="income", amount=Decimal("21.50"),
               occurred_on=date(2026, 3, 3))
        for status, entry, amount in (("paid", None, 6), ("paid", uuid4(), 12), ("submitted", None, 18),
                                      ("pending_payment", None, 24)):
            insert("mini_reimbursement", org_id=user.org_id, status_code=status, cash_entry_id=entry, amount=amount)
        for state, org, amount in (("closed", user.org_id, 123), ("draft", user.org_id, 50),
                                   ("closed", other, 20)):
            batch = insert("mini_payroll", org_id=org, period_month=date(2026, 3, 1), status_code=state)
            insert("mini_payslip", org_id=user.org_id, payroll_id=batch, employer_cost_amount=amount)
        @asynccontextmanager
        async def session():
            yield SimpleNamespace(execute=AsyncMock(side_effect=conn.execute))
        monkeypatch.setattr(repo, "get_session_context", session)
        with use_tenant_schema(user.tenant_schema):
            yield conn
    engine.dispose()


def test_metrics_and_tenant_isolation(ledger, docs, user):
    def run(query, principal=user):
        return asyncio.run(repo.read_query(repo.RESOURCES[query.resource], query, principal))

    results = {}
    for metric in (doc for doc in docs if doc["kind"] == "metric"):
        query = QueryRequest.model_validate({**metric["recipe"], "group_by": []})
        results[metric["id"]] = run(query)["value"]
    assert results == {"metric:mini_cash_expense": 12.35, "metric:mini_cash_income": 21.5,
                       "metric:mini_unpaid_claims": 24, "metric:mini_unmatched_claims": 6}
    query = QueryRequest(operation="query", resource="mini_cash_entry", group_by=["direction_code"],
                         aggregate={"function": "sum", "field": "amount"}, limit=1)
    page = run(query)
    assert page["groups"] == [{"direction_code": "expense", "value": 12.35}]
    assert page["next_offset"] == 1
    global_user = user.model_copy(update={"permission_scopes": {"mini:access": "all"}})
    assert run(query, global_user)["groups"][0]["value"] == 512.35
    with use_tenant_schema("t_unrelated"), pytest.raises(HTTPException) as error:
        run(query)
    assert error.value.status_code == 403


def test_payroll_join_applies_both_scopes(ledger, user, monkeypatch):
    # 仅在内存模拟已验证的工资册外键，不读写部署快照。
    source, target = "mini_payslip", "mini_payroll"
    fk = dict(fields=["payroll_id"], target=target, target_fields=["id"], validated=True)
    monkeypatch.setattr(plans, "load_snapshot", lambda: dict(tables=[
        dict(name=source, primary_key=["id"], foreign_keys=[fk]), dict(name=target, primary_key=["id"])]))
    plan = QueryPlan.model_validate(dict(
        root={"resource": source, "alias": "p"},
        joins=[{"from_alias": "p", "relation_id": relation_id(source, ["payroll_id"], target, ["id"]), "alias": "b"}],
        filters=[{"field": "b.status_code", "op": "eq", "value": "closed"}],
        group_by=["b.period_month"], select=[{"field": "b.period_month", "as": "month"}],
        aggregates=[{"function": "sum", "field": "p.employer_cost_amount", "as": "cost"}]))
    compiled = plans.compile_erp_plan(plan, user)
    assert ledger.execute(compiled.statement).all() == [(date(2026, 3, 1), 123)]


@pytest.mark.parametrize("fields", [(), ("id", "id"), ("id", "missing_column")])
def test_invalid_allowlist_never_falls_back_to_all_fields(monkeypatch, fields):
    name = "mini_cash_entry"
    item = repo.registered_ai_resources()[name]
    invalid = replace(item, definition=replace(item.definition, fields=fields))
    monkeypatch.setattr(repo, "registered_ai_resources", lambda: {name: invalid})
    with pytest.raises(RuntimeError, match="Invalid Harness field declaration"):
        repo._build_resources()


def test_period_aggregate_includes_all_pages(ledger, user):
    name = "mini_cash_entry"
    table = ledger.info["tables"][name]
    ledger.execute(table.insert(), [
        dict(id=uuid4(), org_id=user.org_id, direction_code="expense", occurred_on=day, amount=Decimal("1.00"))
        for day in [date(2026, 4, 1)] * 301 + [date(2026, 5, 1)]
    ])
    query = QueryRequest(operation="query", resource=name, limit=1, filters=[
        {"field": "occurred_on", "op": "gte", "value": "2026-04-01"},
        {"field": "occurred_on", "op": "lt", "value": "2026-05-01"},
        {"field": "direction_code", "op": "eq", "value": "expense"},
    ], aggregate={"function": "sum", "field": "amount"})
    assert asyncio.run(repo.read_query(repo.RESOURCES[name], query, user))["value"] == 301


def test_project_guard_and_employee_funds(user):
    from app.modules.mini import api, catalog, tenant_setup
    assert "mini:access" not in tenant_setup.PERMISSION_KEYS
    funds = {menu.key for menu in catalog.MENUS if menu.parent_key == "MiniFunds"}
    assert funds.intersection(tenant_setup.MENU_KEYS) == {"MiniCashClaims"}
    employee = user.model_copy(update={"permissions": list(tenant_setup.PERMISSION_KEYS),
                                       "permission_scopes": {key: "self" for key in tenant_setup.PERMISSION_KEYS}})
    guarded = [r for r in api.router.routes if "/bank-drafts" in getattr(r, "path", "")
               or getattr(r, "endpoint", None) is api.cash_ledger]
    assert any(r.endpoint is api.cash_ledger for r in guarded)
    assert any("/bank-drafts" in r.path for r in guarded)
    for route in guarded:
        with pytest.raises(HTTPException) as error:
            asyncio.run(route.dependencies[0].dependency(employee))
        assert error.value.status_code == 403
    for name in ("mini_project_settlement", "mini_contract", "mini_receipt", "mini_project_cost"):
        with pytest.raises(HTTPException) as error:
            validate_query(QueryRequest(operation="query", resource=name), user)
        assert error.value.status_code == 403


def test_protected_text_on_queries_and_plans(ledger, user, monkeypatch):
    name = "mini_cash_entry"
    table = ledger.info["tables"][name]
    ledger.execute(table.update().values(summary="私人信息 借款 13800000000", purpose="私人备注"))

    def run(**kw):
        query = QueryRequest(operation="query", resource=name, **kw)
        return asyncio.run(repo.read_query(repo.RESOURCES[name], query, user))

    assert run(fields=["summary", "purpose"])["rows"] == [{"summary": "借款", "purpose": None}] * 3
    assert not run(fields=["summary"], filters=[{"field": "purpose", "op": "eq", "value": "私人备注"}])["rows"]
    assert run(group_by=["summary"], aggregate={"function": "count"})["groups"] == [{"summary": "借款", "value": 3}]
    monkeypatch.setattr(plans, "load_snapshot", lambda: dict(tables=[dict(name=name, primary_key=["id"])]))
    plan = QueryPlan.model_validate(dict(root={"resource": name, "alias": "e"},
        select=[{"field": "e.summary", "as": "description"}]))
    assert ledger.execute(plans.compile_erp_plan(plan, user).statement).all() == [("借款",)] * 3
