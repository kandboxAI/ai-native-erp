"""真实订单/生产事务的内存 SQLite 验证；文件与 inv 公共读取用替身，无外部调用。"""
from contextlib import asynccontextmanager
from datetime import date
from decimal import Decimal
from io import BytesIO
from types import SimpleNamespace as NS
from uuid import UUID, uuid4

import pytest
from sqlalchemy import Column, MetaData, Table, Uuid, JSON, select, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Session
from openpyxl import load_workbook
from pydantic import ValidationError

from test_quotations import store, run, submit, price, approval, final_approval, submit_final_review, service as quote_service
from app.core.exceptions import AppException
from app.framework.db.models import utc_now
from app.modules.mes import sales_order_service as module, service as production_module
from app.modules.mes.sales_order_service import service
from app.modules.mes.sales_order_schemas import SalesOrderBody, SalesReleaseBody, SalesOrderQuery, SalesOrderApproval, SalesOrderCommand, SalesOrderEdit
from app.modules.mes.sales_order_models import MesSalesOrderLineFee, MesSalesOrder, MesSalesOrderLine, MesSalesProduction, MesSalesAllocation, MesSalesOrderEvent
from app.modules.mes.sales_order_models import MesSalesOrderDiscount
from app.modules.mes.quotation_models import MesQuotation, MesQuotationLine, MesQuotationPriceTier, MesQuotationCnc, MesQuotationAdditionalItem
from app.modules.mes.cnc.models import CncQuote
from app.modules.mes.quotation_production import production_operations
from app.modules.mes.operation_planning import configuration_plan
from app.modules.mes.sales_pricing import discounted_price
from app.modules.mes.quotation_schemas import QuotationCommand, EngineeringBody
from app.modules.mes.quotation_exports import workbook
from app.modules.mes.schemas import ProductionOrderCreate, ProductionOrderUpdate, WorkOrderCreate
from app.modules.mes.external_import_models import MesExternalImportRow
from app.modules.mes.models import MesProductionOrder, MesWorkOrder, MesWorkOrderOperation, MesWorkOrderEvent, MesExecutionEvent
from app.modules.mes.archive_models import MesCustomer, MesCustomerAssignment, MesProcess, MesProcessDependency, MesProjectStage, MesEquipmentProcess
from app.modules.mes.archive_repository import CUSTOMER_LIST_PERMISSION, archive_repository


@pytest.fixture
def sales(store, monkeypatch):
    models = (MesSalesOrderLineFee, MesSalesOrder, MesSalesOrderLine, MesSalesOrderDiscount, MesSalesProduction, MesSalesAllocation, MesSalesOrderEvent,
        MesProductionOrder, MesWorkOrder, MesWorkOrderOperation, MesWorkOrderEvent, MesExecutionEvent, CncQuote,
        MesProcess, MesProcessDependency, MesProjectStage, MesEquipmentProcess, MesExternalImportRow)
    metadata = MetaData()
    names = {m.__tablename__ for m in models}
    external = {fk.target_fullname.rsplit(".", 1)[0] for model in models for fk in model.__table__.foreign_keys} - names
    for name in external:
        Table(name, metadata, Column("id", Uuid, primary_key=True))
    for model in models:
        table = model.__table__.to_metadata(metadata)
        for column in table.columns:
            column.server_default = None
            if isinstance(column.type, JSONB): column.type = JSON()
        for index in table.indexes:
            where = index.dialect_options["postgresql"].get("where")
            if where is not None: index.dialect_options["sqlite"]["where"] = where
    # 报价 fixture 只建了外部核价快照的 id 占位；本组验证真实工艺快照读取。
    metadata.tables["mes_cnc_quote"].drop(store.engine)
    for name in ("mes_process", "mes_project_stage"):
        metadata.tables[name].drop(store.engine, checkfirst=True)
    metadata.create_all(store.engine)
    permissions = [*store.user.permissions, "mes:sales_order:list", "mes:sales_order:manage", "mes:sales_order:release", "mes:work_order:create", "mes:work_order:list"]
    store.actor = NS(**{**vars(store.user), "display_name": "生产安排人员", "permissions": permissions, "permission_scopes": {p: "organization" for p in permissions}})
    review_permissions = ["mes:sales_order:list", "mes:sales_order:final_approve"]
    store.order_reviewer = NS(**{**vars(store.actor), "user_id": store.reviewer.user_id,
        "permissions": review_permissions, "permission_scopes": {p: "organization" for p in review_permissions}})
    from unittest.mock import AsyncMock
    from app.modules.mes import quotation_alerts as alerts
    store.actor.tenant_id = store.order_reviewer.tenant_id = uuid4()
    store.notifications = AsyncMock()
    store.candidates = [store.order_reviewer, store.actor]
    async def candidates(*args, **kwargs):
        return [(candidate, None) for candidate in store.candidates]
    async def identity(session, actor, candidate):
        return candidate
    monkeypatch.setattr(alerts.accounts, "business_assignees", candidates)
    monkeypatch.setattr(alerts, "candidate_user", identity)
    monkeypatch.setattr(alerts, "notify", store.notifications)
    monkeypatch.setattr(module, "get_session_context", store.sessions)
    async def archive_lock(*args): pass
    monkeypatch.setattr(archive_repository, "lock_organization", archive_lock)
    # Adapter is the same transaction as quotation tests; core repositories use exec too.
    async def production_create(session, body, actor, **kwargs):
        async def execute(statement): return session.session.execute(statement)
        session.exec = execute
        return await real_create(session, body, actor, **kwargs)
    real_create = module.production.create_production_in_session
    monkeypatch.setattr(module.production, "create_production_in_session", production_create)
    item_id = uuid4()
    with store.engine.begin() as connection:
        connection.execute(metadata.tables["md_item"].insert().values(id=item_id))
    store.catalogue = {item_id: NS(id=item_id, item_no="CNC-001", item_name="连接板", unit_code="piece")}
    async def item(session, identifier):
        return store.catalogue.get(identifier)
    monkeypatch.setattr(module, "get_active_item", item)
    monkeypatch.setattr(production_module, "get_active_item", item)
    async def find(session, numbers):
        keys = {number.lower() for number in numbers}
        return [vars(value) for value in store.catalogue.values() if value.item_no.lower() in keys]
    monkeypatch.setattr(module, "find_active_items_by_numbers", find)
    async def units(codes):
        return {"md_unit": [{"item_code": "piece", "item_name": "件"}, {"item_code": "kg", "item_name": "千克"}]}
    monkeypatch.setattr(module.dictionary_service, "options", units)
    store.created_items = []
    async def ensure(session, *, item_no, item_name, unit_code, specification, user):
        previous = next((row for row in store.catalogue.values() if row.item_no == item_no), None)
        if previous:
            return previous
        if "inventory_product:create" not in user.permissions:
            raise AppException("需要新增物料权限", 403)
        row = NS(id=uuid4(), item_no=item_no, item_name=item_name, unit_code=unit_code)
        session.session.execute(metadata.tables["md_item"].insert().values(id=row.id))
        store.catalogue[row.id] = row
        store.created_items.append(row)
        return row
    monkeypatch.setattr(module, "ensure_active_item", ensure)
    async def customer(session, body, org_id, existing=None, *, user=None, permission=None):
        return "C01", "客户代号"
    monkeypatch.setattr(production_module, "customer_snapshot", customer)
    store.copied = []
    async def read(session, identifier, *, user): return NS(original_file_name="P1.pdf", content_type="application/pdf"), b"%PDF-test"
    async def upload(**kwargs):
        store.copied.append(kwargs)
        return {"id": str(uuid4())}
    async def bind(session, work, body, actor):
        assert body.drawing_attachment_ids and body.drawing_attachment_ids[0] != store.attachment_id
        work.drawing_revision_label = body.drawing_revision_label
    monkeypatch.setattr(module.files, "read_content", read)
    monkeypatch.setattr(module.files, "upload_bytes", upload)
    monkeypatch.setattr(production_module, "bind_product_drawings", bind)
    store.item_id = item_id
    return store


def approved(store, *, with_adjustments=False, second_line=False):
    quote = price(store, submit(store))
    quote = run(quote_service.command(quote["id"], "finish", QuotationCommand(version_no=quote["version_no"]), store.user))
    if second_line:
        with Session(store.engine) as session:
            first = session.get(MesQuotationLine, UUID(quote["lines"][0]["id"]))
            session.add(MesQuotationLine(**first.model_dump(exclude={"id", "drawing_no", "sequence_no"}),
                drawing_no="P2", sequence_no=2))
            session.commit()
        quote = run(quote_service.detail(quote["id"], store.reviewer))
    first_review = run(quote_service.approve(quote["id"], approval(quote), store.reviewer))
    adjustments = {}
    if with_adjustments:
        adjustments = dict(discount=dict(quantity="1.50", unit_price="2.33"), additional_items=[
            dict(line_id=row["id"], item_code="freight", amount=amount)
            for row, amount in zip(quote["lines"], ["15.50", "21.00"])])
    return final_approval(submit_final_review(first_review, store.user, **adjustments), store.final)


def body(quote, **changes):
    line = dict(quotation_line_id=quote["lines"][0]["id"], quotation_version_no=quote["version_no"],
        quantity="10", unit_price="12.80", due_date="2026-12-01", **changes)
    return SalesOrderBody(idempotency_key=str(uuid4()), lines=[line])


def release_body(order, sales, quantity="5", **changes):
    return SalesReleaseBody(version_no=order["version_no"], idempotency_key=str(uuid4()), is_unit_confirmed=True,
        lines=[dict(order_line_id=order["lines"][0]["id"], quantity=quantity, product_item_id=sales.item_id)], **changes)


def approve_order(order, sales):
    return run(service.approve(order["id"], SalesOrderApproval(version_no=order["version_no"]), sales.order_reviewer))


def test_customer_order_final_approval_cross_department_excludes_last_submitter(sales):
    order = run(service.create(body(approved(sales)), sales.actor))
    assert run(service.detail(order["id"], sales.order_reviewer))["can_approve"]
    dept, uid = uuid4(), uuid4()
    with sales.engine.begin() as conn:
        accounts = Table("sys_user", MetaData(), autoload_with=conn)
        departments = Table("sys_department", MetaData(), autoload_with=conn)
        conn.execute(departments.insert().values(id=dept.hex, is_active=True))
        conn.execute(accounts.insert().values(id=uid.hex, department_id=dept.hex, is_active=True))
    editor = NS(**{**vars(sales.actor), "user_id": uid})
    edit = SalesOrderEdit(version_no=order["version_no"], note="调整交期", lines=[
        dict(id=line["id"], quantity=line["quantity"], unit_price=line["unit_price"], due_date="2026-12-03")
        for line in order["lines"]])
    updated = run(service.update(order["id"], edit, editor))
    assert run(service.detail(order["id"], sales.order_reviewer))["can_approve"]
    own = NS(**{**vars(sales.order_reviewer), "user_id": uid})
    assert not run(service.detail(order["id"], own))["can_approve"]
    with pytest.raises(AppException, match="提交人"):
        run(service.approve(updated["id"], SalesOrderApproval(version_no=updated["version_no"]), own))
    legacy = NS(**{**vars(sales.order_reviewer), "permissions": ["mes:sales_order:list", "mes:sales_order:approve"]})
    with pytest.raises(AppException, match="权限"):
        run(service.approve(updated["id"], SalesOrderApproval(version_no=updated["version_no"]), legacy))
    assert approve_order(updated, sales)["status_code"] == "approved"


