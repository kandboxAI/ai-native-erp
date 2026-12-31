"""企业网银导入的离线回归。可通过 MINI_BANK_SAMPLE 指定本地原始明细做只读验收。"""
import asyncio
import base64
import os
from contextlib import asynccontextmanager
from decimal import Decimal
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import pytest
from openpyxl import Workbook
from sqlalchemy import Column, JSON, MetaData, Table
from sqlalchemy.dialects.postgresql import JSONB, dialect
from sqlalchemy.schema import CreateTable
from sqlmodel import Session, create_engine, select

from app.core.exceptions import AppException
from app.modules.mini import bank_service as svc, bank_parser, bank_schemas as schema
from app.modules.mini.ai_catalog import PROVIDER
from app.modules.mini.models import ProjectSettlement, BankBinding, BankDraft, BankLine, SampleAccount, SampleAccountBalance, SampleCashEntry


def workbook(error=None, *, extra=False, reversals=False):
    book = Workbook()
    sheet = book.active
    sheet.append(["历史明细"])
    sheet.append(bank_parser.HEADER)
    if extra:
        sheet.append(["0", "1234567890", "", "2026-04-09 09:00:00", "借", "1.00", "", "", "手续费", "", "", "2,099.01"])
    sheet.append(["0", "1234567890", "3333333", "2026-04-04 12:00:00", "贷", " ", "2,000.01", "", "利息", "", "测试", "2,100.01"])
    sheet.append(["0", "1234567890", "", "2026-04-02 10:00:00", "借", "10.00", "", "", "报销", "", "", "100.00"])
    if reversals:
        sheet["F4"], sheet["G3"], sheet["L3"] = "-10.00", "-20.00", "80.00"
    if error:
        sheet[error[0]] = error[1]
    stream = BytesIO()
    book.save(stream)
    return base64.b64encode(stream.getvalue()).decode()


@pytest.mark.parametrize("error", [("B4", "333333333"), ("L3", "123"), ("G3", "0.001"),
                                   ("E4", "贷"), ("I4", "=1"), ("D4", "无效"), ("A2", "错误")])
def test_reject_invalid(error):
    with pytest.raises(AppException):
        bank_parser.parse(workbook(error), uuid4())


def test_reversals(scope):
    data = workbook(reversals=True)
    rows = bank_parser.parse(data, scope.org)[2]
    assert [(r["row_no"], r["amount"], r["category_code"]) for r in rows] == [
        (4, Decimal("10"), "other_income"), (3, Decimal("-20"), "other_expense")]
    asyncio.run(flow(scope, data, 2))


@pytest.mark.parametrize("error", [("F4", "0"), ("G4", "-1"), ("E4", "贷"), ("L3", "120")])
def test_invalid_reversals(error):
    with pytest.raises(AppException, match="余额|借贷"):
        bank_parser.parse(workbook(error, reversals=True), uuid4())


@pytest.mark.skipif(not os.getenv("MINI_BANK_REVERSAL_SAMPLE"), reason="未指定含冲正的本地验收文件")
def test_local_reversals(scope):
    data = base64.b64encode(Path(os.environ["MINI_BANK_REVERSAL_SAMPLE"]).read_bytes()).decode()
    rows = bank_parser.parse(data, scope.org)[2]
    assert {r["row_no"] for r in rows if r["amount"] > 0} >= {65, 68}
    asyncio.run(flow(scope, data, 67))


def test_policy():
    for model in [ProjectSettlement, BankBinding, BankDraft, BankLine]:
        table = model.__table__
        assert table.schema is None and table.comment and all(c.comment for c in table.columns)
        assert all(f.ondelete == "RESTRICT" for f in table.foreign_keys)
        assert "CREATE TABLE" in str(CreateTable(table).compile(dialect=dialect()))
    assert ("POST", "/api/mini/bank-drafts/{draft_id}/apply") in PROVIDER.deny_routes
    assert ("GET", "/api/mini/bank-drafts/{draft_id}") in PROVIDER.deny_routes
    assert ("PATCH", "/api/mini/bank-drafts/{draft_id}/revise") in PROVIDER.write_routes


@pytest.fixture
def scope(monkeypatch):
    objects = {}

    async def upload(*, file_name, content, **kwargs):
        identity = uuid4()
        objects[identity] = SimpleNamespace(id=identity, original_file_name=file_name, raw=content, ref=None)
        return {"id": str(identity)}

    async def bind(db, ids, *, user, **ref):
        objects[ids[0]].ref = ref

    async def get(db, identity, **ref):
        item = objects[identity]
        if item.ref != ref:
            raise AppException("原件绑定不一致", 409)
        return item, item.raw

    async def remove(db, identity, **ref):
        return (await get(db, identity, **ref))[0]

    async def delete(item):
        del objects[item.id]

    monkeypatch.setattr(svc.archives, "files", SimpleNamespace(upload_bytes=upload, bind=bind,
        read_bound_for_ingest=get, remove_bound_reference=remove, delete_storage_object=delete))
    engine = create_engine("sqlite://")
    meta = MetaData()
    from app.modules.mini.models import (SamplePayroll, SamplePayslip, PayrollAllocation, SampleReimbursement)
    from app.modules.mini.models import SampleProject, SampleContract, SampleProjectCost, SampleReceipt, SampleReceiptPlan
    for model in [ProjectSettlement, SampleProject, SampleContract, SampleProjectCost, SampleReceipt, SampleReceiptPlan,
                  BankBinding, BankDraft, BankLine, SampleAccount, SampleAccountBalance, SampleCashEntry,
                  SamplePayroll, SamplePayslip, PayrollAllocation, SampleReimbursement]:
        Table(model.__tablename__, meta, *(Column(c.name, JSON if isinstance(c.type, JSONB) else c.type,
              primary_key=c.primary_key, nullable=c.nullable) for c in model.__table__.columns))
    meta.create_all(engine)

    @asynccontextmanager
    async def context():
        with Session(engine) as db:
            async def execute(stmt):
                return db.exec(stmt)

            yield SimpleNamespace(add=db.add, exec=execute, flush=AsyncMock(side_effect=db.flush),
                                  commit=AsyncMock(side_effect=db.commit))

    org = uuid4()
    monkeypatch.setattr(svc, "get_session_context", context)
    monkeypatch.setattr(svc.scoped_service, "owner", AsyncMock(return_value=org))
    monkeypatch.setattr(svc.scoped_service, "new_org", AsyncMock(return_value=org))
    yield SimpleNamespace(user_id=uuid4(), user=SimpleNamespace(org_id=org), objects=objects, org=org, engine=engine)
    engine.dispose()


