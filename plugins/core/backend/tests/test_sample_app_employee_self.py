"""员工自助、本人鉴权、确认与幂等；禁止连接实际数据库/OSS。"""
import asyncio
from contextlib import asynccontextmanager
from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from uuid import uuid4
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.dialects.postgresql import dialect
from app.core.exceptions import AppException
from app.framework.db.models import utc_now
from app.modules.mini import employee_self_service as service
from app.modules.mini import employee_self_repository as repo
from app.modules.mini.employee_self_schemas import PrepareBody, InvoiceDescription
from app.modules.mini.employee_self_models import EmployeeUser, EmployeeExpenseRequest, EmployeeExpenseFile, EmployeeExpenseInvoice
from app.modules.mini.employee_self_manifest import manifest_hash


def run(coro):
    return asyncio.run(coro)


@pytest.fixture
def env(monkeypatch):
    user = SimpleNamespace(user_id=uuid4(), auth_user_id=uuid4(), tenant_id=uuid4(), tenant_schema="t_unit",
        permissions=[service.SELF_PERMISSION], enabled_plugin_keys=["mini"], org_ids=[], org_id=None)
    person = SimpleNamespace(id=uuid4(), org_id=uuid4(), personnel_type_code="internal", full_name="本人")
    binding = SimpleNamespace(employee_id=person.id, org_id=person.org_id)
    invoice = {"file_name": "invoice.pdf", "file_size": 100, "content_type": "application/pdf", "content_md5": "a"*24}
    expected = SimpleNamespace(**invoice, file_id=uuid4())
    row = SimpleNamespace(id=uuid4(), user_id=user.user_id, employee_id=person.id, org_id=person.org_id,
        request_key="stable-key", subject="出差", amount=Decimal("10.00"), occurred_on=utc_now().date(),
        expires_at=utc_now()+timedelta(hours=1), approved_at=None, reimbursement_id=None,
        invoice_manifest_hash=manifest_hash([invoice]), status_code="ready", source_code="agent", previous_request_id=None)
    session = SimpleNamespace(commit=AsyncMock(), flush=AsyncMock(), add=Mock())
    @asynccontextmanager
    async def context():
        yield session
    monkeypatch.setattr(service, "get_session_context", context)
    monkeypatch.setattr(service, "ensure_org_access", Mock())
    monkeypatch.setattr(repo, "current_binding", AsyncMock(return_value=[binding]))
    monkeypatch.setattr(repo, "active_employee", AsyncMock(return_value=person))
    monkeypatch.setattr(repo, "own_org_name", AsyncMock(return_value="本人企业"))
    monkeypatch.setattr(repo, "active_org_names", AsyncMock(return_value=[SimpleNamespace(id=person.org_id, org_name="本人企业")]))
    monkeypatch.setattr(repo, "own_request", AsyncMock(return_value=row))
    monkeypatch.setattr(repo, "request_by_key", AsyncMock(return_value=row))
    monkeypatch.setattr(repo, "request_files", AsyncMock(return_value=[SimpleNamespace(file_id=expected.file_id)]))
    monkeypatch.setattr(repo, "invoice_manifest", AsyncMock(return_value=[expected]))
    monkeypatch.setattr(repo, "next_request", AsyncMock(return_value=None))
    monkeypatch.setattr(repo, "own_result", AsyncMock(return_value=None))
    monkeypatch.setattr(service, "described_pending", AsyncMock(return_value=[{**invoice, "id": str(expected.file_id)}]))
    monkeypatch.setattr(service.files, "bind", AsyncMock())
    monkeypatch.setattr(service.repository, "add_reimbursement", AsyncMock(return_value=SimpleNamespace(id=uuid4(), amount=row.amount, status_code="submitted")))
    return SimpleNamespace(user=user, person=person, row=row, session=session, invoice=invoice, expected=expected)


def test_missing_subject_asks_without_db_write(env):
    result = run(service.prepare(env.user, PrepareBody(request_key="stable-key", subject="  ")))
    assert result["status"] == "needs_input" and result["missing_fields"] == ["subject"]
    repo.current_binding.assert_not_awaited()
    service.repository.add_reimbursement.assert_not_awaited()


