"""审核定价：价格、交期与审计原子保存；真实库和外部模型不参与。"""
from decimal import Decimal
from types import SimpleNamespace as NS
from uuid import UUID, uuid4
import pytest
from pydantic import ValidationError
from sqlalchemy import select
from sqlmodel import Session
from app.core.exceptions import AppException
from app.modules.mes.quotation_models import MesQuotationEvent
from app.modules.mes.quotation_schemas import (
    QuotationApprovalBody, QuotationCommand, EngineeringBody, QuotationFinalApprovalBody,
)
from app.modules.mes.quotation_service import service
from test_quotations import store, run, attach, submit_final_review


def ready(store):
    body = store.body.model_copy(deep=True)
    body.lines[0].quantity_tiers = [Decimal(20), Decimal(30)]
    quote = run(service.save(None, body, store.user))
    attach(store, quote)
    quote = run(service.command(quote["id"], "submit", QuotationCommand(version_no=quote["version_no"]), store.user))
    row = quote["lines"][0]
    return run(service.engineering(quote["id"], EngineeringBody(version_no=quote["version_no"], lines=[dict(
        id=row["id"], quoted_material="AL6082", weight_kg="0.5", unit_price="12.80", engineering_note="工程核算说明",
        quantity_tiers=[dict(id=tier["id"], unit_price=value, calculation_note="原核算依据") for tier,value in zip(row["quantity_tiers"], ("12", "11"))])]), store.user, submit=True))


def body(quote, rate="1.2"):
    row = quote["lines"][0]
    return QuotationApprovalBody(version_no=quote["version_no"], price_adjustment_reason="结合客户要求调整最终售价", lines=[dict(
        id=row["id"], lead_days=18, first_review_rate=rate)])


def final_body(quote, rate=None, reason=""):
    row = quote["lines"][0]
    payload = dict(id=row["id"])
    if rate is not None:
        payload["final_review_rate"] = rate
    return QuotationFinalApprovalBody(version_no=quote["version_no"], price_adjustment_reason=reason, lines=[payload])


@pytest.mark.parametrize("missing", [False, True])
def test_review_blocked_after_department_transfer(store, missing):
    from sqlalchemy import MetaData, Table
    quote = ready(store)
    assert run(service.detail(quote["id"], store.reviewer))["can_approve"]
    department = None if missing else uuid4()
    with store.engine.begin() as conn:
        metadata = MetaData()
        account = Table("sys_user", metadata, autoload_with=conn)
        if department:
            table = Table("sys_department", metadata, autoload_with=conn)
            conn.execute(table.insert().values(id=department.hex, is_active=True))
        conn.execute(account.update().where(account.c.id == store.reviewer.user_id.hex)
                     .values(department_id=department.hex if department else None))
    assert not run(service.detail(quote["id"], store.reviewer))["can_approve"]
    with pytest.raises(AppException, match="部门"):
        run(service.approve(quote["id"], body(quote), store.reviewer))
    with pytest.raises(AppException, match="部门"):
        run(service.command(quote["id"], "reject", QuotationCommand(version_no=quote["version_no"], note="退回"), store.reviewer))


def test_reviewer_changes_primary_and_tier_prices_without_engineering_permission(store):
    quote = ready(store)
    reviewer = NS(**{**vars(store.reviewer), "permissions": ["mes:quotation:list", "mes:quotation:approve"]})
    approved = run(service.approve(quote["id"], body(quote), reviewer))
    row = approved["lines"][0]
    assert approved["status_code"] == "sales_adjustment" and approved["version_no"] == quote["version_no"] + 1
    assert row["engineering_unit_price"] == "12.80" and Decimal(row["first_review_rate"]) == Decimal("1.2")
    assert row["unit_price"] == "15.36" and row["lead_days"] == 18
    assert [t["engineering_unit_price"] for t in row["quantity_tiers"]] == ["12.00", "11.00"]
    assert [t["unit_price"] for t in row["quantity_tiers"]] == ["14.40", "13.20"]
    full = run(service.detail(quote["id"], store.user))["lines"][0]
    assert full["engineering_note"] == "工程核算说明" and full["quoted_material"] == "AL6082"
    assert all(t["calculation_note"] == "原核算依据" for t in full["quantity_tiers"])
    logs = [e for e in approved["events"] if e["action_key"] == "approval_price"]
    assert len(logs) == 3
    assert "工程原价12.80 EUR × 系数1.2" in logs[0]["note"] and "对客单价15.36 EUR" in logs[0]["note"]
    assert all("P1" in e["note"] and "结合客户要求" in e["note"] for e in logs)
    with Session(store.engine) as session:
        records = session.execute(select(MesQuotationEvent).where(MesQuotationEvent.quotation_id == UUID(quote["id"]), MesQuotationEvent.action_key == "approval_price")).scalars().all()
        assert all(e.created_by == reviewer.user_id and e.version_no_snapshot == approved["version_no"] for e in records)
    with pytest.raises(AppException):
        run(service.approve(quote["id"], body(approved), reviewer))