def test_customer_order_requires_scoped_review_before_any_production(sales):
    order = run(service.create(body(approved(sales)), sales.actor))
    assert order["status_code"] == "confirmed"
    with pytest.raises(AppException, match="先审核"):
        run(service.release(order["id"], release_body(order, sales), sales.actor))
    with pytest.raises(AppException, match="先审核"):
        run(service.production_defaults(order["id"], sales.actor))
    assert not sales.copied
    with Session(sales.engine) as session:
        assert session.scalar(select(func.count()).select_from(MesProductionOrder)) == 0

    command = SalesOrderApproval(version_no=order["version_no"])
    with pytest.raises(AppException, match="权限"):
        run(service.approve(order["id"], command, sales.actor))
    restricted = NS(**{**vars(sales.order_reviewer), "permission_scopes": {
        **sales.order_reviewer.permission_scopes, "mes:sales_order:final_approve": "self"}})
    with pytest.raises(AppException, match="无权"):
        run(service.approve(order["id"], command, restricted))
    with pytest.raises(AppException, match="版本"):
        run(service.approve(order["id"], SalesOrderApproval(version_no=command.version_no + 1), sales.order_reviewer))

    reviewed = approve_order(order, sales)
    assert reviewed["status_code"] == "approved"
    assert reviewed["version_no"] == order["version_no"] + 1
    assert reviewed["events"][0]["action_key"] == "approve"
    assert reviewed["events"][0]["created_by"] == str(sales.order_reviewer.user_id)
    page = run(service.page(sales.actor, SalesOrderQuery(status_code="approved")))
    assert page["total"] == 1
    current = run(service.detail(order["id"], sales.actor))
    assert page["items"][0]["created_at"] == current["created_at"]
    assert page["items"][0]["updated_at"] == current["updated_at"]
    with pytest.raises(AppException, match="版本"):
        run(service.approve(order["id"], command, sales.order_reviewer))
    assert len(run(service.release(order["id"], release_body(reviewed, sales), sales.actor))["productions"]) == 1


def test_existing_batch_remains_readable_but_new_batch_requires_review(sales):
    order = approve_order(run(service.create(body(approved(sales)), sales.actor)), sales)
    command = release_body(order, sales)
    first = run(service.release(order["id"], command, sales.actor))
    with Session(sales.engine) as session:
        # Reproduce the status used by releases made before customer order review.
        session.get(MesSalesOrder, UUID(order["id"])).status_code = "confirmed"
        session.commit()
    with pytest.raises(AppException, match="先审核"):
        run(service.release(order["id"], release_body(first, sales), sales.actor))
    retried = run(service.release(order["id"], command, sales.actor))
    assert [batch["id"] for batch in retried["productions"]] == [batch["id"] for batch in first["productions"]]
    reviewed = approve_order(run(service.detail(order["id"], sales.actor)), sales)
    assert len(run(service.release(order["id"], release_body(reviewed, sales), sales.actor))["productions"]) == 2


def test_approved_quote_creates_durable_order_with_original_price_and_idempotency(sales):
    quote = approved(sales)
    command = body(quote)
    order = run(service.create(command, sales.actor))
    assert order["amount"] == "128.00" and order["line_count"] == 1
    assert order["lines"][0]["original_unit_price_snapshot"] == "12.80"
    assert run(service.create(command, sales.actor))["id"] == order["id"]
    assert run(service.detail(order["id"], sales.actor))["lines"][0]["quotation_line_id"] == quote["lines"][0]["id"]
    assert run(service.page(sales.actor, SalesOrderQuery()))["total"] == 1


def test_order_does_not_charge_allocated_tooling_twice(sales):
    sales.body.lines[0].requested_item_codes = ["tooling"]
    quote = submit(sales)
    request = EngineeringBody(version_no=quote["version_no"], lines=[dict(
        id=quote["lines"][0]["id"], quoted_material="AL6082", weight_kg="0.2",
        manual_cost=dict(mode="process", rows=[dict(quantity=10, costs=dict(casting="2.80"))]),
        fees=[dict(item_code="tooling", amount="100")])])
    reviewed = run(quote_service.engineering(quote["id"], request, sales.user, submit=True))
    first = run(quote_service.approve(quote["id"], approval(reviewed), sales.reviewer))
    final = final_approval(submit_final_review(first, sales.user), sales.final)
    source = run(service.sources(sales.actor, quotation_id=UUID(final["id"]), size=1))["items"][0]
    assert source["additional_items"] == [] and source["additional_item"] is None
    with pytest.raises(AppException, match="附加费用"):
        run(service.create(body(final, additional_item_codes=["tooling"]), sales.actor))
    order = run(service.create(body(final), sales.actor))
    assert order["amount"] == "128.00" and Decimal(order["additional_amount"]) == 0


def test_all_approved_goods_carry_source_items_and_one_rounded_quote_discount(sales):
    quote = approved(sales, with_adjustments=True, second_line=True)
    sources = run(service.sources(sales.actor, quotation_id=UUID(quote["id"]), size=1))
    source = sources["items"][0]
    assert source["quotation_line_count"] == 2 and source["quotation_discount_amount"] == "3.50"
    assert source["additional_item"] == dict(item_code="freight", item_name_snapshot="运费", amount="15.50")
    command = body(quote)
    command.lines.append(command.lines[0].model_copy(update={"quotation_line_id": UUID(quote["lines"][1]["id"])}))
    order = run(service.create(command, sales.actor))
    assert (order["goods_amount"], order["additional_amount"], order["discount_amount"], order["amount"]) == (
        "256.00", "36.50", "3.50", "289.00")
    assert [row["additional_item_amount_snapshot"] for row in order["lines"]] == ["15.50", "21.00"]
    assert order["lines"][0]["additional_item_code_snapshot"] == "freight"
    assert order["lines"][0]["additional_item_name_snapshot"] == "运费"
    assert len(order["quotation_discounts"]) == 1
    assert run(service.create(command, sales.actor))["id"] == order["id"]
    with Session(sales.engine) as session:
        session.get(MesQuotationAdditionalItem, UUID(order["lines"][0]["quotation_additional_item_id"])).amount = Decimal("99")
        session.get(MesQuotation, UUID(quote["id"])).discount_unit_price = Decimal("1.00")
        session.commit()
    assert run(service.detail(order["id"], sales.actor))["amount"] == "289.00"
    assert run(service.page(sales.actor, SalesOrderQuery()))["items"][0]["amount"] == "289.00"


@pytest.mark.parametrize("discount,expected", [(None, "143.50"), ("0.00", "143.50"), ("1.25", "142.25"), ("3.50", "140.00")])
def test_partial_order_respects_the_selected_quote_discount(sales, discount, expected):
    quote = approved(sales, with_adjustments=True, second_line=True)
    command = body(quote)
    if discount is not None:
        payload = command.model_dump(mode="json")
        payload["quotation_discounts"] = [dict(quotation_id=quote["id"], amount=discount)]
        command = SalesOrderBody.model_validate(payload)
    order = run(service.create(command, sales.actor))
    assert order["amount"] == expected and order["additional_amount"] == "15.50"


def test_mixed_quote_discounts_each_use_their_own_cap_and_selected_sources(sales):
    a, b = (approved(sales, with_adjustments=True) for _ in range(2))
    command = body(a)
    command.lines.append(body(b).lines[0])
    payload = command.model_dump(mode="json")
    payload["quotation_discounts"] = [dict(quotation_id=a["id"], amount="3.51"), dict(quotation_id=b["id"], amount="0.10")]
    with pytest.raises(AppException, match="不能大于询价折扣总额"):
        run(service.create(SalesOrderBody.model_validate(payload), sales.actor))
    payload["quotation_discounts"][0] = dict(quotation_id=uuid4(), amount="1.00")
    with pytest.raises(AppException, match="本次选中"):
        run(service.create(SalesOrderBody.model_validate(payload), sales.actor))
    assert run(service.page(sales.actor, SalesOrderQuery()))["total"] == 0
    payload["quotation_discounts"][0] = dict(quotation_id=a["id"], amount="1.00")
    order = run(service.create(SalesOrderBody.model_validate(payload), sales.actor))
    assert order["discount_amount"] == "1.10" and len(order["quotation_discounts"]) == 2


def test_void_approved_quote_retains_audit_and_closes_order_source(sales):
    quote = approved(sales)
    quote_id = quote["id"]
    quote = run(quote_service.detail(quote_id, sales.user))
    with pytest.raises(AppException, match="请填写作废原因"):
        run(quote_service.command(quote_id, "void", QuotationCommand(version_no=quote["version_no"]), sales.user))
    with pytest.raises(AppException, match="其他人员修改"):
        run(quote_service.command(quote_id, "void", QuotationCommand(version_no=quote["version_no"] - 1, note="询价取消"), sales.user))
    pending = run(quote_service.revise(quote_id, QuotationCommand(version_no=quote["version_no"]), sales.user))
    voided = run(quote_service.command(quote_id, "void", QuotationCommand(version_no=quote["version_no"], note="询价取消"), sales.user))
    assert voided["status_code"] == "voided"
    assert voided["version_no"] == quote["version_no"] + 1
    assert voided["lines"] == quote["lines"]
    assert (voided["events"][-1]["action_key"], voided["events"][-1]["note"]) == ("void", "询价取消")
    assert run(quote_service.detail(pending["id"], sales.user))["status_code"] == "draft"
    assert run(service.sources(sales.actor, quotation_id=UUID(quote_id)))["total"] == 0
    with pytest.raises(AppException, match="审核通过"):
        run(service.create(body(quote), sales.actor))
    sheet = load_workbook(BytesIO(workbook(voided))).active
    assert sheet["A10"].value == "VOID · 已作废，仅供存档"


def test_void_checks_order_references_even_without_order_permissions(sales):
    quote = approved(sales)
    run(service.create(body(quote), sales.actor))
    limited = run(quote_service.detail(quote["id"], sales.user))
    assert "customer_order_count" not in limited
    command = QuotationCommand(version_no=quote["version_no"], note="询价取消")
    with pytest.raises(AppException, match="已关联客户订单"):
        run(quote_service.command(quote["id"], "void", command, sales.user))
    assert run(quote_service.detail(quote["id"], sales.user))["status_code"] == "quoted"