@pytest.mark.parametrize("existing,adding,allowed", [(0, 50, True), (49, 1, True), (50, 1, False), (49, 2, False)])
def test_invoice_tickets_count_existing_attachments(env, monkeypatch, existing, adding, allowed):
    from app.modules.mini.employee_self_schemas import InvoiceDescription
    env.row.status_code = "preparing"
    declared = [SimpleNamespace(file_name=f"invoice-{i}.pdf", file_size=100, content_type="application/pdf",
                 content_md5=str(i).zfill(24), file_id=uuid4() if i < existing else None) for i in range(50)]
    repo.invoice_manifest.return_value = declared
    repo.request_files.return_value = [SimpleNamespace(file_id=item.file_id) for item in declared[:existing]]
    issue = AsyncMock(side_effect=lambda **_: {"id": str(uuid4())})
    monkeypatch.setattr(service.files, "create_upload_ticket", issue)
    invoices = [InvoiceDescription(**service.invoice_data(declared[(existing+i)%50])) for i in range(adding)]
    if allowed:
        assert len(run(service.upload_tickets(env.user, env.row.id, invoices))) == adding
        assert issue.await_count == adding
    else:
        with pytest.raises(AppException) as error:
            run(service.upload_tickets(env.user, env.row.id, invoices))
        assert error.value.status_code == 422
        issue.assert_not_awaited()


@pytest.mark.parametrize("bindings", [[], [object(), object()]])
def test_admin_has_no_self_identity_bypass(env, bindings):
    env.user.permissions += ["mini:access"]
    repo.current_binding.return_value = bindings
    with pytest.raises(AppException):
        run(service.identity(env.session, env.user))


def test_selected_user_and_org_are_never_input():
    from pydantic import ValidationError
    for field in ("user_id", "employee_id", "org_id", "tenant_schema", "confirmed", "source", "source_code", "status_code"):
        with pytest.raises(ValidationError):
            PrepareBody.model_validate({"request_key": "stable-key", field: str(uuid4())})


def test_unapproved_request_never_creates_reimbursement(env):
    assert run(service.submit(env.user, env.row.id))["status"] == "needs_confirmation"
    service.repository.add_reimbursement.assert_not_awaited()
    env.session.commit.assert_not_awaited()


def test_missing_and_other_user_requests_are_404(env):
    repo.own_request.return_value = None
    with pytest.raises(AppException) as error:
        run(service.detail(env.user, uuid4()))
    assert error.value.status_code == 404
    assert repo.own_request.await_args.args[1] == env.user.user_id


def test_changed_binding_invalidates_previous_confirmation(env):
    env.row.employee_id = uuid4()
    with pytest.raises(AppException):
        run(service.submit(env.user, env.row.id))
    service.repository.add_reimbursement.assert_not_awaited()


def test_expired_request_is_not_submitted(env):
    env.row.expires_at = utc_now()-timedelta(seconds=1)
    with pytest.raises(AppException) as error:
        run(service.submit(env.user, env.row.id))
    assert error.value.status_code == 410


def test_submit_locks_request_and_replays_exact_result(env):
    env.row.approved_at = utc_now()
    env.row.status_code = "approved"
    first = run(service.submit(env.user, env.row.id))
    assert first["replayed"] is False
    created = service.repository.add_reimbursement.return_value
    assert env.row.reimbursement_id == created.id
    repo.own_result.return_value = created
    env.row.expires_at = utc_now()-timedelta(days=1)
    second = run(service.submit(env.user, env.row.id))
    assert second["replayed"] is True and second["reimbursement_id"] == first["reimbursement_id"]
    service.repository.add_reimbursement.assert_awaited_once()
    service.files.bind.assert_awaited_once()
    env.session.commit.assert_awaited_once()


def test_attachment_binding_failure_prevents_commit(env):
    env.row.approved_at = utc_now()
    env.row.status_code = "approved"
    service.files.bind.side_effect = AppException("发票属于他人", status_code=422)
    with pytest.raises(AppException):
        run(service.submit(env.user, env.row.id))
    assert env.row.reimbursement_id is None
    env.session.commit.assert_not_awaited()


def test_invoice_manifest_is_checked_before_human_approval(env):
    repo.request_files.return_value = [SimpleNamespace(file_id=uuid4())]
    env.row.invoice_manifest_hash = manifest_hash([{"file_name": "a.pdf", "file_size": 1, "content_md5": "original"}])
    service.described_pending.return_value = [{"file_name": "b.pdf", "file_size": 1, "content_md5": "changed"}]
    with pytest.raises(AppException):
        run(service.approve(env.user, env.row.id))
    assert env.row.approved_at is None
    env.session.commit.assert_not_awaited()


def test_prepare_idempotency_rejects_different_amount(env):
    with pytest.raises(AppException):
        run(service.prepare(env.user, PrepareBody(request_key=env.row.request_key, subject=env.row.subject,
            amount="11", occurred_on=env.row.occurred_on, invoice_title="本人企业", files=[env.invoice])))
    env.session.commit.assert_not_awaited()


