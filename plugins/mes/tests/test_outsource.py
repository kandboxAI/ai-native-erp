"""委外下单及库存边界，内存事务。"""
import asyncio
from decimal import Decimal
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from sqlalchemy.orm import Session

from app.core.exceptions import AppException
from app.modules.mes import outsource_service as service
from app.modules.mes.archive_models import MesProcess
from app.modules.mes.models import MesWorkOrder, MesWorkOrderOperation
from test_purchase import store


@pytest.mark.parametrize("whole", [True, False])
@pytest.mark.parametrize("supply", ["supplier", "provided", "agency"])
def test_outsource_order(store, monkeypatch, whole, supply):
    user = store.user
    with Session(store.engine) as session:
        process = MesProcess(org_id=user.org_id, process_name="全工序委外", process_no="WW",
            execution_kind_code="external", processing_type_code="outsourced", is_equipment_required=False)
        session.add(process)
        order = session.get(MesWorkOrder, store.order.id)
        order.processing_type_code = "outsourced" if whole else "in_house"
        task = session.get(MesWorkOrderOperation, store.task.id)
        task.process_id, task.purchase_kind_key, task.is_quality_required = process.id, None, False
        session.commit()
    monkeypatch.setattr(service, "get_session_context", store.sessions)
    monkeypatch.setattr(service, "active_supplier_name", AsyncMock(return_value="甲厂"))
    monkeypatch.setattr(service, "supplier_options", AsyncMock(return_value=[]))
    monkeypatch.setattr(service.stock, "list_stock_warehouses", AsyncMock(return_value=[
        dict(id=store.warehouse, org_id=user.org_id, warehouse_no="HQ-01")]))
    body = service.OrderInput(version_no=store.task.version_no, supplier_id=uuid4(), unit_price="10.25",
        supply_key=supply, expected_on="2027-01-01", receipt_warehouse_id=store.warehouse if whole else None,
        **(dict(issue_warehouse_id=store.warehouse, material_item_id=store.body.lines[0].item_id,
                material_quantity=10) if supply == "provided" else
           dict(agency_material_name="铝板", agency_specification="62×42×12 mm", agency_unit="kg",
                material_quantity="1.005", agency_unit_price="3.00") if supply == "agency" else {}))

    async def run():
        async with store.sessions() as session:
            assert await service.repo.suggested_process(session, user.org_id)
            assert not await service.repo.suggested_process(session, uuid4())
        demand, = (await service.listing(user))["items"]
        assert demand["is_whole"] == whole and not demand["ticket"]
        if whole:
            with pytest.raises(AppException):
                await service.place(store.task.id, body.model_copy(update={"receipt_warehouse_id": None}), user)
        result = await service.place(store.task.id, body, user)
        assert result["ticket"]["supply_key"] == supply
        assert result["inspect"] == whole
        with pytest.raises(AppException):
            await service.place(store.task.id, body, user)
        saved, = (await service.listing(user))["items"]
        assert saved["ticket"]["order_no"] == result["ticket"]["order_no"]
        assert saved["ticket"]["created_at"] and not saved["has_returned"]
        assert saved["ticket"]["processing_amount"] == "102.50"
        if supply == "agency":
            assert saved["ticket"]["material_amount"] == "3.02"
            assert saved["ticket"]["total_amount"] == "105.52"
            assert saved["ticket"]["agency_material_name"] == "铝板"
            assert saved["ticket"]["agency_unit"] == "kg"
            store.post.assert_not_called()
        else:
            assert saved["ticket"]["total_amount"] == "102.50"
        cancel = service.CancelInput(version_no=saved["version_no"],
            order_no=saved["ticket"]["order_no"], reason="供应商改期")
        with pytest.raises(AppException):
            await service.cancel(store.task.id, cancel.model_copy(update={"order_no": "WW-OLD"}), user)
        await service.cancel(store.task.id, cancel, user)
        with pytest.raises(AppException):
            await service.cancel(store.task.id, cancel, user)
        demand, history = (await service.listing(user))["items"]
        assert not demand["ticket"] and history["status"] == "cancelled"
        assert history["ticket"] == saved["ticket"] and history["cancellation_reason"] == "供应商改期"
        assert history["cancelled_at"] and history["quantity"] == saved["quantity"]
        async with store.sessions() as session:
            assert not await service.repo.tracking(session, user, org_id=user.org_id)
        new = await service.place(store.task.id, body.model_copy(update={
            "version_no": demand["version_no"], "supplier_id": uuid4(), "unit_price": Decimal("21")}), user)
        assert new["ticket"]["order_no"] != cancel.order_no
        with pytest.raises(AppException):
            await service.cancel(store.task.id, cancel.model_copy(update={"version_no": new["version_no"]}), user)
        current, old = (await service.listing(user))["items"]
        assert old["ticket"] == saved["ticket"] and current["ticket"]["processing_amount"] == "210.00"
        async with store.sessions() as session:
            task, order, ticket = (await service.repo.rows(session, user))[0]
            posting = AsyncMock()
            monkeypatch.setattr(service, "post", posting)
            issued = NS(operation_id=task.id, posting_type_code="issue", warehouse_id=store.warehouse,
                        item_id=ticket.material_item_id, quantity=Decimal(4))
            monkeypatch.setattr(service.inventory_service, "snapshot", AsyncMock(return_value=[
                (issued, dict(status_code="confirmed", is_reversed=False))]))
            await service.dispatch(session, order, task, user)
            if supply == "provided":
                assert posting.call_args.args[-2:] == ("issue", Decimal(6))
                issued.quantity = Decimal(10)
                posting.reset_mock()
                await service.dispatch(session, order, task, user)
            posting.assert_not_called()
            task.good_quantity = Decimal(9)
            task.status_code = "waiting_quality"
            await service.receive(session, order, task, user)
            posting.assert_not_called()
            task.status_code = "completed"
            await service.receive(session, order, task, user)
            if whole:
                assert posting.call_args.args[-2:] == ("receipt", Decimal(9))
            else:
                posting.assert_not_called()
        user.permission_scopes["pur:order:list"] = "self"
        assert not (await service.listing(user))["items"]
        with pytest.raises(AppException):
            await service.drawings(store.task.id, user, preview=True)
    asyncio.run(run())