def test_unapproved_or_stale_quote_cannot_be_ordered(sales):
    quote = submit(sales)
    with pytest.raises(AppException, match="审核通过"):
        run(service.create(body(quote), sales.actor))
    quote = approved(sales)
    command = body(quote)
    command.lines[0].quotation_version_no -= 1
    with pytest.raises(AppException, match="审核通过"):
        run(service.create(command, sales.actor))
    assert run(service.page(sales.actor, SalesOrderQuery()))["total"] == 0


def test_customer_order_source_opens_only_after_final_review(sales):
    quote = price(sales, submit(sales))
    quote = run(quote_service.command(quote["id"], "finish", QuotationCommand(version_no=quote["version_no"]), sales.user))
    quote = run(quote_service.approve(quote["id"], approval(quote), sales.reviewer))
    quote_id = UUID(quote["id"])
    assert run(service.sources(sales.actor, quotation_id=quote_id))["total"] == 0
    with pytest.raises(AppException, match="审核通过"):
        run(service.create(body(quote), sales.actor))
    quote = final_approval(submit_final_review(quote, sales.user), sales.final)
    assert run(service.sources(sales.actor, quotation_id=quote_id))["total"] == 1
    assert run(service.create(body(quote), sales.actor))["amount"] == "128.00"


def test_price_and_quantity_changes_require_reason_and_keep_source_snapshot(sales):
    quote = approved(sales)
    command = body(quote)
    command.lines[0].quantity, command.lines[0].unit_price = Decimal("5"), Decimal("11")
    with pytest.raises(AppException, match="调整"):
        run(service.create(command, sales.actor))
    command.lines[0].is_price_confirmed = True
    command.lines[0].adjustment_reason = "客户确认本次数量及成交折扣"
    order = run(service.create(command, sales.actor))
    assert order["lines"][0]["unit_price"] == "11.00"
    assert order["lines"][0]["original_unit_price_snapshot"] == "12.80"
    with Session(sales.engine) as session:
        assert "12.80" in session.scalar(select(MesSalesOrderEvent.note).where(MesSalesOrderEvent.order_id == UUID(order["id"])))


def test_partial_and_cross_quote_orders_and_separate_purchases(sales):
    a, b = approved(sales), approved(sales)
    command = body(a)
    command.lines.append(body(b).lines[0])
    combined = run(service.create(command, sales.actor))
    assert len(combined["lines"]) == 2
    assert run(service.create(body(a), sales.actor))["id"] != combined["id"]
    assert run(service.page(sales.actor, SalesOrderQuery(quotation_id=a["id"])))["total"] == 2


@pytest.mark.parametrize("field,value", [("currency", "USD"), ("customer_id", None), ("org_id", None)])
def test_mixed_context_is_rejected_without_partial_order(sales, field, value):
    a, b = approved(sales), approved(sales)
    with Session(sales.engine) as session:
        quote = session.get(MesQuotation, UUID(b["id"]))
        setattr(quote, field, value or (sales.outside_id if field == "customer_id" else sales.foreign_org))
        session.commit()
    command = body(a); command.lines.append(body(b).lines[0])
    with pytest.raises(AppException): run(service.create(command, sales.actor))
    assert run(service.page(sales.actor, SalesOrderQuery()))["total"] == 0


def test_order_access_action_scopes_and_read_only_sources(sales):
    quote = approved(sales)
    order = run(service.create(body(quote), sales.actor))
    order = approve_order(order, sales)
    other = NS(**{**vars(sales.actor), "org_id": sales.foreign_org})
    with pytest.raises(AppException): run(service.detail(order["id"], other))
    scoped = NS(**{**vars(sales.actor), "user_id": sales.reviewer.user_id,
        "permission_scopes": {**sales.actor.permission_scopes, "mes:sales_order:release": "self"}})
    with pytest.raises(AppException): run(service.release(order["id"], release_body(order, sales), scoped))
    assert run(service.sources(sales.actor))["total"] == 1
    reader = NS(**{**vars(sales.actor), "permissions": ["mes:sales_order:list"]})
    with pytest.raises(AppException): run(service.sources(reader))


def test_order_lists_details_and_approved_sources_respect_customer_assignment(sales):
    own_quote = approved(sales)
    own = run(service.create(body(own_quote), sales.actor))
    with Session(sales.engine) as session:
        other = MesCustomer(org_id=sales.actor.org_id, customer_no="C03", customer_name="客户乙")
        session.add(other)
        session.add(MesCustomerAssignment(org_id=sales.actor.org_id, customer_id=sales.customer_id,
            sales_user_id=sales.reviewer.user_id, valid_from=utc_now()))
        session.commit()
        other_id = other.id
    sales.body = sales.body.model_copy(update={"customer_id": other_id})
    other_quote = approved(sales)
    hidden = run(service.create(body(other_quote), sales.actor))
    user = NS(**{**vars(sales.actor), "user_id": sales.reviewer.user_id,
        "permissions": [*sales.actor.permissions, CUSTOMER_LIST_PERMISSION],
        "permission_scopes": {**sales.actor.permission_scopes, CUSTOMER_LIST_PERMISSION: "self"}})

    result = run(service.page(user, SalesOrderQuery(page_size=1)))
    assert result["total"] == 1 and [row["id"] for row in result["items"]] == [own["id"]]
    assert run(service.page(user, SalesOrderQuery(keyword=hidden["order_no"])))["total"] == 0
    assert run(service.detail(own["id"], user))["id"] == own["id"]
    with pytest.raises(AppException, match="无权访问"):
        run(service.detail(hidden["id"], user))
    assert run(service.page(sales.actor, SalesOrderQuery()))["total"] == 2
    assert [row["id"] for row in run(service.source_customers(user))] == [str(sales.customer_id)]
    assert run(service.sources(user, customer_id=other_id))["total"] == 0
    with pytest.raises(AppException, match="来源报价货品不存在或无权访问"):
        run(service.create(body(other_quote), user))


def test_customer_picker_combines_visible_approved_quotes_and_filters_goods(sales):
    first, second, other = approved(sales), approved(sales), approved(sales)
    pending = submit(sales)
    with Session(sales.engine) as session:
        quote = session.get(MesQuotation, UUID(other["id"]))
        quote.customer_id = sales.outside_id
        quote.customer_name_snapshot = "客户B"
        session.commit()
        before = session.scalar(select(func.count()).select_from(MesQuotation))
    customers = run(service.source_customers(sales.actor))
    assert {row["id"] for row in customers} == {str(sales.customer_id), str(sales.outside_id)}
    assert len(customers) == 2  # 同一客户的多个报价只显示一个选项。
    assert run(service.source_customers(sales.actor, "客户B")) == [dict(id=str(sales.outside_id), name="客户B")]
    result = run(service.sources(sales.actor, customer_id=sales.customer_id))
    assert result["total"] == 2
    assert {row["quotation_id"] for row in result["items"]} == {first["id"], second["id"]}
    assert all(row["customer_id"] == str(sales.customer_id) for row in result["items"])
    assert pending["id"] not in {row["quotation_id"] for row in result["items"]}
    assert run(service.sources(sales.actor, customer_id=uuid4()))["total"] == 0
    assert run(service.sources(sales.actor, customer_id=sales.customer_id, keyword=first["quote_no"]))["total"] == 1
    with Session(sales.engine) as session:
        assert session.scalar(select(func.count()).select_from(MesQuotation)) == before


def test_customer_picker_hides_out_of_scope_deleted_and_unapproved_quotes(sales):
    own, deleted, other_org = approved(sales), approved(sales), approved(sales)
    with Session(sales.engine) as session:
        session.get(MesQuotationLine, UUID(own["lines"][0]["id"])).deleted_at = module.utc_now()
        session.get(MesQuotation, UUID(deleted["id"])).deleted_at = module.utc_now()
        foreign = session.get(MesQuotation, UUID(other_org["id"]))
        foreign.org_id = sales.foreign_org
        session.get(MesQuotationLine, UUID(other_org["lines"][0]["id"])).org_id = sales.foreign_org
        session.commit()
    assert run(service.source_customers(sales.actor)) == []
    assert run(service.sources(sales.actor, customer_id=sales.customer_id))["total"] == 0


@pytest.mark.parametrize("permission", ["mes:sales_order:list", "mes:sales_order:manage", "mes:quotation:list"])
def test_customer_picker_requires_existing_order_and_quotation_permissions(sales, permission):
    actor = NS(**{**vars(sales.actor), "permissions": [key for key in sales.actor.permissions if key != permission]})
    with pytest.raises(AppException) as error:
        run(service.source_customers(actor))
    assert error.value.status_code == 403


def test_customer_picker_scope_is_the_visible_quote_scope(sales):
    approved(sales)
    actor = NS(**{**vars(sales.actor), "user_id": sales.reviewer.user_id,
        "permission_scopes": {**sales.actor.permission_scopes, "mes:quotation:list": "self"}})
    assert run(service.source_customers(actor)) == []
    assert run(service.sources(actor, customer_id=sales.customer_id))["total"] == 0