def test_invoice_title_selects_payer_org_not_roster_org(env):
    payer = uuid4()
    repo.active_org_names.return_value = [
        SimpleNamespace(id=env.person.org_id, org_name="示例任职公司"),
        SimpleNamespace(id=payer, org_name="示例费用(青岛)科技有限公司"),
    ]
    repo.request_by_key.return_value = None
    result = run(service.prepare(env.user, PrepareBody(
        request_key="payer-key", subject="加油", amount="10.00", occurred_on=env.row.occurred_on,
        invoice_title=" 示例费用（青岛）科技有限公司 ", files=[env.invoice])))
    created = next(call.args[0] for call in env.session.add.call_args_list if isinstance(call.args[0], EmployeeExpenseRequest))
    assert created.org_id == payer and created.employee_id == env.person.id
    assert result["org_id"] == str(payer) and result["status"] == "preparing"
    env.session.commit.assert_awaited_once()


def test_unknown_invoice_title_does_not_create_request(env):
    result = run(service.prepare(env.user, PrepareBody(
        request_key="missing-org", subject="加油", amount="10.00", occurred_on=env.row.occurred_on,
        invoice_title="没有这家公司", files=[env.invoice])))
    assert result["status"] == "needs_input" and result["missing_fields"] == ["invoice_title"]
    env.session.add.assert_not_called()
    env.session.commit.assert_not_awaited()


def test_manual_prepare_keeps_roster_org_without_invoice_title(env):
    repo.request_by_key.return_value = None
    result = run(service.prepare(env.user, PrepareBody(
        request_key="manual-key", subject="出差", amount="10.00", occurred_on=env.row.occurred_on,
        files=[env.invoice]), source="manual"))
    created = next(call.args[0] for call in env.session.add.call_args_list if isinstance(call.args[0], EmployeeExpenseRequest))
    assert created.org_id == env.person.org_id and result["status"] == "preparing"
    repo.active_org_names.assert_not_awaited()


def test_identical_prepare_retry_does_not_modify_frozen_request(env):
    result = run(service.prepare(env.user, PrepareBody(request_key=env.row.request_key, subject=env.row.subject,
                 amount=env.row.amount, occurred_on=env.row.occurred_on, invoice_title="本人企业", files=[env.invoice])))
    assert result["request_id"] == str(env.row.id) and result["request_status"] == "ready"
    env.session.add.assert_not_called()
    env.session.commit.assert_not_awaited()


def test_missing_invoice_manifest_cannot_create_mutable_request(env):
    result = run(service.prepare(env.user, PrepareBody(request_key="new-request", subject="出差",
                 amount="10.00", occurred_on="2026-10-26")))
    assert result["missing_fields"] == ["files"]
    repo.current_binding.assert_not_awaited()
    env.session.commit.assert_not_awaited()


@pytest.mark.parametrize("changed,value", [("file_name", "other.pdf"), ("file_size", 101),
    ("content_type", "image/png"), ("content_md5", "b"*24)])
def test_upload_ticket_rejects_any_change_to_declared_original(env, monkeypatch, changed, value):
    env.row.status_code = "preparing"
    issue = AsyncMock()
    monkeypatch.setattr(service.files, "create_upload_ticket", issue)
    invoice = InvoiceDescription(**{**env.invoice, changed: value})
    with pytest.raises(AppException) as error:
        run(service.upload_tickets(env.user, env.row.id, [invoice]))
    assert error.value.status_code == 409
    issue.assert_not_awaited()
    env.session.commit.assert_not_awaited()


@pytest.mark.parametrize("state", ["ready", "approved", "superseded", "submitted"])
def test_frozen_or_obsolete_requests_reject_upload_endpoints(env, monkeypatch, state):
    env.row.status_code = state
    issue, complete = AsyncMock(), AsyncMock()
    monkeypatch.setattr(service.files, "create_upload_ticket", issue)
    monkeypatch.setattr(service.files, "complete_upload", complete)
    with pytest.raises(AppException):
        run(service.upload_tickets(env.user, env.row.id, [InvoiceDescription(**env.invoice)]))
    with pytest.raises(AppException):
        run(service.complete_upload(env.user, env.row.id, uuid4()))
    issue.assert_not_awaited()
    complete.assert_not_awaited()
    env.session.commit.assert_not_awaited()


def test_last_declared_upload_freezes_request_and_completion_retry_is_read_only(env, monkeypatch):
    env.row.status_code = "preparing"
    link = SimpleNamespace(file_id=env.expected.file_id)
    repo.request_files.side_effect = [[], [link]]
    complete = AsyncMock()
    monkeypatch.setattr(service.files, "complete_upload", complete)
    result = run(service.complete_upload(env.user, env.row.id, env.expected.file_id))
    assert result["attached"] and env.row.status_code == "ready"
    env.session.commit.assert_awaited_once()
    repo.request_files.side_effect = None
    repo.request_files.return_value = [link]
    result = run(service.complete_upload(env.user, env.row.id, env.expected.file_id))
    assert result["reused"]
    complete.assert_awaited_once()
    env.session.commit.assert_awaited_once()