def confirm(d, changes=None):
    return schema.Confirmation(revision=d["revision"], preview=d["preview"], confirmed=True,
        account_id=d["account_id"], account_name=None if d["account_id"] else "银行",
        choices=changes if changes is not None else [dict(row_no=r["row_no"], category_code=r["category_code"], match="new")
            for r in d["items"] if not r["duplicate"]])


async def flow(scope, content, count):
    upload = schema.Upload(content_base64=content, request_no=uuid4())
    receipt = await svc.stage(scope, upload)
    assert receipt["count"] == count
    assert await svc.lookup(scope, upload.request_no) == receipt
    identity = UUID(receipt["id"])
    assert len(await svc.pending(scope)) == 1
    review = await svc.review(scope, identity, 1)
    assert set(review["items"][0]) == {"row_no", "direction", "hint", "category_code", "needs_purpose"}
    before = await svc.preview(scope, identity, None)
    first = before["items"][0]
    category = "other_income" if Decimal(first["amount"]) > 0 else "other_expense"
    await svc.revise(scope, identity, schema.Revision(revision=1, changes=[
        dict(row_no=first["row_no"], category_code=category)]))
    with pytest.raises(AppException):
        await svc.apply(scope, identity, confirm(before))
    info = await svc.preview(scope, identity, None)
    assert info["items"][0]["category_code"] == category
    assert Decimal(info["opening"]) + sum(Decimal(r["amount"]) for r in info["items"]) == Decimal(info["closing"])
    result = await svc.apply(scope, identity, confirm(info))
    assert result["created"] == count
    with pytest.raises(AppException):
        await svc.apply(scope, identity, confirm(info))
    upload.request_no = uuid4()
    second = UUID((await svc.stage(scope, upload))["id"])
    repeat = await svc.preview(scope, second, None)
    assert repeat["bound"] and all(r["duplicate"] for r in repeat["items"])
    assert (await svc.apply(scope, second, confirm(repeat)))["skipped"] == count
    with Session(scope.engine) as db:
        entries = db.exec(select(SampleCashEntry)).all()
        assert len(entries) == count
        archive = db.get(BankDraft, identity)
        assert archive.file_id and len(scope.objects) == 1
        assert (await svc.archives.unpack(db, archive))[1] == base64.b64decode(content)
        assert all(line.draft_id == identity for line in db.exec(select(BankLine).where(BankLine.entry_id.is_not(None))))
        assert db.exec(select(SampleAccountBalance)).one().amount == Decimal(info["closing"])
        opening = db.exec(select(SampleAccount)).one().opening_balance
        assert opening + sum(e.amount if e.direction_code == "income" else -e.amount for e in entries) == Decimal(info["closing"])


def agent_statement(scope, monkeypatch, count):
    from app.auth.schemas import AuthenticatedUser
    from app.framework.db.tenant import use_tenant_schema
    from app.integrations import harness_query_repository as repo
    from app.integrations.harness_query_schemas import QueryRequest
    from app.modules.organization.models import SysOrg

    user = AuthenticatedUser(auth_user_id=uuid4(), tenant_id=uuid4(), tenant_no="demo", tenant_schema="t_demo",
        user_id=scope.user_id, org_id=scope.org, permissions=["mini:access"], enabled_plugin_keys=["mini"],
        permission_scopes={"mini:access": "organization"})
    org = Table("sys_org", MetaData(), *(Column(c.name, c.type) for c in SysOrg.__table__.columns
                                       if c.name in {"id", "is_active", "deleted_at"}))
    org.create(scope.engine)
    with scope.engine.begin() as conn, use_tenant_schema(user.tenant_schema):
        conn.execute(org.insert().values(id=scope.org, is_active=True))

        @asynccontextmanager
        async def session():
            yield SimpleNamespace(execute=AsyncMock(side_effect=conn.execute))

        monkeypatch.setattr(repo, "get_session_context", session)
        query = QueryRequest(operation="query", resource="mini_bank_line", limit=100, include_count=True,
                             fields=["bank_summary", "bank_purpose", "amount", "purpose_match_hash"])
        result = asyncio.run(repo.read_query(repo.RESOURCES[query.resource], query, user))
        assert result["total"] == len(result["rows"]) == count
        assert all(len(r["purpose_match_hash"] or "") <= 16 for r in result["rows"])
        return result["rows"]


def test_import_twice(scope, monkeypatch):
    asyncio.run(flow(scope, workbook(), 2))
    agent_statement(scope, monkeypatch, 2)


@pytest.mark.skipif(not os.getenv("MINI_BANK_SAMPLE"), reason="未指定本地验收文件")
def test_local_statement(scope, monkeypatch):
    content = base64.b64encode(Path(os.environ["MINI_BANK_SAMPLE"]).read_bytes()).decode()
    asyncio.run(flow(scope, content, 75))
    rows = agent_statement(scope, monkeypatch, 75)
    loan = [row for row in rows if row["amount"] == -150000]
    assert len(loan) == 1
    assert "借款" in loan[0]["bank_summary"] and "借款" in loan[0]["bank_purpose"]
    with Session(scope.engine) as db:
        line = db.exec(select(BankLine).where(BankLine.entry_id.is_not(None),
                       BankLine.amount == Decimal("-150000"))).one()
        assert "借款" in line.bank_summary and "借款" in line.bank_purpose
        entry = db.get(SampleCashEntry, line.entry_id)
        assert entry.summary == line.bank_summary and entry.purpose == line.bank_purpose