def test_latest_outsource_execution_timeline(store):
    from datetime import timedelta
    from app.framework.db.models import utc_now
    from app.modules.mes.models import MesExecutionEvent, MesOperationExecution, MesProductionReport

    now = utc_now()
    common = dict(org_id=store.user.org_id, operation_id=store.task.id)
    with Session(store.engine) as db:
        execution = MesOperationExecution(**common, worker_user_id=store.user.user_id,
            status_code="in_progress", segment_type_code="external_return",
            tracked_in_at=now - timedelta(days=1))
        db.add(execution)
        db.add(MesExecutionEvent(**common, event_type_code="phase_changed",
            execution_id=execution.id, created_at=now - timedelta(hours=2)))
        for status, minutes in [("posted", 10), ("reversed", 1)]:
            db.add(MesProductionReport(**common, execution_id=execution.id, source_code="web",
                report_no=status, idempotency_key=status, created_by=store.user.user_id,
                status_code=status, reported_at=now - timedelta(minutes=minutes),
                good_quantity=2, scrap_quantity=0, rework_quantity=0))
        db.commit()

    async def run():
        async with store.sessions() as session:
            async def read():
                return (await service.repo.milestones(session, [store.task.id]))[store.task.id]
            row = await read()
            assert row["has_returned"]
            assert row["reported_at"] - row["returned_at"] == timedelta(minutes=110)
            assert row["returned_at"] - row["sent_at"] == timedelta(hours=22)
            session.add(MesOperationExecution(**common, worker_user_id=store.user.user_id,
                status_code="in_progress", tracked_in_at=now))
            await session.flush()
            row = await read()
            assert not row["has_returned"] and row["returned_at"] is None and row["reported_at"] is None
    asyncio.run(run())