def test_unrelated_upload_ticket_cannot_be_completed_into_request(env, monkeypatch):
    env.row.status_code = "preparing"
    complete = AsyncMock()
    monkeypatch.setattr(service.files, "complete_upload", complete)
    with pytest.raises(AppException):
        run(service.complete_upload(env.user, env.row.id, uuid4()))
    complete.assert_not_awaited()


def test_uploaded_metadata_must_match_declaration_before_linking(env, monkeypatch):
    env.row.status_code = "preparing"
    repo.request_files.return_value = []
    monkeypatch.setattr(service.files, "complete_upload", AsyncMock())
    service.described_pending.return_value = [{**env.invoice, "file_size": 101}]
    with pytest.raises(AppException):
        run(service.complete_upload(env.user, env.row.id, env.expected.file_id))
    env.session.add.assert_not_called()
    env.session.commit.assert_not_awaited()


def test_prepare_new_version_invalidates_old_version_atomically(env):
    repo.request_by_key.return_value = None
    old_id = env.row.id
    result = run(service.prepare(env.user, PrepareBody(request_key="new-version-key", subject="新的事由",
        amount="20.00", occurred_on=env.row.occurred_on, invoice_title="本人企业", files=[env.invoice], previous_request_id=old_id)))
    assert env.row.status_code == "superseded"
    assert result["previous_request_id"] == str(old_id) and result["request_status"] == "preparing"
    created = next(call.args[0] for call in env.session.add.call_args_list if isinstance(call.args[0], EmployeeExpenseRequest))
    assert created.invoice_manifest_hash == manifest_hash([env.invoice]) and created.source_code == "agent"
    assert any(isinstance(call.args[0], EmployeeExpenseInvoice) for call in env.session.add.call_args_list)
    env.session.commit.assert_awaited_once()
    for operation in (service.approve, service.submit):
        with pytest.raises(AppException):
            run(operation(env.user, old_id))
    service.repository.add_reimbursement.assert_not_awaited()


def test_cannot_replace_submitted_or_different_source_request(env):
    repo.request_by_key.return_value = None
    body = PrepareBody(request_key="new-version-key", subject="事由", amount="20.00",
        occurred_on=env.row.occurred_on, invoice_title="本人企业", files=[env.invoice], previous_request_id=env.row.id)
    with pytest.raises(AppException):
        run(service.prepare(env.user, body, source="manual"))
    env.row.reimbursement_id = uuid4()
    with pytest.raises(AppException):
        run(service.prepare(env.user, body))
    assert env.row.status_code == "ready"
    env.session.commit.assert_not_awaited()


def test_revision_rejects_branching_from_an_already_replaced_request(env):
    repo.request_by_key.return_value = None
    repo.next_request.return_value = SimpleNamespace(id=uuid4())
    with pytest.raises(AppException):
        run(service.prepare(env.user, PrepareBody(request_key="new-version-key", subject="事由", amount="20.00",
            occurred_on=env.row.occurred_on, invoice_title="本人企业", files=[env.invoice], previous_request_id=env.row.id)))
    env.session.commit.assert_not_awaited()


def test_manual_return_to_edit_invalidates_old_confirmation(env):
    env.row.source_code = "manual"
    result = run(service.revise_manual(env.user, env.row.id))
    assert result["request_status"] == "superseded"
    with pytest.raises(AppException):
        run(service.approve(env.user, env.row.id))
    with pytest.raises(AppException):
        run(service.submit(env.user, env.row.id))
    service.files.bind.assert_not_awaited()


def test_agent_request_cannot_use_manual_edit_endpoint(env):
    with pytest.raises(AppException):
        run(service.revise_manual(env.user, env.row.id))
    env.session.commit.assert_not_awaited()


def test_submit_rechecks_original_manifest_after_human_approval(env):
    env.row.status_code, env.row.approved_at = "approved", utc_now()
    service.described_pending.return_value = [{**env.invoice, "file_name": "replacement.pdf"}]
    with pytest.raises(AppException):
        run(service.submit(env.user, env.row.id))
    service.repository.add_reimbursement.assert_not_awaited()
    env.session.commit.assert_not_awaited()


def test_models_have_comments_fks_and_bounded_names():
    for model in (EmployeeUser, EmployeeExpenseRequest, EmployeeExpenseFile, EmployeeExpenseInvoice):
        table = model.__table__
        assert table.comment and table.schema is None
        for column in table.columns:
            assert column.comment, column.name
            if column.name.endswith("_id"):
                assert column.foreign_keys
        for item in list(table.constraints)+list(table.indexes):
            assert item.name and len(item.name.encode()) <= 63
    assert next(iter(EmployeeExpenseFile.__table__.c.file_id.foreign_keys)).ondelete == "CASCADE"
    assert next(iter(EmployeeExpenseInvoice.__table__.c.file_id.foreign_keys)).ondelete == "SET NULL"
    for name in ("source_code", "status_code"):
        assert EmployeeExpenseRequest.__table__.c[name].server_default is None