def test_matching_and_isolation(scope, monkeypatch):
    run = asyncio.run
    identity = UUID(run(svc.stage(scope, schema.Upload(content_base64=workbook())))["id"])
    with pytest.raises(AppException):
        run(svc.preview(SimpleNamespace(user_id=uuid4()), identity, None))
    with Session(scope.engine) as db:
        from datetime import date
        account = SampleAccount(org_id=scope.org, account_name="现有", account_type_code="bank", opening_on=date(2026, 1, 1))
        entry = SampleCashEntry(org_id=scope.org, account_id=account.id, occurred_on=date(2026, 4, 2),
            direction_code="expense", category_code="reimbursement", amount=Decimal("10"))
        aid, eid = account.id, entry.id
        db.add_all([account, entry])
        db.commit()
    d = run(svc.preview(scope, identity, aid))
    assert d["items"][0]["candidates"][0]["id"] == str(eid)
    body = confirm(d)
    body.choices[0].match = uuid4()
    with pytest.raises(AppException):
        run(svc.apply(scope, identity, body))
    body.choices[0].match = eid
    monkeypatch.setattr(svc, "is_model_request", lambda: True)
    with pytest.raises(AppException):
        run(svc.apply(scope, identity, body))
    monkeypatch.setattr(svc, "is_model_request", lambda: False)
    result = run(svc.apply(scope, identity, body))
    assert result["matched"] == result["created"] == 1


def test_overlapping_batch_and_rollback(scope, monkeypatch):
    run = asyncio.run

    def new_batch(extra):
        payload = schema.Upload(content_base64=workbook(extra=extra))
        identity = UUID(run(svc.stage(scope, payload))["id"])
        return identity, run(svc.preview(scope, identity, None))

    identity, first = new_batch(False)
    assert first["income"] == "2000.01" and first["expense"] == "10.00"
    with monkeypatch.context() as patch:
        patch.setattr(svc.repository, "save_checkpoint", AsyncMock(side_effect=RuntimeError("中断")))
        with pytest.raises(RuntimeError):
            run(svc.apply(scope, identity, confirm(first)))
    with Session(scope.engine) as db:
        assert db.exec(select(SampleCashEntry)).all() == []
        assert db.exec(select(BankBinding)).all() == []
    second, stale = new_batch(True)
    run(svc.apply(scope, identity, confirm(first)))
    with pytest.raises(AppException):
        run(svc.apply(scope, second, confirm(stale)))
    info = run(svc.preview(scope, second, None))
    result = run(svc.apply(scope, second, confirm(info)))
    assert result["created"] == 1 and result["skipped"] == 2
    third, draft = new_batch(False)
    run(svc.discard(scope, third, draft["revision"]))
    assert not run(svc.pending(scope))