def test_cutting_then_external_and_wip():
    task = NS(id=uuid4(), sequence_no=2)
    previous = NS(id=uuid4(), purchase_kind_key="blank", sequence_no=1)
    order = NS(processing_type_code="outsourced")
    assert service.classify(task, order, [previous, task]) == (True, "cutting")
    previous.purchase_kind_key = None
    assert service.classify(task, order, [previous, task]) == (False, "wip")


@pytest.mark.parametrize("supply", ["supplier", "agency"])
@pytest.mark.parametrize("result", ["pass", "fail", "unconfirmed"])
def test_whole_inspection_transaction(store, monkeypatch, result, supply):
    from app.framework.db.models import utc_now
    from app.modules.mes import quality_service as quality, schedule_execution
    from app.modules.mes.models import MesOperationExecution, MesOutsourceOrder
    from app.modules.mes.quality_schemas import QualityInspectionBody
    from app.modules.mes.quality_models import MesQualityInspection
    from app.modules.mes.inventory_models import MesInventoryPosting
    from app.modules.mes import delivery_repository as inventory

    user = store.user
    for key in ("mes:quality:inspect", "mes:inventory:manage", "inventory_inbound:create", "inventory_inbound:confirm"):
        user.permissions.append(key)
        user.permission_scopes[key] = "organization"
    with Session(store.engine) as session:
        task = session.get(MesWorkOrderOperation, store.task.id)
        ticket = MesOutsourceOrder(org_id=user.org_id, order_no="WW1", work_order_id=task.work_order_id,
            supplier_id=uuid4(), supplier_name_snapshot="厂", supply_key=supply, unit_price=5,
            **(dict(agency_material_name="铝板", agency_specification="12 mm", agency_unit="kg",
                    material_quantity=5, agency_unit_price=2) if supply == "agency" else {}),
            is_whole=True, expected_on=utc_now().date(), receipt_warehouse_id=store.warehouse)
        task.outsource_order_id = ticket.id
        task.purchase_kind_key = None
        task.status_code, task.good_quantity, task.scrap_quantity = "waiting_quality", 9, 1
        session.add(ticket)
        session.add(MesOperationExecution(org_id=task.org_id, operation_id=task.id, worker_user_id=user.user_id,
            status_code="completed", tracked_in_at=utc_now(), tracked_out_at=utc_now()))
        session.commit()
    monkeypatch.setattr(quality, "get_session_context", store.sessions)
    monkeypatch.setattr(schedule_execution, "inspection_context", AsyncMock(return_value=None))
    monkeypatch.setattr(service.stock, "get_active_item", AsyncMock(return_value=NS(
        id=store.order.product_item_id, unit_code="piece", item_name="成品", item_no="P")))
    monkeypatch.setattr(service.stock, "get_stock_warehouse", AsyncMock(return_value=dict(
        org_id=user.org_id, warehouse_no="HQ-01")))
    monkeypatch.setattr(inventory.delivery_repository, "direct_shipped_quantity", AsyncMock(return_value=0))
    service.stock.get_stock_order_type.return_value["default_to_status_code"] = "available"
    monkeypatch.setattr(service.stock, "confirm_stock_order", AsyncMock())

    async def states(session, ids):
        return {key: dict(is_reversed=False, status_code="pending" if result=="unconfirmed" else "confirmed") for key in ids}
    monkeypatch.setattr(service.stock, "get_stock_order_states", states)
    body = QualityInspectionBody(version_no=store.task.version_no, idempotency_key=str(uuid4()),
        result_code="fail" if result == "fail" else "pass", note="回厂检验")
    async def run():
        if result == "unconfirmed":
            with pytest.raises(AppException, match="未能直接记账"):
                await quality.quality_service.inspect(store.task.id, body, user)
        else:
            for _ in range(2):
                await quality.quality_service.inspect(store.task.id, body, user)
    asyncio.run(run())
    with Session(store.engine) as session:
        assert session.query(MesQualityInspection).count() == int(result != "unconfirmed")
        assert session.get(MesWorkOrderOperation, store.task.id).status_code == {
            "fail":"pending", "pass":"completed", "unconfirmed":"waiting_quality"}[result]
        postings = session.query(MesInventoryPosting).all()
        assert len(postings) == int(result == "pass")
        if postings:
            assert postings[0].quantity == 9 and postings[0].posting_type_code == "receipt"
            assert store.post.call_count == 1