def test_repository_uses_explicit_self_filter_and_row_lock():
    session = SimpleNamespace(exec=AsyncMock(return_value=SimpleNamespace(first=lambda: None)))
    user_id, request_id = uuid4(), uuid4()
    run(repo.own_request(session, user_id, request_id))
    statement = session.exec.await_args.args[0]
    sql = str(statement.compile(dialect=dialect()))
    assert "user_id =" in sql and "deleted_at IS NULL" in sql and "FOR UPDATE" in sql
    assert user_id in statement.compile().params.values()


def test_portal_history_lists_employee_requests_across_expense_orgs():
    session = SimpleNamespace(exec=AsyncMock(return_value=SimpleNamespace(all=lambda: [])))
    user_id, employee_id, org_id = uuid4(), uuid4(), uuid4()
    assert run(repo.own_recent_requests(session, user_id, employee_id, org_id)) == []
    statement = session.exec.await_args.args[0]
    compiled = statement.compile(dialect=dialect())
    sql = str(compiled)
    assert "user_id =" in sql and "employee_id =" in sql
    assert "deleted_at IS NULL" in sql and "reimbursement_id IS NULL" in sql and "LIMIT" in sql
    assert "expires_at >" in sql and "status_code IN" in sql
    assert compiled.params[next(key for key in compiled.params if key.startswith("status_code"))] == ["preparing", "ready", "approved"]
    assert all(value in compiled.params.values() for value in (user_id, employee_id, 50))
    assert org_id not in compiled.params.values()


def test_portal_history_uses_live_status_and_hides_unavailable_receipts(env, monkeypatch):
    active = SimpleNamespace(**vars(env.row))
    receipt = SimpleNamespace(**{**vars(env.row), "id": uuid4(), "status_code": "paid",
                                "amount": Decimal("99.00"), "subject": "正式报销内容"})
    query = AsyncMock(return_value=[active])
    monkeypatch.setattr(repo, "own_recent_requests", query)
    formal_query = AsyncMock(return_value=(1, [receipt]))
    monkeypatch.setattr(repo, "page_own_reimbursements", formal_query)
    data = run(service.recent_requests(env.user, page=1, page_size=20))
    assert {item["status"] for item in data["items"]} == {"awaiting_confirmation", "paid"}
    formal = next(item for item in data["items"] if item["reimbursement_id"])
    assert formal["request_id"] is None and formal["subject"] == "正式报销内容" and formal["amount"] == "99.00"
    formal_query.assert_awaited_once_with(env.session, env.person.id, page=1, page_size=20)
    assert data["total"] == 1 and data["page"] == 1 and data["page_size"] == 20
    assert data["employee_name"] == env.person.full_name
    assert query.await_args.args[1:] == (env.user.user_id, env.person.id, env.person.org_id)
    assert all("user_id" not in item and "attachments" not in item for item in data["items"])


def test_portal_history_keeps_drafts_only_on_first_page(env, monkeypatch):
    active = SimpleNamespace(**vars(env.row))
    receipt = SimpleNamespace(**{**vars(env.row), "id": uuid4(), "status_code": "paid",
                                "amount": Decimal("12.00"), "subject": "第二页正式单"})
    monkeypatch.setattr(repo, "own_recent_requests", AsyncMock(return_value=[active]))
    monkeypatch.setattr(repo, "page_own_reimbursements", AsyncMock(return_value=(25, [receipt])))
    page2 = run(service.recent_requests(env.user, page=2, page_size=20))
    assert all(item.get("reimbursement_id") for item in page2["items"])
    assert page2["total"] == 25 and page2["page"] == 2
    assert len(page2["drafts"]) == 1


def test_submitted_portal_detail_keeps_owned_invoice_metadata(env, monkeypatch):
    env.row.reimbursement_id = uuid4()
    repo.own_result.return_value = SimpleNamespace(**{**vars(env.row), "id": env.row.reimbursement_id,
        "status_code": "submitted", "subject": "正式单据的事由", "amount": Decimal("20.00")})
    file_id = uuid4()
    listing = AsyncMock(return_value=[SimpleNamespace(id=file_id, original_file_name="invoice.pdf",
                       file_size=1234, content_type="application/pdf")])
    monkeypatch.setattr(service.files, "list_for_business", listing)
    data = run(service.detail(env.user, env.row.id))
    assert data["employee_name"] == env.person.full_name
    assert data["attachments"] == [{"id": str(file_id), "file_name": "invoice.pdf",
                                    "file_size": 1234, "content_type": "application/pdf"}]
    assert listing.await_args.args[2] == [env.row.reimbursement_id]
    assert data["status"] == "submitted"
    assert data["subject"] == "正式单据的事由" and data["amount"] == "20.00"
    service.described_pending.assert_not_awaited()