def test_knowledge_bank_validation_feedback(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.auth.dependencies import get_current_user
    from app.core.exceptions import register_exception_handlers
    from app.framework.router import framework_router
    from app.integrations import harness_api, harness_api_policy, harness_http_catalog
    from app.modules.mini.api import business_user

    app = FastAPI()
    register_exception_handlers(app)
    app.include_router(framework_router)
    path = "/api/mini/bank-drafts/from-knowledge"
    operation = harness_api_policy.http_registry(app.routes).operations["POST", path]
    monkeypatch.setattr(harness_http_catalog, "static_operations",
                        lambda *_: [harness_http_catalog.operation_document(operation)])
    user = SimpleNamespace(user_id=uuid4(), tenant_id=uuid4(), org_id=uuid4(),
        permissions=["mini:access", svc.archives.PERMISSION,
        "knowledge:authorization:manage"], enabled_plugin_keys=["mini", "knowledge"])
    app.dependency_overrides[get_current_user] = lambda: user
    app.dependency_overrides[business_user] = lambda: user
    monkeypatch.setattr(harness_api, "consume_grant", AsyncMock())
    monkeypatch.setattr(svc.scoped_service, "new_org", AsyncMock(return_value=uuid4()))
    raw = base64.b64decode(workbook(("G3", "private-account")))
    read = AsyncMock(return_value=("private.xlsx", raw))
    monkeypatch.setattr(svc.archives, "workbook", read)
    request = {"method": "POST", "path": path, "write_approval": "test-token",
               "body": {"version_id": str(uuid4()), "request_no": str(uuid4())}}
    with TestClient(app) as client:
        response = client.post("/api/harness/api", json=request)
        assert response.status_code == 422 and "private" not in response.text
        assert response.json()["data"]["data"] == {
            "reason": "amount_format", "message": "第 3 行金额格式错误", "row_no": 3}
        read.side_effect = AppException("private-account", 422)
        response = client.post("/api/harness/api", json=request)
        assert response.json()["data"] == {"status": 422, "ok": False}
        request["body"]["version_id"] = "private-account"
        assert client.post("/api/harness/api", json=request).json()["data"] == {"status": 422, "ok": False}


def test_approved_upload_only_with_current_snapshot_and_permission(monkeypatch):
    from urllib.parse import urlencode
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.auth.dependencies import get_current_user
    from app.framework.router import framework_router
    from app.integrations import harness_api_policy, harness_http_catalog
    from app.integrations.erp_discovery.catalog import upload_parameters

    app = FastAPI()
    app.include_router(framework_router)
    path = "/api/mini/bank-drafts"
    registry = harness_api_policy.http_registry(app.routes)
    assert registry.operations["GET", "/api/mini/bank-knowledge"].mode == "read"
    from_library = registry.operations["POST", path + "/from-knowledge"]
    assert from_library.mode == "write" and "mini:bank:archive" in str(from_library.permissions)
    assert ("POST", "/api/mini/bank-knowledge") not in registry.operations
    assert ("POST", "/api/mini/bank-archives/{entry_id}/knowledge") not in registry.operations
    entry = registry.operations["POST", path]
    doc = harness_http_catalog.operation_document(entry)
    assert upload_parameters(doc)["body"]["properties"].keys() == {"org_id"}
    assert doc["upload"]["receipt_path"] == path + "/receipt"
    assert doc["upload"]["with_metadata"]
    assert ("GET", "/api/mini/bank-archives/{entry_id}/download") not in registry.operations
    verify = registry.operations["GET", "/api/mini/bank-archives/{entry_id}/verify"]
    assert verify.mode == "read" and "mini:bank:archive" in str(verify.permissions)
    entries = [doc, harness_http_catalog.operation_document(registry.operations["POST", "/api/mini/cash-entries"])]
    monkeypatch.setattr(harness_http_catalog, "static_operations", lambda *_: entries)
    user = SimpleNamespace(permissions=["mini:access"], enabled_plugin_keys=["mini"])
    app.dependency_overrides[get_current_user] = lambda: user
    with TestClient(app) as client:
        def policy(target):
            return client.post("/api/harness/api", json={
                "method": "GET", "path": "/api/harness/upload-policy?" + urlencode({"path": target})})

        data = policy(path).json()["data"]["data"]
        assert data["max_bytes"] == 2097152 and set(data["types"]) == {"xlsx"}
        assert data["path"] == path and data["body_fields"] == ["org_id"]
        assert policy("/api/mini/cash-entries").status_code == 404
        assert policy("https://invalid.test/api/upload").status_code == 400
        assert policy("/api/mini/../bank-drafts").status_code == 400
        user.permissions = []
        assert policy(path).status_code == 404
        user.permissions = ["mini:access"]
        user.enabled_plugin_keys = []
        assert policy(path).status_code == 404
        user.enabled_plugin_keys = ["mini"]
        entries.clear()
        assert policy(path).status_code == 404


def test_payroll_bank_allocation(scope, monkeypatch):
    from datetime import date
    from app.modules.mini import payroll_settlement_service as pay
    from app.modules.mini.api import AllocationBody
    from app.modules.mini.models import SamplePayslip, SamplePayroll, PayrollAllocation
    monkeypatch.setattr(pay, "get_session_context", svc.get_session_context)
    monkeypatch.setattr(pay.repo, "lock_org", AsyncMock())
    monkeypatch.setattr(pay.repository, "names_by_employee", AsyncMock(return_value={}))
    monkeypatch.setattr(pay.repository, "bank_masks", AsyncMock(return_value={}))
    ids = [uuid4(), uuid4()]
    with Session(scope.engine) as db:
        for i, identity in enumerate(ids):
            db.add(SamplePayroll(id=identity, org_id=scope.org, status_code="closed",
                                 period_month=date(2026, 3+i, 1)))
            for _ in range(2):
                db.add(SamplePayslip(org_id=scope.org, payroll_id=identity, employee_id=uuid4(),
                    net_amount=Decimal("2"), pension_employee_amount=Decimal("1"),
                    medical_employer_amount=Decimal("2"), housing_employee_amount=Decimal("1"),
                    housing_employer_amount=Decimal("1"), tax_amount=Decimal("0.50")))
        db.commit()

    async def exercise():
        assert not (await pay.reconcile(scope, ids[0]))["entries"]
        draft = await svc.stage(scope, schema.Upload(content_base64=workbook(), request_no=uuid4()))
        identity = UUID(draft["id"])
        await svc.apply(scope, identity, confirm(await svc.preview(scope, identity, None)))
        view = await pay.reconcile(scope, ids[0])
        assert [r["expected"] for r in view["rows"]] == [4, 6, 4, 1]
        entry, = view["entries"]
        assert entry["available"] == 10
        body = AllocationBody(kind_key="social", cash_entry_id=entry["cash_entry_id"],
                              amount=6, remaining=6, available=10, confirmed=True)
        with pytest.raises(AppException):
            await pay.reconcile(scope, ids[0], body=body.model_copy(update={"payslip_id": view["people"][0]["payslip_id"]}))
        await pay.reconcile(scope, ids[0], body=body)
        with pytest.raises(AppException):
            await pay.reconcile(scope, ids[0], body=body)
        second = await pay.reconcile(scope, ids[1])
        assert second["entries"][0]["available"] == 4
        assert second["rows"][1]["actual"] == 0
        body.kind_key = "salary"
        body.payslip_id = second["people"][0]["payslip_id"]
        body.remaining = body.amount = Decimal("2")
        body.available = Decimal("4")
        await pay.reconcile(scope, ids[1], body=body)
        body.payslip_id = None
        body.available = Decimal("2")
        await pay.reconcile(scope, ids[1], body=body)
        full = await pay.reconcile(scope, ids[1])
        assert not full["entries"] and all(r["remaining"] == 0 for r in full["people"])
        with pytest.raises(AppException):
            await pay.reconcile(scope, ids[0], undo=full["history"][0]["id"])
        await pay.reconcile(scope, ids[1], undo=full["history"][0]["id"])
        assert (await pay.reconcile(scope, ids[0]))["entries"][0]["available"] == 2
    asyncio.run(exercise())
    with Session(scope.engine) as db:
        assert len(db.exec(select(SampleCashEntry)).all()) == 2
        assert len(db.exec(select(SampleAccountBalance)).all()) == 1
        rows = db.exec(select(PayrollAllocation).where(PayrollAllocation.deleted_at.is_(None))).all()
        assert {r.kind_key: r.amount for r in rows} == {"social": 6, "salary": 2}
        assert all((r.payslip_id is None) == (r.kind_key == "social") for r in rows)


def test_contribution_edit_and_reconciliation(scope, monkeypatch):
    from datetime import date
    from app.modules.mini import payroll_settlement_service as pay, service, social_service
    from app.modules.mini.api import PayslipBody, AllocationBody
    from app.modules.mini.models import SamplePayslip, SamplePayroll
    for module in (pay, service):
        monkeypatch.setattr(module, "get_session_context", svc.get_session_context)
    monkeypatch.setattr(pay.repo, "lock_org", AsyncMock())
    person, payroll, slip = uuid4(), uuid4(), uuid4()
    for key, value in dict(names_by_employee={person: {"hire_date": "2026-01-01"}},
                           bank_masks={}, get_setting=SimpleNamespace(tax_threshold=Decimal("5000")),
                           list_brackets=[], prior_tax=(0, 0, 0)).items():
        monkeypatch.setattr(pay.repository, key, AsyncMock(return_value=value))
    with Session(scope.engine) as db:
        db.add(SamplePayroll(id=payroll, org_id=scope.org, status_code="draft", period_month=date(2026, 4, 1)))
        db.add(SamplePayslip(id=slip, org_id=scope.org, payroll_id=payroll, employee_id=person,
                             task_name="保留", base_amount=Decimal("1000")))
        db.commit()

    async def exercise():
        values = dict.fromkeys(social_service.AMOUNTS, 0)
        values.update(medical_employee_amount=50, medical_employer_amount=120, reason="基数调整")
        payload = PayslipBody(contributions=values).model_dump(exclude_unset=True)
        await service.update_line(scope.org, scope.user_id, slip, payload)
        view = await pay.reconcile(scope, payroll)
        assert view["cost"] == 1120 and view["people"][0]["expected"] == 950
        assert view["rows"][1]["expected"] == 170
        with pytest.raises(AppException):
            await pay.reconcile(scope, payroll, body=AllocationBody(
                confirmed=True, cash_entry_id=uuid4(), amount=1, remaining=170, available=1, kind_key="social"))
        await service.close_payroll(scope.org, scope.user_id, "2026-04")
        with pytest.raises(AppException):
            await service.update_line(scope.org, scope.user_id, slip, payload)
        with Session(scope.engine) as db:
            saved = db.get(SamplePayslip, slip)
            assert saved.task_name == "保留" and saved.contribution_reason == "基数调整"
        view = await pay.reconcile(scope, payroll)
        assert view["rows"][0]["remaining"] == 950
        assert view["rows"][1]["remaining"] == 170
    asyncio.run(exercise())


def test_reimbursement_payment_then_combined_statement(scope, monkeypatch):
    from datetime import date
    from app.modules.mini import reimbursement_settlement_service as match, service
    from app.modules.mini.api import ReimbursementMatch
    from app.modules.mini.models import SampleReimbursement
    for module in (service, match):
        monkeypatch.setattr(module, "get_session_context", svc.get_session_context)
    monkeypatch.setattr(match.finance, "lock_org", AsyncMock())
    monkeypatch.setattr(match.repository, "bank_masks", AsyncMock(return_value={}))
    employee = uuid4()
    first, second, foreign, unapproved = [uuid4() for _ in range(4)]
    with Session(scope.engine) as db:
        for identity in [first, second, foreign, unapproved]:
            db.add(SampleReimbursement(id=identity, employee_id=uuid4() if identity == foreign else employee,
                org_id=scope.org, amount=Decimal("4") if identity == first else Decimal("6"),
                subject="交通", occurred_on=date(2026, 3, 20), status_code="submitted"))
        db.commit()

    async def exercise():
        pay_day = date(2026, 3, 31)
        async def action(identity, key):
            return await service.reimbursement_action(scope.org, scope.user_id, identity, key, None, pay_day, "已转")
        with pytest.raises(AppException):
            await action(first, "pay")
        for identity in [first, second, foreign]:
            await action(identity, "approve")
        paid = await action(first, "pay")
        assert paid["status_code"] == "paid" and paid["paid_on"] == pay_day.isoformat()
        with pytest.raises(AppException):
            await action(first, "pay")
        with Session(scope.engine) as db:
            assert not db.exec(select(SampleCashEntry)).all()
        async with svc.get_session_context() as db:
            summary = await match.repository.reimbursement_totals(db, [scope.org], pay_day)
            assert summary == dict(pending=6, unpaid=12, unmatched=4, paid=4)
            count, claims = await match.repository.page_reimbursements(db, [scope.org], page=1, page_size=20, is_unmatched=True)
            assert count == 1 and claims[0].id == first
        draft = await svc.stage(scope, schema.Upload(content_base64=workbook(), request_no=uuid4()))
        identity = UUID(draft["id"])
        await svc.apply(scope, identity, confirm(await svc.preview(scope, identity, None)))
        options = await match.settle(scope, first)
        assert {c["id"] for c in options["claims"]} == {first, second}
        entry, = options["entries"]
        for invalid in [[], [foreign], [unapproved], [first]]:
            with pytest.raises(AppException):
                await match.settle(scope, first, ReimbursementMatch(cash_entry_id=entry["id"], other_ids=invalid, confirmed=True))
        body = ReimbursementMatch(cash_entry_id=entry["id"], other_ids=[second], confirmed=True)
        await match.settle(scope, first, body)
        with pytest.raises(AppException):
            await match.settle(scope, first, body)
        assert (await match.settle(scope, first))["linked"]["id"] == entry["id"]
        async with svc.get_session_context() as db:
            assert not await match.finance.bank_expenses(db, scope.org)
            summary = await match.repository.reimbursement_totals(db, [scope.org], date(2026, 4, 30))
            assert summary == dict(pending=6, unpaid=6, unmatched=0, paid=6)
        with Session(scope.engine) as db:
            a, b = (db.get(SampleReimbursement, i) for i in [first, second])
            assert a.paid_on == pay_day and a.payment_note == "已转"
            assert b.paid_on == date(2026, 4, 2) and b.status_code == "paid"
            assert a.cash_entry_id == b.cash_entry_id == entry["id"]
            assert len(db.exec(select(SampleCashEntry)).all()) == 2
    asyncio.run(exercise())


def test_purpose_history_and_bulk_edit(scope, monkeypatch):
    from app.modules.mini import cash_purpose_service as purposes, social_repository, service
    for module in (purposes, service):
        monkeypatch.setattr(module, "get_session_context", svc.get_session_context)
    monkeypatch.setattr(social_repository, "lock_org", AsyncMock())

    async def exercise():
        async def upload():
            data = await svc.stage(scope, schema.Upload(content_base64=workbook(), request_no=uuid4()))
            return UUID(data["id"])
        identity = await upload()
        before = await svc.preview(scope, identity, None)
        incoming = next(e for e in before["items"] if Decimal(e["amount"]) > 0)
        await svc.revise(scope, identity, schema.Revision(revision=1, changes=[dict(
            row_no=incoming["row_no"], category_code=incoming["category_code"], purpose="项目收款")]))
        preview = await svc.preview(scope, identity, None)
        await svc.apply(scope, identity, confirm(preview))
        ledger = await service.cash_ledger(scope.org)
        assert {e["purpose_label"] for e in ledger["entries"]} == {"项目收款", "待指定用途"}
        ids = [UUID(r["id"]) for r in ledger["entries"]]
        async def change(keys, text):
            return await purposes.update(scope, schema.PurposeUpdate(entry_ids=keys, purpose=text))
        with pytest.raises(AppException):
            await change([*ids, uuid4()], "无效")
        assert (await change(ids, "  测试用途 "))["count"] == 2
        updated = await service.cash_ledger(scope.org)
        assert updated["purpose_options"] == ["测试用途"]
        assert updated["accounts"] == ledger["accounts"]
        assert updated["month_net"] == ledger["month_net"]
        again = await upload()
        repeated = await svc.preview(scope, again, None)
        assert next(r for r in repeated["items"] if r["row_no"] == incoming["row_no"])["purpose"] == "测试用途"
        assert all("purpose" not in r and not r["needs_purpose"] for r in (await svc.review(scope, again, 1))["items"])
        await change(ids, None)
        assert all(e["needs_purpose"] and e["purpose_label"] == "待指定用途" for e in (await service.cash_ledger(scope.org))["entries"])
        with Session(scope.engine) as db:
            from app.modules.mini.models import SampleReimbursement
            expense = db.exec(select(SampleCashEntry).where(SampleCashEntry.direction_code == "expense")).one()
            db.add(SampleReimbursement(id=uuid4(), employee_id=uuid4(), org_id=scope.org,
                amount=expense.amount, subject="交通", occurred_on=expense.occurred_on,
                status_code="paid", paid_on=expense.occurred_on, cash_entry_id=expense.id))
            db.commit()
        with pytest.raises(AppException):
            await change(ids, "其他")
        result = await service.cash_ledger(scope.org)
        assert {r["purpose_label"] for r in result["entries"]} == {"员工报销", "待指定用途"}
        assert result["purpose_options"] == []

    asyncio.run(exercise())


def test_purpose_ambiguous_history_and_match_priority(monkeypatch):
    from app.modules.mini import cash_purpose_service as purposes
    first, second = uuid4(), uuid4()
    rows = [{"purpose_match_hash": "key"}]
    monkeypatch.setattr(purposes.repo, "purpose_history", AsyncMock(return_value=[
        ("key", first, "项目回款"), ("key", second, "退款")]))
    monkeypatch.setattr(purposes.repo, "linked_purposes", AsyncMock(return_value=([], [], [])))
    asyncio.run(purposes.history(None, uuid4(), rows))
    assert "purpose" not in rows[0]
    row = SimpleNamespace(id=first, purpose="旧用途", source_type_code=None, amount=Decimal("30"))
    assert purposes.display(row, {first: {"工资": Decimal("30")}}) == ("工资", True)
    assert purposes.display(row, {first: {"社保": Decimal("10")}}) == ("社保 / 部分未分配", True)
    assert purposes.display(row, {}) == ("旧用途", False)


@pytest.mark.parametrize("label", ["未分类", "其他", "其他收入", "其他支出", "待指定用途", " "])
def test_placeholder_is_not_a_purpose(label):
    from app.modules.mini import cash_purpose_service as purposes
    assert purposes.clean(label) is None
    row = SimpleNamespace(id=uuid4(), purpose=label, source_type_code=None)
    assert purposes.display(row, {}) == ("待指定用途", False)


def test_bank_details_and_duplicate(scope, monkeypatch):
    from app.modules.mini import service
    from app.framework import harness_context
    monkeypatch.setattr(service, "get_session_context", svc.get_session_context)
    run = asyncio.run

    def upload():
        content = workbook(("J4", "借款"))
        did = UUID(run(svc.stage(scope, schema.Upload(content_base64=content)))["id"])
        return did, run(svc.preview(scope, did, None))

    did, draft = upload()
    row = draft["items"][0]
    assert row["bank_summary"] == "报销" and row["bank_purpose"] == row["purpose"] == "借款"
    assert "借款" not in str(run(svc.review(scope, did, 1)))
    run(svc.apply(scope, did, confirm(draft)))
    with Session(scope.engine) as db:
        line = db.exec(select(BankLine).where(BankLine.row_no == 4)).one()
        original = db.get(SampleCashEntry, line.entry_id)
        original.purpose = "人工确认"
        db.commit()
    did, repeated = upload()
    assert all(r["duplicate"] for r in repeated["items"])
    result = run(svc.apply(scope, did, confirm(repeated)))
    assert result["skipped"] == 2 and result["created"] == 0
    entries = run(service.cash_ledger(scope.org))["entries"]
    assert len(entries) == 2
    assert entries[0]["bank"]["bank_purpose"] == "借款" and entries[0]["summary"] == "报销"
    assert entries[0]["purpose_label"] == "人工确认"
    monkeypatch.setattr(harness_context, "is_model_request", lambda: True)
    assert all("bank" not in r and "summary" not in r and "purpose" not in r
               for r in run(service.cash_ledger(scope.org))["entries"])


def test_bank_extra_masks_identifiers():
    row = bank_parser.parse(workbook(("M3", "凭证 测试 1234567890 3333333 13812345678")), uuid4())[2][-1]
    assert row["bank_extra_masked"] == "凭证 *** *** *** ***"


def test_archive_access_and_integrity(scope, monkeypatch):
    run = asyncio.run
    archive = svc.archives
    monkeypatch.setattr(archive, "get_session_context", svc.get_session_context)
    orgs = AsyncMock(return_value=[{"id": scope.org}])
    monkeypatch.setattr(archive.access_repository, "organizations", orgs)
    scope.user = SimpleNamespace(permissions=["mini:access"], permission_scopes={archive.PERMISSION: "organization"})
    file = schema.Upload(content_base64=workbook(), file_name="银行记录.xlsx")
    draft = UUID(run(svc.stage(scope, file))["id"])
    with Session(scope.engine) as db:
        row = db.get(BankDraft, draft)
        assert row.file_id
        stored = scope.objects[row.file_id]
        row.org_id = uuid4()
        with pytest.raises(AppException, match="绑定"):
            run(archive.unpack(db, row))
    run(svc.apply(scope, draft, confirm(run(svc.preview(scope, draft, None)))))
    with Session(scope.engine) as db:
        line = db.exec(select(BankLine).where(BankLine.row_no == 4)).one()
        entry_id = line.entry_id
    with pytest.raises(AppException, match="无权"):
        run(archive.read(scope, entry_id, verify=False))
    scope.user.permissions.append(archive.PERMISSION)
    orgs.return_value = []
    with pytest.raises(AppException, match="无权"):
        run(archive.read(scope, entry_id, verify=True))
    orgs.return_value = [{"id": scope.org}]
    assert run(archive.read(scope, entry_id, verify=False)) == (file.file_name, base64.b64decode(file.content_base64))
    monkeypatch.setattr(archive, "is_model_request", lambda: True)
    with pytest.raises(AppException, match="下载"):
        run(archive.read(scope, entry_id, verify=False))
    result = run(archive.read(scope, entry_id, verify=True))
    assert result["verified"] and result["row_no"] == 4 and result["amount"] == "10.00"
    assert set(result) == {"verified", "row_no", "occurred_on", "direction_code", "amount", "balance", "hint"}


def test_discard_removes_file(scope):
    draft = UUID(asyncio.run(svc.stage(scope, schema.Upload(content_base64=workbook())))["id"])
    asyncio.run(svc.discard(scope, draft, 1))
    assert not scope.objects
    with Session(scope.engine) as db:
        assert db.get(BankDraft, draft).file_id is None


def test_project_cash_flow_and_reversal(scope, monkeypatch):
    from app.modules.mini import project_settlement_service as match, service, social_repository
    from app.modules.mini.models import SampleProject, SampleContract, SampleProjectCost, SampleReceipt
    run = asyncio.run
    monkeypatch.setattr(match, "get_session_context", svc.get_session_context)
    monkeypatch.setattr(service, "get_session_context", svc.get_session_context)
    monkeypatch.setattr(service.repository, "labor_cost_by_project", AsyncMock(return_value={}))
    monkeypatch.setattr(social_repository, "lock_org", AsyncMock())
    access = AsyncMock(side_effect=AppException("无权", 403))
    monkeypatch.setattr(match.scoped_service, "require_project_finance", access)
    draft = UUID(run(svc.stage(scope, schema.Upload(content_base64=workbook())))["id"])
    run(svc.apply(scope, draft, confirm(run(svc.preview(scope, draft, None)))))
    with Session(scope.engine) as db:
        expense, income = db.exec(select(SampleCashEntry).order_by(SampleCashEntry.occurred_on)).all()
        project = SampleProject(org_id=scope.org, project_name="试点", project_no="P1", status_code="active")
        contract = SampleContract(org_id=scope.org, project_id=project.id, contract_no="C01",
                                  total_amount=Decimal("2500"), currency_code="CNY")
        foreign = SampleContract(org_id=scope.org, project_id=project.id, contract_no="USD",
                                 total_amount=Decimal("5000"), currency_code="USD")
        cost = SampleProjectCost(org_id=scope.org, project_id=project.id, occurred_on=expense.occurred_on,
                                 amount=expense.amount, cost_name="交通")
        ids = project.id, contract.id, cost.id, expense.id, income.id
        db.add_all([project, contract, foreign, cost])
        db.commit()
    pid, cid, cost_id, eid, iid = ids

    def submit(identity, target, **kwargs):
        return run(match.reconcile(scope, identity, body=schema.ProjectMatch(
            confirmed=True, target_id=target, **kwargs)))["link_id"]

    with pytest.raises(AppException, match="无权"):
        submit(iid, cid)
    access.side_effect = None
    assert [r["id"] for r in run(match.reconcile(scope, iid))["targets"]] == [cid]
    with pytest.raises(AppException):
        submit(iid, uuid4())
    receipt_link = submit(iid, cid)
    with pytest.raises(AppException, match="已关联"):
        submit(iid, cid)
    with pytest.raises(AppException, match="同日同额"):
        submit(eid, pid, cost_name="重复")
    cost_link = submit(eid, pid, existing_id=cost_id)
    assert run(match.reconcile(scope, iid))["record_name"] == "C01"
    assert run(match.reconcile(scope, eid))["record_name"] == "交通"
    with pytest.raises(AppException, match="同日同额"):
        run(service.add_project_cost(scope.org, scope.user_id, pid, dict(
            cost_name="已确认费用", amount=10, occurred_on="2026-04-02")))
    detail = run(service.project_detail(scope.org, pid))
    assert detail["received_cny"] == 2000.01 and detail["receivable_cny"] == 499.99
    assert detail["direct_cost"] == 10 and detail["costs"][0]["is_bank_matched"]
    assert detail["bank_received_cny"] == "2000.01" and detail["bank_direct_cost"] == "10.00"
    with monkeypatch.context() as patch:
        patch.setattr(match.scoped_service, "project_detail", AsyncMock(return_value=detail))
        summary = run(match.finance_summary(scope, pid))
        assert summary["bank_received_cny"] == "2000.01"
        assert "contracts" not in summary and "costs" not in summary and "project_name" not in summary
    ledger = run(service.cash_ledger(scope.org))
    assert len(ledger["entries"]) == 2
    assert {r["purpose_label"] for r in ledger["entries"]} == {"项目回款", "项目直接成本"}
    with Session(scope.engine) as db:
        async def execute(stmt):
            return db.exec(stmt)
        assert not run(social_repository.bank_expenses(SimpleNamespace(exec=execute), scope.org))
    with pytest.raises(AppException):
        run(match.reconcile(scope, iid, undo=uuid4()))
    run(match.reconcile(scope, iid, undo=receipt_link))
    run(match.reconcile(scope, eid, undo=cost_link))
    with Session(scope.engine) as db:
        assert db.exec(select(SampleReceipt)).one().deleted_at
        assert db.get(SampleProjectCost, cost_id).deleted_at is None
        assert len(db.exec(select(SampleCashEntry)).all()) == 2
    assert run(service.project_detail(scope.org, pid))["received_cny"] == 0
    with Session(scope.engine) as db:
        existing = db.get(SampleProjectCost, cost_id)
        existing.amount = Decimal("9.99")
        db.commit()
    generated = submit(eid, pid, cost_name="外包费")
    assert run(service.project_detail(scope.org, pid))["direct_cost"] == 19.99
    run(match.reconcile(scope, eid, undo=generated))
    assert run(service.project_detail(scope.org, pid))["direct_cost"] == 9.99
    with Session(scope.engine) as db:
        db.add(SampleReceipt(org_id=scope.org, contract_id=cid, amount=Decimal("520.00")))
        db.commit()
    with pytest.raises(AppException, match="超过合同应收"):
        submit(iid, cid)
    monkeypatch.setattr(match, "is_model_request", lambda: True)
    with pytest.raises(AppException, match="收支流水页面"):
        submit(iid, cid)


def test_finance_base_exclusive_access(scope, monkeypatch):
    from app.modules.knowledge import business_scope
    from app.modules.knowledge.models import KbKnowledgeBase as Base
    from sqlalchemy import literal
    from app.modules.mini.knowledge_bindings import FINANCE_OWNER
    # 隔离项目库成员表，保留财务库真实提供器和独占检查。
    finance = business_scope.providers("BASE_READERS")[FINANCE_OWNER]
    monkeypatch.setattr(business_scope, "providers", lambda operation: {FINANCE_OWNER: finance})
    table = Table(Base.__tablename__, MetaData(), *(Column(c.name, c.type) for c in Base.__table__.columns
                  if c.name in {"id", "org_id", "owner_key", "owner_entity_id", "is_active", "deleted_at"}))
    table.create(scope.engine)
    identity = uuid4()
    keys = ["mini:access", "mini:bank:archive"]
    actor = SimpleNamespace(user_id=scope.user_id, org_id=scope.org, enabled_plugin_keys=["mini", "knowledge"],
                            permissions=keys, permission_scopes={key: "organization" for key in keys})
    with Session(scope.engine) as db:
        db.execute(table.insert().values(id=identity, org_id=scope.org, owner_key=FINANCE_OWNER,
                                         owner_entity_id=scope.org, is_active=True))
        def visible():
            return db.exec(select(literal(1)).where(business_scope.restrict_project(
                actor, identity, scope.org, "BASE_READERS", ordinary=True))).first()
        assert visible() == 1
        actor.org_id = uuid4()
        assert not visible()
        actor.org_id = scope.org
        actor.permissions = ["knowledge:authorization:manage", "mini:access"]
        assert not visible()
        actor.permissions = keys
        actor.enabled_plugin_keys = ["knowledge"]
        assert not visible()


def test_bank_knowledge_roundtrip(scope, monkeypatch):
    import hashlib
    from app.modules.knowledge import governance
    archive = svc.archives
    run = asyncio.run
    permission = "knowledge:authorization:manage"
    scope.user = SimpleNamespace(org_id=scope.org, user_id=scope.user_id, enabled_plugin_keys=["mini", "knowledge"],
        permissions=["mini:access", archive.PERMISSION, permission], permission_scopes={archive.PERMISSION:"organization"})
    monkeypatch.setattr(archive, "get_session_context", svc.get_session_context)
    monkeypatch.setattr(archive.access_repository, "organizations", AsyncMock(return_value=[scope.org]))
    base = SimpleNamespace(id=uuid4(), org_id=scope.org, is_active=True, owner_key="mini.finance", owner_entity_id=scope.org)
    monkeypatch.setattr(archive.libraries, "owner_base", AsyncMock(return_value=base))
    version_id = uuid4()
    submit = AsyncMock(return_value=version_id)
    monkeypatch.setattr(governance, "submit_owner_original", submit)
    data = workbook()
    draft = UUID(run(svc.stage(scope, schema.Upload(content_base64=data)))["id"])
    run(svc.apply(scope, draft, confirm(run(svc.preview(scope, draft, None)))))
    with Session(scope.engine) as db:
        entry = db.exec(select(BankLine)).first().entry_id
    assert run(archive.share(scope, entry)) == {"version_id": str(version_id), "existing": False}
    assert run(archive.share(scope, entry))["existing"]
    submit.assert_awaited_once()
    raw = submit.await_args.kwargs["content"]
    assert raw == base64.b64decode(data)
    version = SimpleNamespace(id=version_id, file_id=uuid4(), source_kind_key="file", is_business_generated=False,
        status_code="draft", publish_status_code="idle",
        document_name="bank.xlsx", file_hash_snapshot=hashlib.sha256(raw).hexdigest())
    monkeypatch.setattr(governance, "version_context", AsyncMock(return_value=(
        version, None, base, SimpleNamespace(is_active=True))))
    read = AsyncMock(return_value=(SimpleNamespace(extension="xlsx", original_file_name="bank.xlsx"), raw))
    monkeypatch.setattr(governance.access.file_service, "read_bound_for_ingest", read)
    source = schema.KnowledgeUpload(org_id=scope.org, version_id=version_id)
    other = UUID(run(svc.stage_workbook(scope, source))["id"])
    with Session(scope.engine) as db:
        saved = db.get(BankDraft, other)
        assert saved.knowledge_version_id == version_id
    result = run(svc.apply(scope, other, confirm(run(svc.preview(scope, other, None)))))
    assert result["skipped"] == 2 and len(scope.objects) == 1
    base.owner_key = "mini.project"
    with pytest.raises(AppException, match="本组织业务知识库"):
        run(svc.stage_workbook(scope, source))
    read.assert_awaited_once()
    scope.user.permissions.remove(archive.PERMISSION)
    with pytest.raises(AppException, match="权限"):
        run(svc.stage_workbook(scope, source))


def test_bank_real_local_file_service(monkeypatch, tmp_path):
    """只替换会话和存储根，使用实际 FileService 上传、绑定、读回与删除。"""
    from app.framework.files.storage import LocalStorage
    from app.modules.file import service as file_module

    local = LocalStorage()
    monkeypatch.setattr(local, "root", lambda: tmp_path)
    monkeypatch.setattr(file_module, "get_storage", lambda *args: local)
    files = file_module.FileService()
    monkeypatch.setattr(files, "cleanup_expired", AsyncMock())
    monkeypatch.setattr(svc.archives, "files", files)
    records = {}
    db = SimpleNamespace(add=lambda item: records.update({item.id: item}),
        get=AsyncMock(side_effect=lambda model, identity, **kw: records[identity]),
        exec=AsyncMock(return_value=SimpleNamespace(all=lambda: list(records.values()))),
        commit=AsyncMock(), refresh=AsyncMock(), delete=AsyncMock())

    @asynccontextmanager
    async def context():
        yield db

    monkeypatch.setattr(file_module, "get_session_context", context)
    user = SimpleNamespace(org_id=uuid4(), user_id=uuid4(), tenant_schema="t_test")
    draft = SimpleNamespace(id=uuid4(), org_id=user.org_id, created_by=user.user_id)
    payload = schema.Upload(content_base64=workbook(), file_name="测试.xlsx")
    asyncio.run(svc.archives.create(db, user, draft, payload))
    row = draft
    item = records[row.file_id]
    assert item.business_id == row.id and item.business_type_code == svc.archives.SCENE
    path = local.path(item.storage_key)
    assert path.suffix == ".xlsx" and path.read_bytes() == base64.b64decode(payload.content_base64)
    assert asyncio.run(svc.archives.unpack(db, row)) == (payload.file_name, path.read_bytes())
    path.write_bytes(b"x" * item.file_size)
    with pytest.raises(AppException, match="原件已变化"):
        asyncio.run(svc.archives.unpack(db, row))
    assert not asyncio.run(files.can_read(db, item, user))
    removed = asyncio.run(files.remove_bound_reference(db, row.file_id, **svc.archives.reference(row)))
    asyncio.run(svc.archives.cleanup(removed))
    assert not path.exists()