def test_customer_picker_http_contract_validates_customer_and_retains_pagination(sales, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.modules.mes.sales_order_api import router
    calls = []
    async def customers(user, keyword):
        assert user == sales.actor
        return [dict(id=str(sales.customer_id), name="客户A")]
    async def sources(user, keyword, quotation_id, page, size, customer_id):
        calls.append((keyword, page, size, customer_id))
        return dict(items=[], total=0, page=page, page_size=size)
    monkeypatch.setattr(service, "source_customers", customers)
    monkeypatch.setattr(service, "sources", sources)
    app = FastAPI()
    app.include_router(router, prefix="/api/mes")
    for route in router.routes:
        for dependency in route.dependant.dependencies:
            app.dependency_overrides[dependency.call] = lambda: sales.actor
    with TestClient(app) as client:
        assert client.get("/api/mes/sales-orders/source-customers").json()["data"][0]["id"] == str(sales.customer_id)
        assert client.get("/api/mes/sales-orders/sources", params=dict(customer_id=str(sales.customer_id), page=2, page_size=20)).status_code == 200
        assert client.get("/api/mes/sales-orders/sources", params=dict(customer_id="invalid")).status_code == 422
    assert calls == [("", 2, 20, sales.customer_id)]


def test_two_releases_make_two_real_projects_and_never_overallocate(sales):
    order = run(service.create(body(approved(sales)), sales.actor))
    order = approve_order(order, sales)
    command = release_body(order, sales)
    first = run(service.release(order["id"], command, sales.actor))
    assert first["lines"][0]["remaining_quantity"] == "5.000"
    retried = run(service.release(order["id"], command, sales.actor))
    assert [p["id"] for p in retried["productions"]] == [p["id"] for p in first["productions"]]
    second = run(service.release(order["id"], release_body(first, sales), sales.actor))
    assert second["remaining_count"] == 0 and len(second["productions"]) == 2
    with pytest.raises(AppException, match="超过"):
        run(service.release(order["id"], release_body(second, sales, "1"), sales.actor))
    with Session(sales.engine) as session:
        assert session.scalar(select(func.count()).select_from(MesProductionOrder)) == 2
        works = session.scalars(select(MesWorkOrder)).all()
        assert all(w.status_code == "draft" and w.source_sales_order_line_id for w in works)
    assert len(sales.copied) == 2


def test_one_release_with_multiple_goods_is_one_project(sales):
    line = sales.body.lines[0]
    line.heat_treatment, line.surface_treatment, line.note = "时效", "本色氧化", "逐件包装"
    command = body(approved(sales))
    line.heat_treatment, line.surface_treatment, line.note = "", "喷砂", "保护螺纹"
    command.lines.append(body(approved(sales)).lines[0])
    order = run(service.create(command, sales.actor))
    expected = {str(row["id"]): (row["heat_treatment_snapshot"], row["surface_treatment_snapshot"],
        row["product_note_snapshot"]) for row in order["lines"]}
    assert set(expected.values()) == {("时效", "本色氧化", "逐件包装"), ("", "喷砂", "保护螺纹")}
    order = approve_order(order, sales)
    release = release_body(order, sales)
    release.lines.append(release.lines[0].model_copy(update={"order_line_id": UUID(order["lines"][1]["id"])}))
    result = run(service.release(order["id"], release, sales.actor))
    assert len(result["productions"]) == 1 and len(result["productions"][0]["lines"]) == 2
    with Session(sales.engine) as session:
        assert session.scalar(select(func.count()).select_from(MesProductionOrder)) == 1
        works = session.scalars(select(MesWorkOrder)).all()
        assert len(works) == 2
        for work in works:
            assert (work.heat_treatment_snapshot or "", work.surface_treatment_snapshot,
                work.product_note) == expected[str(work.source_sales_order_line_id)]
            assert work.note and work.note != work.product_note


def test_append_goods_to_sales_project_keeps_sales_allocation_and_customer(sales, monkeypatch):
    order = approve_order(run(service.create(body(approved(sales)), sales.actor)), sales)
    result = run(service.release(order["id"], release_body(order, sales, "5"), sales.actor))
    project_id = UUID(result["productions"][0]["production_order_id"])
    with Session(sales.engine) as session:
        project = session.get(MesProductionOrder, project_id)
        original_customer = project.customer_id
        body_update = ProductionOrderUpdate(
            org_id=project.org_id, version_no=project.version_no,
            production_order_no=project.production_order_no, project_name=project.project_name,
            customer_id=original_customer, products=[
                WorkOrderCreate(work_order_no="SUPPLEMENT-01", product_item_id=sales.item_id,
                    planned_quantity=2, publish=False),
                WorkOrderCreate(work_order_no="SUPPLEMENT-02", product_item_id=sales.item_id,
                    planned_quantity=3, publish=False),
            ],
        )
    sales.actor.permissions.append("mes:work_order:manage")
    sales.actor.permission_scopes["mes:work_order:manage"] = "organization"
    @asynccontextmanager
    async def production_sessions():
        async with sales.sessions() as session:
            session.exec = session.execute
            yield session

    monkeypatch.setattr(production_module, "get_session_context", production_sessions)

    async def bind_no_drawings(*args):
        return None

    monkeypatch.setattr(production_module, "bind_product_drawings", bind_no_drawings)
    with pytest.raises(AppException, match="项目沿用原订单客户"):
        run(module.production.update_production_order(
            project_id, body_update.model_copy(update={"customer_id": uuid4()}), sales.actor
        ))
    run(module.production.update_production_order(project_id, body_update, sales.actor))

    with Session(sales.engine) as session:
        project = session.get(MesProductionOrder, project_id)
        assert project.source_sales_order_id == UUID(order["id"])
        assert project.customer_id == original_customer
        works = session.scalars(select(MesWorkOrder).where(MesWorkOrder.production_order_id == project_id)).all()
        supplements = [work for work in works if work.source_sales_order_line_id is None]
        assert len(works) == 3
        assert {work.work_order_no: work.planned_quantity for work in supplements} == {
            "SUPPLEMENT-01": 2, "SUPPLEMENT-02": 3,
        }
        assert all(work.status_code == "draft" for work in supplements)
        allocation = session.scalars(select(MesSalesAllocation)).one()
        assert allocation.quantity == 5
        assert allocation.work_order_id in {work.id for work in works if work.source_sales_order_line_id}
        sale = session.get(MesSalesOrderLine, allocation.order_line_id)
        assert sale.quantity == 10 and sale.unit_price == Decimal("12.80")


@pytest.mark.parametrize("imported", [False, True])
def test_reenter_project_after_deleting_all_products(sales, monkeypatch, imported):
    actor = sales.actor
    actor.permissions.append("mes:work_order:manage")
    actor.permission_scopes["mes:work_order:manage"] = "organization"
    monkeypatch.setattr(production_module, "get_session_context", sales.sessions)

    async def no_drawings(*args):
        pass

    monkeypatch.setattr(production_module, "bind_product_drawings", no_drawings)
    body = ProductionOrderCreate(
        org_id=actor.org_id, production_order_no="PO-REENTER", project_name="试制",
        products=[WorkOrderCreate(work_order_no="PO-REENTER-001", product_item_id=sales.item_id,
            planned_quantity=5, publish=False)],
    )
    production = module.production
    old = run(production.create_production_order(body, actor))
    old_project_id = UUID(old["id"])
    old_work_id = UUID(old["work_order_ids"][0])
    with Session(sales.engine) as session:
        old_work = session.get(MesWorkOrder, old_work_id)
        old_work.status_code = "cancelled"
        session.commit()
    with pytest.raises(AppException, match="相同项目编号"):
        run(production.create_production_order(body, actor))

    with Session(sales.engine) as session:
        old_work = session.get(MesWorkOrder, old_work_id)
        old_work.deleted_at, old_work.deleted_by = utc_now(), actor.user_id
        session.commit()
        assert session.get(MesProductionOrder, old_project_id).deleted_at is None
        if imported:
            session.add(MesExternalImportRow(
                org_id=actor.org_id, source_system_key="gendanbao", record_type_key="production_order",
                source_record_no="PO-REENTER", source_file_name="fixture.xlsx", source_file_sha256="0" * 64,
                source_sheet_name="工单", source_row_no=2, source_row_sha256="1" * 64,
                source_values_snapshot={}, production_order_id=old_project_id, created_by=actor.user_id,
            ))
            session.commit()
    if imported:
        with pytest.raises(AppException, match="相同项目编号"):
            run(production.create_production_order(body, actor))
        with Session(sales.engine) as session:
            assert session.get(MesProductionOrder, old_project_id).deleted_at is None
        return

    with pytest.raises(AppException, match="物料不存在"):
        invalid = body.model_copy(update={"products": [body.products[0].model_copy(update={"product_item_id": uuid4()})]})
        run(production.create_production_order(invalid, actor))
    with Session(sales.engine) as session:
        assert session.get(MesProductionOrder, old_project_id).deleted_at is None

    new = run(production.create_production_order(body, actor))
    assert new["id"] != old["id"] and new["work_order_ids"] != old["work_order_ids"]
    with Session(sales.engine) as session:
        old_project = session.get(MesProductionOrder, old_project_id)
        assert old_project.deleted_at and old_project.deleted_by == actor.user_id
        assert session.get(MesWorkOrder, old_work_id).production_order_id == old_project_id
        new_project = session.get(MesProductionOrder, UUID(new["id"]))
        assert new_project.deleted_at is None and new_project.production_order_no == "PO-REENTER"
        assert session.get(MesWorkOrder, UUID(new["work_order_ids"][0])).work_order_no == "PO-REENTER-001"


def adopted_route(sales, quote, operations):
    part_id = uuid4()
    with sales.engine.begin() as connection:
        connection.exec_driver_sql("INSERT INTO mes_cnc_part (id) VALUES (?)", (part_id.hex,))
    with Session(sales.engine) as session:
        snapshot = CncQuote(org_id=sales.user.org_id, part_id=part_id, version_no=1,
            inputs_snapshot={"operations": operations}, created_by=sales.user.user_id)
        session.add(snapshot)
        session.flush()
        line = session.get(MesQuotationLine, UUID(quote["lines"][0]["id"]))
        line.adopted_cnc_quote_id = snapshot.id
        session.add(MesQuotationCnc(org_id=line.org_id, line_id=line.id, part_id=part_id,
            source_hash="test-snapshot", created_by=sales.user.user_id))
        session.commit()
        return snapshot.id, part_id


def test_whole_order_approval_creates_one_draft_batch_and_cannot_duplicate_it(sales):
    sales.body.lines[0].note = "保护外观面"
    quote = approved(sales)
    adopted_route(sales, quote, [dict(name="CNC 粗加工", unit_hours="0.125")])
    second_quote = approved(sales)
    command = body(quote)
    command.lines.append(body(second_quote, is_price_confirmed=True, adjustment_reason="客户调整数量")
        .lines[0].model_copy(update={"quantity": Decimal("6")}))
    order = run(service.create(command, sales.actor))
    sales.catalogue[sales.item_id].item_no = "P1"
    reviewer = NS(**{**vars(sales.actor), "user_id": sales.order_reviewer.user_id,
        "permissions": [*sales.order_reviewer.permissions, "mes:sales_order:release", "mes:work_order:create"],
        "permission_scopes": {**sales.actor.permission_scopes, **sales.order_reviewer.permission_scopes}})
    review = SalesOrderApproval(version_no=order["version_no"], is_auto_generate=True)
    with pytest.raises(AppException, match="权限"):
        run(service.approve(order["id"], review, sales.order_reviewer))
    scoped = NS(**{**vars(reviewer), "permission_scopes": {
        **reviewer.permission_scopes, "mes:sales_order:release": "self"}})
    with pytest.raises(AppException, match="无权"):
        run(service.approve(order["id"], review, scoped))

    result = run(service.approve(order["id"], review, reviewer))
    assert result["status_code"] == "approved"
    assert result["remaining_count"] == 0
    assert result["version_no"] == order["version_no"] + 1
    assert len(result["productions"]) == 1
    assert {Decimal(line["quantity"]) for line in result["productions"][0]["lines"]} == {Decimal(10), Decimal(6)}
    assert {line["status_code"] for line in result["productions"][0]["lines"]} == {"draft"}
    assert {event["action_key"] for event in result["events"]} == {"approve", "release", "confirm"}
    with pytest.raises(AppException, match="版本"):
        run(service.approve(order["id"], review, reviewer))
    with Session(sales.engine) as session:
        assert session.scalar(select(func.count()).select_from(MesProductionOrder)) == 1
        assert session.scalars(select(MesWorkOrder.product_note)).all() == ["保护外观面"] * 2
        assert session.scalar(select(MesWorkOrderOperation.standard_minutes_per_unit)) == Decimal("7.500")


def test_whole_order_approval_rolls_back_and_allows_manual_arrangement(sales, monkeypatch):
    order = run(service.create(body(approved(sales)), sales.actor))
    sales.catalogue[sales.item_id].item_no = "P1"
    reviewer = NS(**{**vars(sales.actor), "user_id": sales.order_reviewer.user_id, "permissions": [*sales.actor.permissions, "mes:sales_order:final_approve"],
        "permission_scopes": {**sales.actor.permission_scopes, "mes:sales_order:final_approve": "organization"}})
    review = SalesOrderApproval(version_no=order["version_no"], is_auto_generate=True)
    original = module.production.create_production_in_session

    async def fail(*args, **kwargs):
        await original(*args, **kwargs)
        raise RuntimeError("工单生成失败")

    monkeypatch.setattr(module.production, "create_production_in_session", fail)
    with pytest.raises(RuntimeError, match="工单生成失败"):
        run(service.approve(order["id"], review, reviewer))
    current = run(service.detail(order["id"], sales.actor))
    assert current["status_code"] == "confirmed"
    assert current["version_no"] == order["version_no"]
    assert current["remaining_count"] == 1
    assert current["productions"] == []
    assert "approve" not in {event["action_key"] for event in current["events"]}
    with Session(sales.engine) as session:
        assert session.scalar(select(func.count()).select_from(MesProductionOrder)) == 0

    result = approve_order(current, sales)
    assert result["status_code"] == "approved"
    assert result["productions"] == []


def test_adopted_process_seeds_editable_operations_and_partial_batch_time(sales):
    quote = approved(sales)
    snapshot_id, part_id = adopted_route(sales, quote, [
        dict(name="CNC 粗加工", unit_hours="0.125", machine="三轴加工中心", note="保留精加工余量"),
        dict(name="终检", unit_hours="0.05", process_type_code="inspection"),
        dict(name="委外氧化", pricing_mode_code="external"),
    ])
    # 后来的核算不应替换已经采用的来源；同零件的重复来源记录不产生重复工序。
    with Session(sales.engine) as session:
        session.add(CncQuote(org_id=sales.user.org_id, part_id=part_id, version_no=2,
            inputs_snapshot={"operations": [dict(name="不应带入的新核算")]}, created_by=sales.user.user_id))
        session.add(MesQuotationCnc(org_id=sales.user.org_id, line_id=UUID(quote["lines"][0]["id"]),
            part_id=part_id, source_hash="duplicate-link", created_by=sales.user.user_id))
        session.commit()
    order = run(service.create(body(quote), sales.actor))
    order = approve_order(order, sales)
    command = release_body(order, sales, quantity="3")
    # 生产安排只需自己的授权范围，不要求另外开放核价金额查询权限。
    actor = NS(**{**vars(sales.actor), "permissions": [p for p in sales.actor.permissions if not p.startswith("mes:quotation:")]})
    result = run(service.release(order["id"], command, actor))
    with Session(sales.engine) as session:
        work = session.scalar(select(MesWorkOrder))
        rows = session.scalars(select(MesWorkOrderOperation).order_by(MesWorkOrderOperation.sequence_no)).all()
        assert work.status_code == "draft"
        assert [r.operation_name_snapshot for r in rows] == ["CNC 粗加工", "终检", "委外氧化"]
        assert [r.operation_no for r in rows] == ["10", "20", "30"]
        assert all(r.planned_quantity == 3 and r.status_code == "draft" for r in rows)
        assert rows[0].standard_minutes_per_unit == Decimal("7.500")
        assert rows[1].is_quality_required and rows[2].standard_minutes_per_unit is None
        assert all(r.process_id is None and r.equipment_id is None and r.assigned_user_id is None for r in rows)
        assert "三轴加工中心" in rows[0].operation_description
        assert "请配置生产工时" in rows[2].operation_description
        assert configuration_plan(rows)[rows[0].id]["planned_duration_minutes"] == 22.5
        rows[0].operation_name_snapshot = "工程调整后的加工"
        session.commit()
    assert run(service.release(order["id"], command, actor))["id"] == result["id"]
    with Session(sales.engine) as session:
        assert session.scalar(select(func.count()).select_from(MesWorkOrderOperation)) == 3
        assert session.scalar(select(MesWorkOrderOperation.operation_name_snapshot)
            .where(MesWorkOrderOperation.sequence_no == 1)) == "工程调整后的加工"
        assert session.get(CncQuote, snapshot_id).inputs_snapshot["operations"][0]["name"] == "CNC 粗加工"


@pytest.mark.parametrize("invalid", ["wrong_org", "wrong_part", "missing_operations"])
def test_inaccessible_or_invalid_adopted_process_rolls_back_release(sales, invalid):
    quote = approved(sales)
    identifier, _ = adopted_route(sales, quote, [dict(name="CNC", unit_hours="0.1")])
    with Session(sales.engine) as session:
        row = session.get(CncQuote, identifier)
        if invalid == "wrong_org": row.org_id = sales.foreign_org
        elif invalid == "wrong_part":
            session.execute(MesQuotationCnc.__table__.update().values(deleted_at=module.utc_now()))
        else: row.inputs_snapshot = {}
        session.commit()
    order = run(service.create(body(quote), sales.actor))
    order = approve_order(order, sales)
    with pytest.raises(AppException, match="工艺快照"):
        run(service.release(order["id"], release_body(order, sales), sales.actor))
    assert not sales.copied
    with Session(sales.engine) as session:
        assert session.scalar(select(func.count()).select_from(MesProductionOrder)) == 0


@pytest.mark.parametrize("snapshot", [{}, [dict(name="", unit_hours="1")],
    [dict(name="CNC", unit_hours="NaN")], [dict(name="CNC", unit_hours="-1")]])
def test_invalid_process_template_is_not_silently_dropped(snapshot):
    with pytest.raises(AppException, match="工艺"):
        production_operations(snapshot, "DRAWING-1")


def test_no_adoption_remains_manual_and_zero_time_is_not_fabricated():
    assert production_operations(None, "P1") == []
    assert production_operations([], "P1") == []
    result = production_operations([dict(name="CNC", unit_hours=0)], "P1")
    assert result[0].standard_minutes_per_unit is None


@pytest.mark.parametrize("rate,expected", [("1", "12.80"), ("0.95", "12.16"), ("0.9", "11.52"),
    ("0.85", "10.88"), ("0.8", "10.24"), ("0.7", "8.96")])
def test_order_discount_is_persisted_without_changing_original_quote(sales, rate, expected):
    quote = approved(sales)
    command = body(quote)
    command.lines[0].discount_rate = Decimal(rate)
    command.lines[0].unit_price = Decimal(expected)
    command.lines[0].is_price_confirmed = True
    command.lines[0].adjustment_reason = "订单折扣"
    result = run(service.create(command, sales.actor))
    assert Decimal(result["lines"][0]["discount_rate"]) == Decimal(rate)
    assert result["lines"][0]["unit_price"] == expected
    assert result["lines"][0]["original_unit_price_snapshot"] == "12.80"
    assert run(quote_service.detail(quote["id"], sales.user))["lines"][0]["unit_price"] == "12.80"


@pytest.mark.parametrize("rate,price,message", [(None, "8.95", "七折"), (Decimal("0.9"), "10", "折扣不一致"),
    (Decimal("0.75"), "9.60", "有效的成交折扣")])
def test_manual_and_tampered_discount_cannot_bypass_floor(sales, rate, price, message):
    command = body(approved(sales))
    command.lines[0].discount_rate, command.lines[0].unit_price = rate, Decimal(price)
    command.lines[0].is_price_confirmed, command.lines[0].adjustment_reason = True, "尝试改价"
    with pytest.raises(AppException, match=message): run(service.create(command, sales.actor))
    assert run(service.page(sales.actor, SalesOrderQuery()))["total"] == 0


def test_discount_floor_applies_to_selected_quantity_tier_and_order_updates(sales):
    quote = tier_quote(sales)
    command = body(quote)
    command.lines[0].quotation_tier_id = UUID(quote["lines"][0]["quantity_tiers"][0]["id"])
    command.lines[0].quantity, command.lines[0].unit_price = Decimal(50), Decimal("5.60")
    command.lines[0].discount_rate = Decimal("0.7")
    command.lines[0].is_price_confirmed, command.lines[0].adjustment_reason = True, "七折成交"
    order = run(service.create(command, sales.actor))
    assert order["lines"][0]["original_unit_price_snapshot"] == "8.00"
    edit = SalesOrderEdit(version_no=order["version_no"], lines=[dict(id=order["lines"][0]["id"],
        quantity=50, unit_price="5.59", due_date="2026-12-01", is_price_confirmed=True, adjustment_reason="手动改价")])
    with pytest.raises(AppException, match="七折"): run(service.update(order["id"], edit, sales.actor))
    edit.lines[0].unit_price, edit.lines[0].discount_rate = Decimal("7.20"), Decimal("0.9")
    updated = run(service.update(order["id"], edit, sales.actor))
    assert Decimal(updated["lines"][0]["discount_rate"]) == Decimal("0.9")


def test_discount_cent_rounding_never_drops_below_floor():
    assert discounted_price(Decimal("0.03"), Decimal("0.7")) == Decimal("0.03")
    assert discounted_price(Decimal("1.01"), Decimal("0.95")) == Decimal("0.96")


def test_engineering_receives_matching_history_without_mutating_saved_quote(sales):
    previous = approved(sales)
    current = submit(sales)
    loaded = run(quote_service.detail(current["id"], sales.user))
    reference = loaded["lines"][0]["historical_reference"]
    assert reference["quote_no"] == previous["quote_no"] and reference["is_compatible"]
    assert reference["unit_price"] == "12.80"
    assert loaded["lines"][0]["unit_price"] is None
    # 不向无工程报价范围的业务人员泄露历史参考价格。
    actor = NS(**{**vars(sales.user), "permission_scopes": {**sales.user.permission_scopes, "mes:quotation:price": "self"}, "user_id": sales.reviewer.user_id})
    assert "historical_reference" not in run(quote_service.detail(current["id"], actor))["lines"][0]


def test_reorders_reuse_engineering_history_route_through_work_order_creation(sales):
    sales.body.lines[0].drawing_revision = "A"
    previous = approved(sales)
    with Session(sales.engine) as session:
        process = MesProcess(org_id=sales.user.org_id, process_no="GY01", process_name="CNC加工", created_by=sales.user.user_id)
        session.add(process)
        session.commit()
        process_id = process.id
    snapshot_id, part_id = adopted_route(sales, previous, [dict(name="CNC加工", process_id=str(process_id), unit_hours="0.125")])
    sales.body.lines[0].quantity = Decimal(20)
    current = submit(sales)
    line = current["lines"][0]
    assert not line["historical_reference"]["is_compatible"]
    assert line["historical_route"]["operation_names"] == ["CNC加工"]
    assert line["adopted_cnc_quote_id"] is None

    selected = dict(id=line["id"], quoted_material="AL6082", weight_kg="0.5", unit_price="13.00",
                    historical_route_line_id=line["historical_route"]["quotation_line_id"])
    saved = run(quote_service.engineering(current["id"], EngineeringBody(version_no=current["version_no"], lines=[selected]), sales.user))
    assert saved["lines"][0]["adopted_cnc_quote_id"] == str(snapshot_id)
    assert any(event["action_key"] == "reuse_route" and previous["quote_no"] in event["note"] for event in saved["events"])
    selected.pop("historical_route_line_id")
    selected["unit_price"] = "13.20"
    saved = run(quote_service.engineering(current["id"], EngineeringBody(version_no=saved["version_no"], lines=[selected]), sales.user, submit=True))
    assert saved["lines"][0]["adopted_cnc_quote_id"] == str(snapshot_id)
    reviewed = run(quote_service.approve(saved["id"], approval(saved), sales.reviewer))
    quoted = final_approval(submit_final_review(reviewed, sales.user), sales.final)
    order_body = body(quoted)
    order_body.lines[0].quantity = Decimal("20")
    order_body.lines[0].unit_price = Decimal("13.20")
    order = approve_order(run(service.create(order_body, sales.actor)), sales)
    actor = NS(**{**vars(sales.actor), "permissions": [p for p in sales.actor.permissions if not p.startswith("mes:quotation:")]})
    run(service.release(order["id"], release_body(order, sales), actor))
    with Session(sales.engine) as session:
        operation = session.scalar(select(MesWorkOrderOperation))
        assert operation.process_id == process_id
        assert operation.standard_minutes_per_unit == Decimal("7.500")
        assert operation.planned_quantity == Decimal(5)
        assert session.scalar(select(func.count()).select_from(MesQuotationCnc).where(MesQuotationCnc.part_id == part_id)) == 1


def test_historical_route_rejects_different_revision_and_hidden_origin(sales):
    sales.body.lines[0].drawing_revision = "A"
    previous = approved(sales)
    adopted_route(sales, previous, [dict(name="CNC加工", unit_hours="0.125")])
    sales.body.lines[0].drawing_revision = "B"
    current = submit(sales)
    assert "historical_route" not in current["lines"][0]
    line = dict(id=current["lines"][0]["id"], quoted_material="AL6082", unit_price="12.80",
                historical_route_line_id=previous["lines"][0]["id"])
    with pytest.raises(AppException, match="历史工艺来源"):
        run(quote_service.engineering(current["id"], EngineeringBody(version_no=current["version_no"], lines=[line]), sales.user))

    sales.body.lines[0].drawing_revision = "A"
    current = submit(sales)
    line["id"] = current["lines"][0]["id"]
    with Session(sales.engine) as session:
        session.get(MesQuotation, UUID(previous["id"])).created_by = sales.reviewer.user_id
        session.commit()
    actor = NS(**{**vars(sales.user), "permission_scopes": {**sales.user.permission_scopes, "mes:quotation:price": "self"}})
    with pytest.raises(AppException, match="历史工艺来源"):
        run(quote_service.engineering(current["id"], EngineeringBody(version_no=current["version_no"], lines=[line]), actor))


def test_history_prefers_comparable_quote_and_matches_quantity_tier(sales):
    matched = tier_quote(sales)
    sales.body.lines[0].quantity_tiers = []
    other = approved(sales)
    with Session(sales.engine) as session:
        row = session.get(MesQuotationLine, UUID(other["lines"][0]["id"]))
        row.drawing_revision = "B"
        session.commit()
    sales.body.lines[0].quantity = Decimal(50)
    current = submit(sales)
    reference = run(quote_service.detail(current["id"], sales.user))["lines"][0]["historical_reference"]
    assert reference["quote_no"] == matched["quote_no"] and reference["is_compatible"]
    assert Decimal(reference["unit_price"]) == 8 and Decimal(reference["quantity"]) == 50


@pytest.mark.parametrize("field,value", [("drawing_revision", "B"), ("customer_material", "钢"),
    ("surface_treatment", "氧化"), ("quantity", Decimal(99)), ("unit_name", "kg")])
def test_history_differences_are_reference_only(sales, field, value):
    approved(sales)
    setattr(sales.body.lines[0], field, value)
    current = submit(sales)
    reference = run(quote_service.detail(current["id"], sales.user))["lines"][0]["historical_reference"]
    assert not reference["is_compatible"]


@pytest.mark.parametrize("field,value", [("currency", "USD"), ("customer_id", None), ("org_id", None)])
def test_history_isolates_customer_and_org_and_does_not_convert_currency(sales, field, value):
    previous = approved(sales)
    with Session(sales.engine) as session:
        row = session.get(MesQuotation, UUID(previous["id"]))
        setattr(row, field, value or (sales.outside_id if field == "customer_id" else sales.foreign_org))
        session.commit()
    current = submit(sales)
    reference = run(quote_service.detail(current["id"], sales.user))["lines"][0].get("historical_reference")
    if field == "currency": assert reference and not reference["is_compatible"]
    else: assert reference is None


def test_historical_price_checks_source_scope_independently_of_current_quote(sales):
    previous = approved(sales)
    with Session(sales.engine) as session:
        row = session.get(MesQuotation, UUID(previous["id"]))
        row.created_by = sales.reviewer.user_id
        session.commit()
    current = submit(sales)
    actor = NS(**{**vars(sales.user), "permission_scopes": {**sales.user.permission_scopes, "mes:quotation:price": "self"}})
    line = run(quote_service.detail(current["id"], actor))["lines"][0]
    assert "historical_reference" not in line


@pytest.mark.parametrize("model", [MesQuotation, MesQuotationLine])
def test_deleted_history_is_not_suggested(sales, model):
    previous = approved(sales)
    identifier = previous["id"] if model is MesQuotation else previous["lines"][0]["id"]
    with Session(sales.engine) as session:
        session.get(model, UUID(identifier)).deleted_at = module.utc_now()
        session.commit()
    current = submit(sales)
    assert "historical_reference" not in run(quote_service.detail(current["id"], sales.user))["lines"][0]


def test_quote_hours_times_batch_quantity_cannot_overflow_production_plan():
    with pytest.raises(AppException, match="超过10年"):
        production_operations([dict(name="CNC", unit_hours="1000")], "P1", Decimal(100))


def test_release_rolls_back_project_and_allocation_on_failure(sales, monkeypatch):
    order = run(service.create(body(approved(sales)), sales.actor))
    order = approve_order(order, sales)
    original = module.production.create_production_in_session
    async def fail(*args, **kwargs):
        await original(*args, **kwargs)
        raise RuntimeError("模拟工单创建中途失败")
    monkeypatch.setattr(module.production, "create_production_in_session", fail)
    with pytest.raises(RuntimeError): run(service.release(order["id"], release_body(order, sales), sales.actor))
    assert run(service.detail(order["id"], sales.actor))["lines"][0]["remaining_quantity"] == "10.000"
    with Session(sales.engine) as session:
        assert session.scalar(select(func.count()).select_from(MesProductionOrder)) == 0


def test_cancelled_work_restores_remaining_quantity_and_order_cancel_has_guard(sales):
    order = run(service.create(body(approved(sales)), sales.actor))
    order = approve_order(order, sales)
    order = run(service.release(order["id"], release_body(order, sales), sales.actor))
    cancel = SalesOrderCommand(version_no=order["version_no"], note="客户取消")
    with pytest.raises(AppException, match="生产安排"): run(service.cancel(order["id"], cancel, sales.actor))
    with Session(sales.engine) as session:
        work = session.scalar(select(MesWorkOrder)); work.status_code = "cancelled"; session.commit()
    assert run(service.detail(order["id"], sales.actor))["lines"][0]["remaining_quantity"] == "10.000"
    assert run(service.cancel(order["id"], cancel, sales.actor))["status_code"] == "cancelled"


def tier_quote(sales):
    sales.body.lines[0].quantity_tiers = [Decimal("50"), Decimal("100")]
    quote = submit(sales)
    line = quote["lines"][0]
    engineering = EngineeringBody(version_no=quote["version_no"], lines=[dict(id=line["id"],
        quoted_material="AL6082", weight_kg="0.5", unit_price="12.80", quantity_tiers=[
            dict(id=tier["id"], unit_price="8" if Decimal(tier["quantity"]) == 50 else "7", calculation_note="内部核算依据")
            for tier in line["quantity_tiers"]])])
    quote = run(quote_service.engineering(quote["id"], engineering, sales.user, submit=True))
    first_review = run(quote_service.approve(quote["id"], approval(quote), sales.reviewer))
    return final_approval(submit_final_review(first_review, sales.user), sales.final)


def test_quantity_tiers_are_individually_priced_and_selected_for_customer_order(sales):
    quote = tier_quote(sales)
    tier = quote["lines"][0]["quantity_tiers"][0]
    command = body(quote)
    command.lines[0].quotation_tier_id = UUID(tier["id"])
    command.lines[0].quantity, command.lines[0].unit_price = Decimal("50"), Decimal("8")
    order = run(service.create(command, sales.actor))
    line = order["lines"][0]
    assert line["quantity"] == "50.000" and line["original_unit_price_snapshot"] == "8.00"
    assert line["quoted_quantity_snapshot"] == "50.000" and line["quotation_tier_id"] == tier["id"]
    assert quote["lines"][0]["unit_price"] == "12.80"
    book = load_workbook(BytesIO(workbook(quote)))
    # 当前英文模板从第 13 行开始，明细之后还包含合计和签名。
    assert [book.active.cell(13, col).value for col in (6, 8, 10)] == [10, 50, 100]
    assert book.active["F16"].value not in (10, 50, 100)
    assert "内部核算依据" not in str(list(book.active.values))


def test_incomplete_or_forged_tiers_cannot_submit_and_nothing_is_saved(sales):
    sales.body.lines[0].quantity_tiers = [Decimal("50")]
    quote = submit(sales); line = quote["lines"][0]
    request = EngineeringBody(version_no=quote["version_no"], lines=[dict(id=line["id"], quoted_material="AL", weight_kg="0.5", unit_price="9",
        quantity_tiers=[dict(id=line["quantity_tiers"][0]["id"], unit_price=None)])])
    with pytest.raises(AppException, match="数量档"):
        run(quote_service.engineering(quote["id"], request, sales.user, submit=True))
    loaded = run(quote_service.detail(quote["id"], sales.user))
    assert loaded["status_code"] == "pending" and loaded["lines"][0]["unit_price"] is None
    request.lines[0].quantity_tiers[0].id = uuid4()
    with pytest.raises(AppException, match="数量档"):
        run(quote_service.engineering(quote["id"], request, sales.user))


def test_tier_validation_and_revision_preserve_separate_sources(sales):
    with pytest.raises(ValidationError):
        sales.body.model_validate({**sales.body.model_dump(), "lines": [{**sales.body.lines[0].model_dump(), "quantity_tiers": ["10"]}]})
    with pytest.raises(ValidationError):
        sales.body.model_validate({**sales.body.model_dump(), "lines": [{**sales.body.lines[0].model_dump(), "quantity_tiers": [1,2,3,4,5]}]})
    quote = tier_quote(sales)
    revision = run(quote_service.revise(quote["id"], QuotationCommand(version_no=quote["version_no"], note="客户改图"), sales.user))
    assert revision["revision"] == 2 and revision["status_code"] == "draft"
    assert revision["lines"][0]["lead_days"] is None
    assert revision["lines"][0]["quantity_tiers"][0]["id"] != quote["lines"][0]["quantity_tiers"][0]["id"]
    assert revision["lines"][0]["quantity_tiers"][0]["unit_price"] == "8.00"
    assert run(quote_service.detail(quote["id"], sales.user))["status_code"] == "quoted"


def test_history_only_returns_approved_authorized_matching_prices(sales):
    quote = tier_quote(sales)
    submit(sales)  # 未审批的同图号询价不出现在参考记录
    history = run(quote_service.historical_prices(sales.user, "p1", sales.customer_id))
    assert history["total"] == 1
    assert history["items"][0]["quote_no"] == quote["quote_no"]
    assert len(history["items"][0]["quantity_tiers"]) == 2
    scoped = NS(**{**vars(sales.reviewer), "permission_scopes": {**sales.reviewer.permission_scopes, "mes:quotation:price": "self"}})
    assert run(quote_service.historical_prices(scoped, "P1"))["total"] == 0
    assert run(quote_service.historical_prices(sales.user, "P1", sales.outside_id))["total"] == 0
    reader = NS(**{**vars(sales.user), "permissions": ["mes:quotation:list"]})
    with pytest.raises(AppException): run(quote_service.historical_prices(reader, "P1"))


def test_order_permissions_do_not_grant_engineering_notes_or_unrelated_files(sales):
    quote = approved(sales)
    order = run(service.create(body(quote), sales.actor))
    from app.modules.mes.quotation_service import file_access
    actor = NS(**{**vars(sales.actor), "permissions": ["mes:sales_order:list"]})
    async def allowed(identifier):
        async with sales.sessions() as session: return await file_access(session, actor, UUID(identifier))
    assert run(allowed(quote["lines"][0]["id"])) is True
    unrelated = approved(sales)
    assert run(allowed(unrelated["lines"][0]["id"])) is False
    assert "engineering_note" not in order["lines"][0]


def test_order_edits_keep_original_quote_price_and_audited_changes(sales):
    order = run(service.create(body(approved(sales)), sales.actor))
    order = approve_order(order, sales)
    edit = SalesOrderEdit(version_no=order["version_no"], customer_po_no="CUSTOMER-02", note="调整成交",
        lines=[dict(id=line["id"], quantity="6", unit_price="11", due_date="2026-12-03") for line in order["lines"]])
    with pytest.raises(AppException, match="调整原因"):
        run(service.update(order["id"], edit, sales.actor))
    edit.lines[0].is_price_confirmed, edit.lines[0].adjustment_reason = True, "客户确认新的成交价"
    updated = run(service.update(order["id"], edit, sales.actor))
    assert updated["status_code"] == "confirmed"
    assert updated["lines"][0]["quantity"] == "6.000"
    assert updated["lines"][0]["original_unit_price_snapshot"] == "12.80"
    assert updated["lines"][0]["unit_price"] == "11.00"
    assert any(event["action_key"] == "update" and "12.80" in event["note"] for event in updated["events"])
    with pytest.raises(AppException, match="版本"):
        run(service.update(order["id"], edit, sales.actor))
    with pytest.raises(AppException, match="先审核"):
        run(service.release(order["id"], release_body(updated, sales, "3"), sales.actor))
    reviewed = approve_order(updated, sales)
    released = run(service.release(order["id"], release_body(reviewed, sales, "3"), sales.actor))
    edit.version_no = released["version_no"]
    with pytest.raises(AppException, match="锁定"):
        run(service.update(order["id"], edit, sales.actor))


def test_order_source_product_and_quantity_cannot_be_replaced_in_work_order_editor(sales, monkeypatch):
    from contextlib import asynccontextmanager
    from app.modules.mes import order_service as order_module
    from app.modules.mes.schemas import WorkOrderUpdate
    order = run(service.create(body(approved(sales)), sales.actor))
    order = approve_order(order, sales)
    result = run(service.release(order["id"], release_body(order, sales), sales.actor))
    work_id = UUID(result["productions"][0]["lines"][0]["work_order_id"])
    @asynccontextmanager
    async def sessions():
        async with sales.sessions() as adapter:
            async def execute(statement): return adapter.session.execute(statement)
            adapter.exec = execute
            yield adapter
    monkeypatch.setattr(order_module, "get_session_context", sessions)
    actor = NS(**{**vars(sales.actor), "permissions": [*sales.actor.permissions, "mes:work_order:manage"],
        "permission_scopes": {**sales.actor.permission_scopes, "mes:work_order:manage": "organization"}})
    update = WorkOrderUpdate(org_id=actor.org_id, work_order_no="PO", product_item_id=sales.item_id,
        planned_quantity="9", version_no=1, publish=False, operations=[])
    with pytest.raises(AppException, match="不能直接更换"):
        run(order_module.order_service.update(work_id, update, actor))


def test_production_defaults_match_item_and_unit_without_creating_records(sales):
    order = run(service.create(body(approved(sales)), sales.actor))
    order = approve_order(order, sales)
    sales.catalogue[sales.item_id].item_no = "p1"
    defaults = run(service.production_defaults(order["id"], sales.actor))
    row = defaults["lines"][0]
    assert row["product_item_id"] == str(sales.item_id) and row["unit_name"] == "件"
    assert row["is_create_product"] is False and row["match_source"] == "drawing_no"
    assert sales.created_items == []
    with Session(sales.engine) as session:
        assert session.scalar(select(func.count()).select_from(MesProductionOrder)) == 0


def test_missing_product_is_created_only_on_release_and_reused_across_orders(sales):
    sales.actor.permissions.append("inventory_product:create")
    quote = approved(sales)
    first = run(service.create(body(quote), sales.actor))
    first = approve_order(first, sales)
    defaults = run(service.production_defaults(first["id"], sales.actor))["lines"][0]
    assert defaults["is_create_product"] is True and defaults["unit_code"] == "piece"
    assert defaults["item_no"] == "P1" and sales.created_items == []
    def auto(order):
        return SalesReleaseBody(version_no=order["version_no"], idempotency_key=str(uuid4()), is_unit_confirmed=True,
            lines=[dict(order_line_id=order["lines"][0]["id"], quantity="5", is_create_product=True, product_unit_code="piece")])
    result = run(service.release(first["id"], auto(first), sales.actor))
    assert len(sales.created_items) == 1
    second = run(service.create(body(quote), sales.actor))
    second = approve_order(second, sales)
    reused = run(service.production_defaults(second["id"], sales.actor))["lines"][0]
    assert reused["match_source"] == "catalog" and reused["product_item_id"] == str(sales.created_items[0].id)
    run(service.release(second["id"], auto(second), sales.actor))
    assert len(sales.created_items) == 1
    assert len(result["productions"]) == 1


def test_auto_product_cannot_change_known_unit_and_requires_creation_permission(sales):
    order = run(service.create(body(approved(sales)), sales.actor))
    order = approve_order(order, sales)
    command = SalesReleaseBody(version_no=order["version_no"], idempotency_key=str(uuid4()), is_unit_confirmed=True,
        lines=[dict(order_line_id=order["lines"][0]["id"], quantity="5", is_create_product=True, product_unit_code="kg")])
    with pytest.raises(AppException, match="单位"): run(service.release(order["id"], command, sales.actor))
    command.lines[0].product_unit_code = "piece"
    with pytest.raises(AppException, match="权限"): run(service.release(order["id"], command, sales.actor))
    assert sales.created_items == []
    defaults = run(service.production_defaults(order["id"], sales.actor))["lines"][0]
    assert defaults["can_create"] is False


def test_auto_product_rows_roll_back_when_production_creation_fails(sales, monkeypatch):
    sales.actor.permissions.append("inventory_product:create")
    order = run(service.create(body(approved(sales)), sales.actor))
    order = approve_order(order, sales)
    async def fail(*args, **kwargs): raise RuntimeError("生产创建失败")
    monkeypatch.setattr(module.production, "create_production_in_session", fail)
    command = SalesReleaseBody(version_no=order["version_no"], idempotency_key=str(uuid4()), is_unit_confirmed=True,
        lines=[dict(order_line_id=order["lines"][0]["id"], quantity="5", is_create_product=True, product_unit_code="piece")])
    with pytest.raises(RuntimeError): run(service.release(order["id"], command, sales.actor))
    assert len(sales.created_items) == 1
    with Session(sales.engine) as session:
        from sqlalchemy import text
        assert session.execute(text("select count(*) from md_item")).scalar_one() == 1  # only original fixture item
        assert session.scalar(select(func.count()).select_from(MesSalesProduction)) == 0


def test_manual_production_creates_reuses_and_rolls_back_new_items(sales, monkeypatch):
    from app.modules.mes import production_items
    from sqlalchemy import text

    actor = sales.actor
    actor.permissions.append("inventory_product:create")

    @asynccontextmanager
    async def sessions():
        async with sales.sessions() as session:
            session.exec = session.execute
            yield session

    async def units(*args):
        return {"md_unit": [{"item_code": "piece"}]}

    async def ensure(session, **kwargs):
        item = await module.ensure_active_item(session, **kwargs)
        item.specification = kwargs["specification"]
        return item

    async def no_drawings(*args):
        pass

    monkeypatch.setattr(production_module, "get_session_context", sessions)
    monkeypatch.setattr(production_module, "bind_product_drawings", no_drawings)
    monkeypatch.setattr(production_items.dictionaries, "options_in_session", units)
    monkeypatch.setattr(production_items, "ensure_active_item", ensure)
    draft = dict(item_no="NEW-01", item_name="定位板", unit_code="piece", specification="A")
    def order(number, work_numbers, item=draft):
        return ProductionOrderCreate(org_id=actor.org_id, production_order_no=number, project_name="试制",
            products=[WorkOrderCreate(work_order_no=no, new_product=item, planned_quantity=2, publish=False)
                for no in work_numbers])

    result = run(production_module.service.create_production_order(order("MANUAL-1", ["W-1", "W-2"]), actor))
    assert len(sales.created_items) == 1
    with Session(sales.engine) as session:
        works = session.scalars(select(MesWorkOrder).where(MesWorkOrder.production_order_id == UUID(result["id"]))).all()
        assert len(works) == 2 and {work.product_item_id for work in works} == {sales.created_items[0].id}
    with pytest.raises(AppException, match="工单号"):
        run(production_module.service.create_production_order(
            order("MANUAL-2", ["W-1"], dict(draft, item_no="NEW-02", item_name="支架")), actor))
    with Session(sales.engine) as session:
        assert session.execute(text("select count(*) from md_item")).scalar_one() == 2
        assert session.scalar(select(func.count()).select_from(MesProductionOrder)) == 1
    actor.permissions.remove("inventory_product:create")
    with pytest.raises(AppException, match="新增物料权限"):
        run(production_module.service.create_production_order(
            order("MANUAL-3", ["W-3"], dict(draft, item_no="NEW-03", item_name="轴套")), actor))
    with pytest.raises(AppException, match="计量单位"):
        run(production_module.service.create_production_order(
            order("MANUAL-4", ["W-4"], dict(draft, item_no="NEW-04", unit_code="unknown")), actor))


def test_defaults_keep_confirmed_previous_product_and_reject_ambiguous_item_numbers(sales):
    order = run(service.create(body(approved(sales)), sales.actor))
    order = approve_order(order, sales)
    released = run(service.release(order["id"], release_body(order, sales), sales.actor))
    previous = run(service.production_defaults(order["id"], sales.actor))["lines"][0]
    assert previous["match_source"] == "previous" and previous["product_item_id"] == str(sales.item_id)
    other = run(service.create(body(approved(sales)), sales.actor))
    other = approve_order(other, sales)
    for number in ("P1", "p1"):
        identifier = uuid4(); sales.catalogue[identifier] = NS(id=identifier, item_no=number, item_name="连接板", unit_code="piece")
    ambiguous = run(service.production_defaults(other["id"], sales.actor))["lines"][0]
    assert ambiguous["match_status"] == "ambiguous" and ambiguous["is_create_product"] is False


@pytest.mark.parametrize("weight", ["0.1", None])
def test_manual_cost_to_unconfigured_production(sales, weight):
    quote = submit(sales)
    inputs = dict(shape="block", length_mm=100, width_mm=50, height_mm=10,
                  density="2.8", price_per_kg=20, minutes=6, hourly_rate=100)
    payload = dict(id=quote["lines"][0]["id"], quoted_material="AL6082", weight_kg=weight,
                   manual_cost=inputs, unit_price="0.01")
    saved = run(quote_service.engineering(quote["id"], EngineeringBody(
        version_no=quote["version_no"], lines=[payload]), sales.user))
    line = saved["lines"][0]
    assert Decimal(line["unit_price"]) == Decimal("12.80")
    assert line["manual_cost"]["minutes"] == "6"
    assert not line["adopted_cnc_quote_id"]
    quote = run(quote_service.command(saved["id"], "finish", QuotationCommand(
        version_no=saved["version_no"]), sales.user))
    first = run(quote_service.approve(quote["id"], approval(quote), sales.reviewer))
    quote = final_approval(submit_final_review(first, sales.user), sales.final)
    order = approve_order(run(service.create(body(quote), sales.actor)), sales)
    run(service.release(order["id"], release_body(order, sales), sales.actor))
    with Session(sales.engine) as session:
        work = session.scalar(select(MesWorkOrder))
        assert work.material_name_snapshot == "AL6082"
        assert work.status_code == "draft"
        assert "100 × 50 × 10 mm" in work.process_requirement_snapshot
        assert "6 分钟/件" in work.process_requirement_snapshot
        assert ("单件净重待确认" if weight is None else "单件净重 0.1") in work.process_requirement_snapshot
        assert "None kg" not in work.process_requirement_snapshot
        assert session.scalar(select(MesWorkOrderOperation)) is None


def test_quote_materials_reach_draft_without_prices_or_auto_purchase(sales):
    quote = submit(sales)
    params = dict(shape="round", diameter_mm=20, length_mm=50, density=2.8, price_per_kg=20)
    rows = [dict(quantity=10, costs=dict(casting="2.80"))]
    cost = dict(mode="process", parameters=params, rows=rows,
        components=[dict(name="轴", material="钢", drawing_no="C1", usage=2, parameters=params, rows=rows)],
        additional_materials=[dict(name="螺母", unit_name="个", usage=9, unit_price="0.1")])
    request = EngineeringBody(version_no=quote["version_no"], lines=[dict(
        id=quote["lines"][0]["id"], quoted_material="AL6082", weight_kg="0.2", manual_cost=cost)])
    reviewed = run(quote_service.engineering(quote["id"], request, sales.user, submit=True))
    first = run(quote_service.approve(quote["id"], approval(reviewed), sales.reviewer))
    final = final_approval(submit_final_review(first, sales.user), sales.final)
    command = body(final)
    command.lines[0].unit_price = Decimal(final["lines"][0]["unit_price"])
    order = approve_order(run(service.create(command, sales.actor)), sales)
    run(service.release(order["id"], release_body(order, sales), sales.actor))
    with Session(sales.engine) as session:
        main, component, extra = session.scalar(select(MesWorkOrder)).cutting_materials_snapshot
        assert main["material"] == "AL6082"
        assert main["specification"] == component["specification"] == "Φ20 × 50 mm"
        assert (component["drawing_no"], component["material"], Decimal(component["usage"])) == ("C1", "钢", 2)
        assert (extra["material"], extra["unit_name"], Decimal(extra["usage"])) == ("螺母", "个", 9)
        assert "price" not in str([main, component, extra])
        assert session.scalar(select(MesWorkOrderOperation)) is None


def test_matching_units_do_not_require_legacy_checkbox_and_material_reaches_production(sales):
    order = run(service.create(body(approved(sales)), sales.actor))
    order = approve_order(order, sales)
    command = release_body(order, sales)
    command.is_unit_confirmed = False
    defaults = run(service.production_defaults(order["id"], sales.actor))["lines"][0]
    assert defaults["material"] == "AL6082" and defaults["order_unit_code"] == "piece"
    result = run(service.release(order["id"], command, sales.actor))
    assert len(result["productions"]) == 1
    with Session(sales.engine) as session:
        work = session.scalar(select(MesWorkOrder))
        assert "加工材料 AL6082" in work.note


def test_genuinely_different_units_cannot_be_bypassed_by_legacy_confirmation(sales):
    order = run(service.create(body(approved(sales)), sales.actor))
    order = approve_order(order, sales)
    sales.catalogue[sales.item_id].item_no = "P1"
    sales.catalogue[sales.item_id].unit_code = "kg"
    defaults = run(service.production_defaults(order["id"], sales.actor))["lines"][0]
    assert defaults["match_status"] == "unit_mismatch"
    assert defaults["product_item_id"] == str(sales.item_id)
    assert defaults["unit_name"] == "千克" and defaults["order_unit_code"] == "piece"
    with pytest.raises(AppException, match="不一致"):
        run(service.release(order["id"], release_body(order, sales), sales.actor))
    with Session(sales.engine) as session:
        assert session.scalar(select(func.count()).select_from(MesProductionOrder)) == 0


def test_order_todo_and_alerts_follow_latest_submission_and_approval(sales, monkeypatch):
    from app.modules.mes import todos
    monkeypatch.setattr(todos, "get_session_context", sales.sessions)
    order = run(service.create(body(approved(sales)), sales.actor))
    reviewer = sales.order_reviewer
    own = NS(**{**vars(reviewer), "user_id": sales.actor.user_id})
    restricted = NS(**{**vars(reviewer), "permission_scopes": {
        **reviewer.permission_scopes, "mes:sales_order:final_approve": "self"}})
    for user in (own, restricted, sales.actor):
        assert not run(todos.load_orders(user, 20)).items

    page = run(todos.search_orders(reviewer, order["order_no"], 20))
    assert page.total == 1 and run(todos.search_orders(reviewer, "missing", 20)).total == 0
    first = sales.notifications.await_args.kwargs
    assert first["recipients"] == first["recipient_limit"] == [reviewer.user_id]
    assert first["redirect_url"] == page.items[0].path == f"/mes/sales-orders?order_id={order['id']}&mode=approve"
    editor = NS(**{**vars(sales.actor), "user_id": sales.final.user_id})
    edit = SalesOrderEdit(version_no=order["version_no"], note="调整", lines=[
        dict(id=line["id"], quantity=line["quantity"], unit_price=line["unit_price"], due_date="2026-12-03")
        for line in order["lines"]])
    updated = run(service.update(order["id"], edit, editor))
    sales.candidates.append(editor)
    second = sales.notifications.await_args.kwargs
    assert first["event_key"] != second["event_key"] and run(todos.load_orders(reviewer, 20)).total == 1
    run(service.approve(order["id"], SalesOrderApproval(version_no=updated["version_no"]), reviewer))
    assert not run(todos.load_orders(reviewer, 20)).items
    result = sales.notifications.await_args.kwargs
    assert result["recipients"] == result["recipient_limit"] == [editor.user_id]
    assert result["payload"]["title"] == "客户订单审核通过" and result["redirect_url"].endswith(order["id"])


def test_cancel_order_removes_todo_and_retains_history(sales, monkeypatch):
    from app.modules.mes import todos
    monkeypatch.setattr(todos, "get_session_context", sales.sessions)
    order = run(service.create(body(approved(sales)), sales.actor))
    run(service.cancel(order["id"], SalesOrderCommand(version_no=order["version_no"], note="取消"), sales.actor))
    assert run(todos.load_orders(sales.order_reviewer, 20)).total == 0
    sales.notifications.assert_awaited_once()


def test_multiple_requested_fees_order_selection(sales):
    sales.body.lines[0].requested_item_codes = ["tooling", "inspection"]
    quote = submit(sales)
    line = quote["lines"][0]
    assert len(line["requested_items"]) == 2
    fees = [dict(item_code="tooling", amount="200"), dict(item_code="inspection", amount="30")]
    engineering = EngineeringBody(version_no=quote["version_no"], lines=[dict(id=line["id"],
        quoted_material="AL6082", weight_kg="0.5", unit_price="12.80", fees=fees)])
    quote = run(quote_service.engineering(quote["id"], engineering, sales.user, submit=True))
    first = run(quote_service.approve(quote["id"], approval(quote), sales.reviewer))
    quote = final_approval(submit_final_review(first, sales.user,
        additional_items=[dict(line_id=line["id"], **fee) for fee in fees]), sales.final)
    sheet = load_workbook(BytesIO(workbook(quote))).active
    assert {sheet["F12"].value, sheet["G12"].value} == {"Tooling Cost", "Inspection Cost"}
    assert sheet["F13"].value + sheet["G13"].value == 230
    for codes, expected in [(["tooling", "inspection"], "230.00"), (["inspection"], "30.00"), ([], "0.00")]:
        order = run(service.create(body(quote, additional_item_codes=codes), sales.actor))
        assert order["additional_amount"] == expected
        assert {i["item_code"] for i in order["lines"][0]["additional_items"]} == set(codes)