def test_formal_history_and_detail_use_employee_not_creator():
    session = SimpleNamespace(exec=AsyncMock(return_value=SimpleNamespace(all=lambda: [], first=lambda: None)))
    employee_id, reimbursement_id = uuid4(), uuid4()
    run(repo.own_reimbursements(session, employee_id))
    sql = str(session.exec.await_args.args[0].compile(dialect=dialect()))
    assert "employee_id =" in sql and "deleted_at IS NULL" in sql and "LIMIT" in sql
    assert "created_by =" not in sql and "employee_expense_request" not in sql and "org_id =" not in sql
    run(repo.own_reimbursement(session, employee_id, reimbursement_id))
    statement = session.exec.await_args.args[0]
    assert employee_id in statement.compile().params.values() and reimbursement_id in statement.compile().params.values()
    assert "deleted_at IS NULL" in str(statement.compile(dialect=dialect()))


def test_formal_detail_and_files_allow_owned_admin_entry_and_deny_other_employee(env, monkeypatch):
    receipt = SimpleNamespace(**{**vars(env.row), "id": uuid4(), "status_code": "paid"})
    lookup = AsyncMock(return_value=receipt)
    listing = AsyncMock(return_value=[])
    monkeypatch.setattr(repo, "own_reimbursement", lookup)
    monkeypatch.setattr(service.files, "list_for_business", listing)
    data = run(service.reimbursement_detail(env.user, receipt.id))
    assert data["reimbursement_id"] == str(receipt.id) and data["status"] == "paid"
    lookup.assert_awaited_with(env.session, env.person.id, receipt.id)
    assert run(service.can_read_own_reimbursement(env.session, env.user, receipt.id)) is True
    lookup.return_value = None
    listing.reset_mock()
    with pytest.raises(AppException) as exc:
        run(service.reimbursement_detail(env.user, uuid4()))
    assert exc.value.status_code == 404
    listing.assert_not_awaited()
    assert run(service.can_read_own_reimbursement(env.session, env.user, uuid4())) is False
    repo.current_binding.return_value = []
    lookup.reset_mock()
    assert run(service.can_read_own_reimbursement(env.session, env.user, receipt.id)) is False
    lookup.assert_not_awaited()


def test_manual_prepare_source_is_server_assigned(env, monkeypatch):
    public_url = "https://k.kuaihe.tech"
    from fastapi import FastAPI
    from app.modules.mini import employee_self_api as auth
    app = FastAPI()
    app.include_router(auth.router, prefix="/api/mini")
    prepare = AsyncMock(return_value={"request_id": str(env.row.id)})
    monkeypatch.setattr(service, "prepare", prepare)
    app.dependency_overrides[auth.normal_employee] = lambda: env.user
    try:
        client = TestClient(app, base_url=public_url)
        body = {"request_key": "manual-prepare", "subject": "事由", "amount": "10.00",
                "occurred_on": "2026-10-26", "files": [env.invoice]}
        assert client.post("/api/mini/employee/prepare", json=body).status_code == 200
        assert prepare.await_args.kwargs == {"source": "manual"}
        assert client.post("/api/mini/employee/prepare", json={**body, "source_code": "agent"}).status_code == 422
        assert prepare.await_count == 1
    finally:
        app.dependency_overrides.clear()


def test_portal_lists_own_software_claims():
    session = SimpleNamespace(exec=AsyncMock(return_value=SimpleNamespace(all=lambda: [], one=lambda: 0)))
    user_id, employee_id = uuid4(), uuid4()
    total, rows = run(repo.page_own_software_claims(session, user_id, employee_id, page=2, page_size=10))
    assert total == 0 and rows == []
    compiled = session.exec.await_args.args[0].compile(dialect=dialect())
    sql = str(compiled)
    assert "user_id =" in sql and "employee_id =" in sql and "LIMIT" in sql and "OFFSET" in sql
    assert "status_code IN" in sql and "deleted_at IS NULL" in sql
    assert all(value in compiled.params.values() for value in (user_id, employee_id, 10, 10))


def test_portal_pages_own_reimbursements():
    session = SimpleNamespace(exec=AsyncMock(return_value=SimpleNamespace(all=lambda: [], one=lambda: 0)))
    employee_id = uuid4()
    total, rows = run(repo.page_own_reimbursements(session, employee_id, page=1, page_size=20))
    assert total == 0 and rows == []
    compiled = session.exec.await_args.args[0].compile(dialect=dialect())
    sql = str(compiled)
    assert "employee_id =" in sql and "deleted_at IS NULL" in sql and "LIMIT" in sql
    assert "created_by =" not in sql and "org_id =" not in sql
    assert 20 in compiled.params.values()