def test_final_review_blank_rate_keeps_first_review_and_override_uses_engineering_base(store):
    quote = ready(store)
    approved = run(service.approve(quote["id"], body(quote), store.reviewer))
    approved = submit_final_review(approved, store.user)
    kept = run(service.final_approve(approved["id"], final_body(approved), store.final))
    assert kept["status_code"] == "quoted"
    assert kept["lines"][0]["unit_price"] == "15.36"
    assert kept["lines"][0]["final_review_rate"] is None
    quote = ready(store)
    approved = run(service.approve(quote["id"], body(quote), store.reviewer))
    approved = submit_final_review(approved, store.user)
    overridden = run(service.final_approve(approved["id"], final_body(approved, "1.3", "复审调整售价"), store.final))
    row = overridden["lines"][0]
    assert Decimal(row["first_review_rate"]) == Decimal("1.2") and Decimal(row["final_review_rate"]) == Decimal("1.3")
    assert row["unit_price"] == "16.64"
    assert [t["unit_price"] for t in row["quantity_tiers"]] == ["15.60", "14.30"]
    logs = [e for e in overridden["events"] if e["action_key"] == "approval_price"]
    assert any("系数1.3" in e["note"] and "对客单价16.64 EUR" in e["note"] for e in logs)


@pytest.mark.parametrize("invalid", ["reason", "rate", "stale", "self_review", "permission", "scope"])
def test_invalid_price_approval_rolls_back_prices_delivery_and_audit(store, invalid):
    quote = ready(store); supplied = body(quote); reviewer = store.reviewer
    before = run(service.detail(quote["id"], store.user))
    if invalid == "reason": supplied.price_adjustment_reason = ""
    if invalid == "rate":
        with pytest.raises(ValidationError):
            QuotationApprovalBody(version_no=quote["version_no"], lines=[dict(id=quote["lines"][0]["id"], lead_days=18, first_review_rate="0")])
        return
    if invalid == "stale": supplied.version_no -= 1
    if invalid == "self_review": reviewer = store.user
    if invalid == "permission": reviewer = NS(**{**vars(reviewer), "permissions": ["mes:quotation:list", "mes:quotation:price"]})
    if invalid == "scope": reviewer = NS(**{**vars(reviewer), "org_id": store.foreign_org})
    with pytest.raises(AppException): run(service.approve(quote["id"], supplied, reviewer))
    loaded = run(service.detail(quote["id"], store.user))
    assert loaded == before


def test_unchanged_prices_need_no_reason_and_backward_compatible_delivery_only_approval(store):
    quote = ready(store)
    approved = run(service.approve(quote["id"], QuotationApprovalBody(version_no=quote["version_no"],lines=[dict(id=quote["lines"][0]["id"],lead_days=14)]), store.reviewer))
    assert approved["lines"][0]["unit_price"] == "12.80"
    assert approved["lines"][0]["engineering_unit_price"] == "12.80"
    assert not any(e["action_key"] == "approval_price" for e in approved["events"])


@pytest.mark.parametrize("value", ["NaN", "Infinity", "-1", "0", "100.0001", "1.00001"])
def test_approval_price_has_same_money_constraints_as_engineering(value):
    with pytest.raises(ValidationError):
        QuotationApprovalBody(version_no=1, lines=[dict(id=uuid4(),lead_days=10,first_review_rate=value)])
    with pytest.raises(ValidationError):
        QuotationFinalApprovalBody(version_no=1, lines=[dict(id=uuid4(),final_review_rate=value)])


def test_final_approval_notifies_sales_once(store, monkeypatch):
    quote = ready(store)
    approved = submit_final_review(run(service.approve(quote["id"], body(quote), store.reviewer)), store.user)
    calls = []

    async def capture(_session, _actor, alert):
        calls.append(alert)

    monkeypatch.setattr("app.modules.mes.quotation_service.publish_quote_alert", capture)
    result = run(service.final_approve(approved["id"], final_body(approved), store.final))
    with pytest.raises(AppException):
        run(service.final_approve(approved["id"], final_body(approved), store.final))
    item, = calls
    assert item["scene"] == "quoted" and item["version_no"] == result["version_no"]
    assert item["owner_user_id"] == store.user.user_id