@pytest.mark.parametrize("changes", [
    {"agency_material_name":"  "}, {"agency_specification": None}, {"agency_unit":""},
    {"material_quantity":0}, {"agency_unit_price":-1}, {"agency_unit_price":"2.345"},
    {"material_item_id":uuid4()}, {"material_lot_id":uuid4()}, {"issue_warehouse_id":uuid4()},
    {"supply_key":"supplier"}, {"supply_key":"provided"},
])
def test_agency_input(changes):
    from pydantic import ValidationError
    values = dict(version_no=1, supplier_id=uuid4(), supply_key="agency", unit_price=10,
                  expected_on="2027-01-01", agency_material_name="铝板", agency_specification="12 mm",
                  agency_unit="kg", material_quantity="2.5", agency_unit_price="5.22")
    with pytest.raises(ValidationError):
        service.OrderInput(**(values | changes))


@pytest.mark.parametrize("block", ["sent", "retry", "inventory", "reported", "paused", "scope"])
def test_cancel_refuses_active_or_inaccessible_ticket(store, monkeypatch, block):
    from app.framework.db.models import utc_now
    from app.modules.mes.models import MesOperationExecution, MesOutsourceOrder
    from app.modules.mes.inventory_models import MesInventoryPosting

    user = store.user
    monkeypatch.setattr(service, "get_session_context", store.sessions)
    with Session(store.engine) as session:
        task = session.get(MesWorkOrderOperation, store.task.id)
        ticket = MesOutsourceOrder(org_id=user.org_id, order_no="WW1", work_order_id=task.work_order_id,
            supplier_id=uuid4(), supplier_name_snapshot="厂", supply_key="supplier", unit_price=5,
            is_whole=False, expected_on=utc_now().date())
        session.add(ticket)
        task.outsource_order_id = ticket.id
        task.purchase_kind_key = None
        task.status_code = "pending"
        if block == "sent":
            task.status_code = "in_progress"
        elif block == "retry":
            session.add(MesOperationExecution(org_id=task.org_id, operation_id=task.id, worker_user_id=user.user_id,
                status_code="completed", tracked_in_at=utc_now(), tracked_out_at=utc_now()))
        elif block == "inventory":
            session.add(MesInventoryPosting(org_id=user.org_id, work_order_id=task.work_order_id,
                operation_id=task.id, posting_type_code="issue", stock_order_id=uuid4(),
                item_id=uuid4(), item_no_snapshot="P", item_name_snapshot="料", warehouse_id=store.warehouse,
                quantity=1, unit_code="piece", idempotency_key="test", request_hash="test"))
        elif block == "reported":
            task.good_quantity = 1
        elif block == "paused":
            session.get(MesWorkOrder, task.work_order_id).status_code = "paused"
        else:
            user.permission_scopes["pur:order:manage"] = "self"
        body = service.CancelInput(version_no=task.version_no, order_no="WW1", reason="改价")
        original = ticket.id
        session.commit()
    with pytest.raises(AppException):
        asyncio.run(service.cancel(store.task.id, body, user))
    with Session(store.engine) as session:
        assert session.get(MesWorkOrderOperation, store.task.id).outsource_order_id == original
        assert session.query(service.MesOutsourceCancellation).count() == 0