def test_change_password_rejects_mismatched_confirmation(env, monkeypatch):
    from app.modules.mini.employee_self_schemas import ChangePasswordBody
    body = ChangePasswordBody(current_password="old-pass-1", new_password="new-pass-12", confirm_password="other")
    with pytest.raises(AppException, match="两次输入"):
        run(service.change_password(env.user, body))


def test_self_api_registers_software_and_password_routes():
    from app.modules.mini.employee_self_api import router
    from app.modules.mini.catalog import MENUS

    paths = {getattr(route, "path", None) for route in router.routes}
    assert "/employee/software-claims" in paths
    assert "/employee/change-password" in paths
    assert not paths.intersection({"/employee/connection", "/employee/token", "/employee/pair"})
    assert {"/employee/agent/evidence", "/employee/agent/expense", "/employee/agent/software"} <= paths
    keys = {item.key for item in MENUS}
    assert "MiniAiConnect" not in keys
    assert not keys.intersection({"MiniSelfRoot", "MiniSelfHome", "MiniSelfExpense", "MiniSelfSoftware", "MiniSelfAi"})


def test_agent_evidence_uses_personal_upload_receipt(env, monkeypatch):
    from app.modules.mini import employee_agent_service as agent
    from app.modules.mini.employee_self_schemas import EvidenceUpload

    monkeypatch.setattr(agent, "get_session_context", service.get_session_context)
    redis = SimpleNamespace(set=AsyncMock(return_value=True), get=AsyncMock(return_value=str(env.expected.file_id)))
    monkeypatch.setattr(agent, "get_redis", lambda: redis)
    upload = AsyncMock(return_value={"id": str(env.expected.file_id), "url": "private"})
    monkeypatch.setattr(agent.files, "upload_bytes", upload)
    data = EvidenceUpload(kind="expense", request_no=uuid4(), file_name="private.pdf",
                          content_type="application/pdf", content_base64="JVBERi0x")
    assert run(agent.upload(env.user, data)) == {"uploaded": True}
    assert upload.await_args.kwargs["scene_code"] == "mini_invoice"
    key = redis.set.await_args.args[0]
    assert str(env.user.tenant_id) in key and str(env.user.user_id) in key
    assert run(agent.receipt(env.user, data.request_no)) == {"id": str(env.expected.file_id), "revision": 1, "count": 1}
    assert redis.get.await_args.args[0] == key
    env.user.user_id = uuid4()
    assert agent.receipt_key(env.user, data.request_no) != key
    data.content_base64 = "QUJD"
    with pytest.raises(AppException):
        run(agent.upload(env.user, data))
    upload.assert_awaited_once()


@pytest.mark.parametrize("kind", ["expense", "software"])
def test_agent_prepares_complete_evidence_only(env, monkeypatch, kind):
    from app.modules.mini import employee_agent_service as agent
    from app.modules.mini.employee_self_schemas import AgentExpense, AgentSoftware

    for module in (agent, agent.software):
        monkeypatch.setattr(module, "get_session_context", service.get_session_context)
    pending = AsyncMock(return_value=[{**env.invoice, "url": "private"}])
    monkeypatch.setattr(agent.files, "pending_items", pending)
    file_id = env.expected.file_id
    if kind == "expense":
        repo.request_by_key.return_value = None
        body = AgentExpense(request_key="new-claim", subject="交通", amount="10", occurred_on=env.row.occurred_on,
                            invoice_title="本人企业", file_ids=[file_id])
        query = "request_id"
    else:
        for name in ("software_claim_by_key", "active_software_claim"):
            monkeypatch.setattr(repo, name, AsyncMock(return_value=None))
        monkeypatch.setattr(repo, "software_claim_files", AsyncMock(return_value=[env.expected]))
        monkeypatch.setattr(agent.software, "described_pending", service.described_pending)
        month = agent.software.local_now().strftime("%Y-%m")
        body = AgentSoftware(request_key="new-claim", period_month=month, file_ids=[file_id],
                             items=[dict(amount="10", merchant_name="订阅", source_code="invoice", billing_month=month)])
        query = "software_claim_id"
    result = run(agent.prepare(env.user, body, kind))
    assert result["status"] == "ready" and result["path"] == "/mini/confirm"
    assert result["query"] == {query: result["request_id"]}
    assert pending.await_args.kwargs["scene_code"] == ("mini_invoice" if kind == "expense" else "mini_software_claim")
    assert not set(result).intersection({"subject", "employee_name", "attachments", "items", "url"})
    service.files.bind.assert_not_awaited()
    service.repository.add_reimbursement.assert_not_awaited()
    env.session.commit.assert_awaited_once()
    body.file_ids.append(file_id)
    with pytest.raises(AppException):
        run(agent.prepare(env.user, body, kind))
    env.session.commit.assert_awaited_once()


def test_agent_route_policy():
    from fastapi import FastAPI
    from app.framework.router import framework_router
    from app.integrations import harness_api_policy

    app = FastAPI()
    app.include_router(framework_router)
    operations = harness_api_policy.http_registry(app.routes).operations
    prefix = "/api/mini/employee/"
    assert {path[len(prefix):] for method, path in operations if path.startswith(prefix)} == {
        "agent/evidence", "agent/receipt", "agent/result", "agent/expense", "agent/software", "agent/{kind}/{request_id}"}
    upload = operations["POST", prefix + "agent/evidence"]
    assert upload.mode == "write" and upload.upload.receipt_path == prefix + "agent/receipt"
    assert upload.upload.types["png"] == "image/png" and upload.upload.body_fields == ("kind",)
    assert ("POST", "/api/mini/reimbursements/{reimbursement_id}/actions") not in operations


def test_harness_employee_receipt_and_confirmation_boundary(env, monkeypatch):
    from fastapi import FastAPI
    from app.auth.dependencies import get_current_user
    from app.auth.schemas import AuthenticatedUser
    from app.framework.router import framework_router
    from app.integrations import harness_api, harness_api_policy, harness_http_catalog
    from app.modules.mini import employee_agent_service as agent

    app = FastAPI()
    app.include_router(framework_router)
    registry = harness_api_policy.http_registry(app.routes)
    prefix = "/api/mini/employee/agent/"
    operations = [harness_http_catalog.operation_document(op) for (_, path), op in registry.operations.items()
                  if path.startswith(prefix)]
    monkeypatch.setattr(harness_http_catalog, "static_operations", lambda *_: operations)
    user = AuthenticatedUser(auth_user_id=uuid4(), user_id=env.user.user_id, tenant_id=env.user.tenant_id,
        tenant_no="test", tenant_schema="t_test", org_id=env.person.org_id, org_ids=[env.person.org_id],
        permissions=[service.SELF_PERMISSION], permission_scopes={service.SELF_PERMISSION: "organization"})
    user.enabled_plugin_keys = ["mini"]
    app.dependency_overrides[get_current_user] = lambda: user
    monkeypatch.setattr(agent, "get_session_context", service.get_session_context)
    monkeypatch.setattr(harness_api, "issue_grant", lambda *_: "test-token")
    monkeypatch.setattr(harness_api, "consume_grant", AsyncMock())
    with TestClient(app) as client:
        def call(method, suffix, **values):
            return client.post("/api/harness/api", json={"method": method, "path": prefix + suffix, **values})
        number = str(uuid4())
        upload = AsyncMock(return_value={"id": str(env.expected.file_id)})
        monkeypatch.setattr(agent.files, "upload_bytes", upload)
        cache = SimpleNamespace(get=AsyncMock(return_value=str(env.expected.file_id)), set=AsyncMock(return_value=True))
        monkeypatch.setattr(agent, "get_redis", lambda: cache)
        evidence = {"kind": "expense", "content_type": "application/pdf", "content_base64": "JVBERi0x",
                    "request_no": number, "file_name": "private.pdf"}
        posted = call("POST", "evidence", body=evidence, write_approval="test-token")
        assert posted.status_code == 200 and posted.json()["data"]["ok"], posted.text
        assert "private.pdf" not in posted.text and "JVBERi0x" not in posted.text
        upload.assert_awaited_once()
        receipt = call("GET", "receipt?request_no=" + number)
        assert receipt.status_code == 200, receipt.text
        assert receipt.json()["data"]["data"] == {"id": str(env.expected.file_id), "revision": 1, "count": 1}
        monkeypatch.setattr(agent.files, "pending_items", AsyncMock(return_value=[env.invoice]))
        payload = {"request_key": "stable-key", "file_ids": [str(env.expected.file_id)], "subject": env.row.subject,
                   "amount": "10", "occurred_on": str(env.row.occurred_on), "invoice_title": "本人企业"}
        assert call("POST", "expense", body=payload).status_code == 409
        written = call("POST", "expense", body=payload, write_approval="test-token")
        assert written.status_code == 200 and written.json()["data"]["ok"], written.text
        reply = call("GET", "result?kind=expense&request_key=stable-key")
        assert reply.status_code == 200, reply.text
        result = reply.json()["data"]["data"]
        assert result["path"] == "/mini/confirm" and result["query"] == {"request_id": str(env.row.id)}
        assert "subject" not in result and "file_name" not in result
        for action in ("submit", "approve", "software-claims/approve"):
            denied = client.post("/api/harness/api", json={"method": "POST", "path": "/api/mini/employee/" + action})
            assert denied.status_code == 403
