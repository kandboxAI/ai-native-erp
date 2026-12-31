"""采购到货与工序衔接的离线回归。使用内存库，库存记账和文件服务替换为契约桩。"""
import asyncio
from app.modules.mes.models import MesOutsourceOrder, MesWorkOrderEvent
from app.modules.mes.quality_models import MesQualityInspection
from io import BytesIO
from zipfile import ZipFile
from contextlib import asynccontextmanager
from decimal import Decimal as D
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from sqlalchemy import JSON, MetaData, create_engine, select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Session

from app.core.exceptions import AppException
from app.modules.inventory.models import MdItem
from app.modules.mes.archive_models import MesProcess
from app.modules.mes import schedule_execution
from app.modules.mes.inventory_models import MesInventoryPosting
from app.modules.mes.inventory_schemas import InventoryPostingBody
from app.modules.mes.inventory_service import inventory_service, refresh_consumed
from app.modules.mes.models import (MesWorkOrder, MesWorkOrderOperation, MesOperationExecution,
    MesExecutionEvent, MesOperationMaterialRequirement)
from app.modules.mes.purchase_service import Cutting, PurchaseTracking, issue_options, require_material_issue, sync_phases
from app.modules.mes.schemas import ProductionActionBody, WorkOrderOperationCreate
from app.modules.pur import service as pur
from app.modules.pur.models import PurchaseOrder, PurchaseLine, Receipt
from app.modules.pur.schemas import Arrival, Inspection, OrderInput
from test_production_management import actor


@pytest.fixture
def store(monkeypatch):
    user = actor()
    user.enabled_plugin_keys = ["mes", "inv", "pur"]
    for key in (pur.VIEW, pur.MANAGE, pur.INSPECT):
        user.permissions.append(key)
        user.permission_scopes[key] = "organization"
    engine = create_engine("sqlite:///:memory:")
    metadata = MetaData()
    from app.modules.pur.models import SupplierCycle, StatementProfile, Statement, StatementLine
    from app.modules.mes.models import MesCuttingLine, MesProductionReport, MesProductionReportChange, MesOutsourceCancellation
    for model in (MesCuttingLine, SupplierCycle, StatementProfile, Statement, StatementLine, MesProductionReport, MesProductionReportChange,
                  MesWorkOrder, MesOutsourceOrder, MesOutsourceCancellation, MesProcess, MesWorkOrderEvent, MesQualityInspection, MesWorkOrderOperation, MesOperationExecution, MesExecutionEvent,
                  MesOperationMaterialRequirement, MesInventoryPosting, PurchaseLine, PurchaseOrder, Receipt, MdItem):
        table = model.__table__.to_metadata(metadata)
        for col in table.columns:
            col.server_default = None
            if isinstance(col.type, JSONB):
                col.type = JSON()
            col.foreign_keys.clear()
        for constraint in tuple(table.foreign_key_constraints):
            table.constraints.remove(constraint)
        table.foreign_keys.clear()
    metadata.create_all(engine)
    order = MesWorkOrder(org_id=user.org_id, work_order_no="W1", product_item_id=uuid4(),
        product_item_no_snapshot="P", product_item_name_snapshot="支架", unit_code="piece",
        planned_quantity=10, priority_code="normal", status_code="released")
    task = MesWorkOrderOperation(org_id=user.org_id, work_order_id=order.id, sequence_no=1,
        operation_no="10", operation_name_snapshot="下料", planned_quantity=10,
        status_code="pending", priority_code="normal", purchase_kind_key="semi", is_quality_required=True)
    with Session(engine, expire_on_commit=False) as s:
        s.add(order)
        s.add(task)
        s.commit()

    class Adapter:
        def __init__(self, session):
            self.session = session

        async def execute(self, statement):
            return self.session.execute(statement)

        exec = execute

        async def flush(self):
            self.session.flush()

        async def commit(self):
            self.session.commit()

        def add(self, row):
            self.session.add(row)

    @asynccontextmanager
    async def sessions():
        with Session(engine, expire_on_commit=False) as s:
            yield Adapter(s)

    item = NS(id=uuid4(), item_name="铝料", specification="10x20", unit_code="piece",
              item_no="R1", is_lot_controlled=True)
    warehouse = uuid4()
    monkeypatch.setattr(pur, "get_session_context", sessions)
    monkeypatch.setattr("app.modules.pur.todos.get_session_context", sessions)
    monkeypatch.setattr(Cutting, "files", AsyncMock(return_value=[{}]))
    monkeypatch.setattr(Cutting, "warehouses", AsyncMock(return_value=[dict(id=warehouse, org_id=user.org_id)]))
    monkeypatch.setattr(schedule_execution.repo, "phases", AsyncMock(return_value=[]))
    monkeypatch.setattr("app.modules.mes.service.report_repository.pending_for_order", AsyncMock(return_value=False))
    monkeypatch.setattr(pur, "active_supplier_name", AsyncMock(return_value="供应商"))
    monkeypatch.setattr(pur.stock, "get_active_item", AsyncMock(return_value=item))
    monkeypatch.setattr(pur.stock, "get_stock_order_states", AsyncMock(return_value={}))
    monkeypatch.setattr(pur.stock, "get_stock_order_type", AsyncMock(return_value=dict(id=uuid4(), direction_code="in",
        is_approval_required=False, is_negative_allowed=False)))
    post = AsyncMock(side_effect=lambda *args: dict(id=uuid4(), status_code="confirmed"))
    monkeypatch.setattr(pur.stock, "create_stock_order", post)
    async def lots(session, identifier):
        return [dict(lot_id=uuid4(), quantity=post.call_args.args[1].lines[0].quantity)]
    monkeypatch.setattr(pur.stock, "get_stock_order_lots", lots)
    body = OrderInput(supplier_id=uuid4(), expected_on="2027-01-01",
        lines=[dict(source_id=task.id, quantity=10, unit_price="8.55", item_id=item.id)])
    yield NS(user=user, engine=engine, task=task, order=order, body=body, post=post,
             warehouse=warehouse, sessions=sessions)
    engine.dispose()


@pytest.mark.parametrize("kind", ["blank", "semi"])
def test_purchase_cycle(store, kind):
    async def run():
        user, task, body = store.user, store.task, store.body
        if kind == "blank":
            with Session(store.engine) as s:
                op = s.get(MesWorkOrderOperation, task.id)
                op.purchase_kind_key, op.is_quality_required = kind, False
                s.commit()
        await pur.start(task.id, user)
        with pytest.raises(AppException):
            await pur.start(task.id, user)
        body.lines[0].quantity = D(11)
        with pytest.raises(AppException):
            await pur.purchase(body, user)
        body.lines[0].quantity = D(10)
        await pur.purchase(body, user)
        with pytest.raises(AppException):
            await pur.purchase(body, user)
        async def line():
            return (await pur.listing(user, ""))[0]["lines"][0]
        detail = await line()
        arrival = Arrival(line_id=detail["id"], warehouse_id=store.warehouse, delivery_no="1", quantity=6)
        await pur.receive(task.id, arrival, user)
        with pytest.raises(AppException):
            await pur.receive(task.id, arrival, user)
        if kind == "semi":
            assert not store.post.called
            batch = (await line())["receipts"][0]
            result = Inspection(receipt_id=batch["id"], accepted_quantity=5, disposition_key="replace", note="缺角")
            await pur.receive(task.id, result, user, inspection=True)
            with pytest.raises(AppException):
                await pur.receive(task.id, result, user, inspection=True)
        remaining = (await line())["remaining"]
        assert remaining == (5 if kind == "semi" else 4)
        arrival.delivery_no = "2"
        arrival.quantity = remaining + 1
        with pytest.raises(AppException):
            await pur.receive(task.id, arrival, user)
        arrival.quantity = remaining
        await pur.receive(task.id, arrival, user)
        if kind == "semi":
            batch = (await line())["receipts"][-1]
            result = Inspection(receipt_id=batch["id"], accepted_quantity=remaining, disposition_key="accept")
            await pur.receive(task.id, result, user, inspection=True)
        assert (await line())["accepted"] == 10
        assert sum(c.args[1].lines[0].quantity for c in store.post.call_args_list) == 10
        assert all(c.args[1].confirm and c.args[1].lines[0].unit_price == D("8.55") for c in store.post.call_args_list)
        async with store.sessions() as db:
            op = db.session.get(MesWorkOrderOperation, task.id)
            assert op.status_code == "completed"
            batches = await issue_options(db, store.order, [op], [])
            assert len(batches) == 2 and sum(row["quantity"] for row in batches) == D(10)
            tx = NS(lot_id=batches[0]["lot_id"])
            wrong_order = NS(org_id=user.org_id, source_doc_type_code=None)
            with pytest.raises(AppException):
                await PurchaseTracking().post(db, wrong_order, None, [], {}, {}, [tx], user)
            next_task = NS(sequence_no=2)
            with pytest.raises(AppException):
                await require_material_issue(db, store.order, next_task, [op], user)
            db.session.scalar(select(MesOperationMaterialRequirement)).consumed_quantity = 10
            await require_material_issue(db, store.order, next_task, [op], user)
    asyncio.run(run())


@pytest.mark.parametrize("mode", ["web", "mobile", "partial", "manual", "shortage", "approval", "pending", "bundle"])
def test_start_issues_purchase_lots_once(store, monkeypatch, mode):
    from app.modules.mes import api
    from app.modules.mes.service import service, repository

    async def run():
        user, task = store.user, store.task
        for key in ("mes:production_report:create", "mes:inventory:manage", "inventory_outbound:create",
                    "inventory_outbound:confirm"):
            user.permissions.append(key)
            user.permission_scopes[key] = "organization"
        following = MesWorkOrderOperation(org_id=user.org_id, work_order_id=store.order.id, sequence_no=2,
            operation_no="20", operation_name_snapshot="加工", planned_quantity=10,
            priority_code="normal", status_code="pending", is_predecessor_ready=True)
        with Session(store.engine) as db:
            op = db.get(MesWorkOrderOperation, task.id)
            op.purchase_kind_key, op.is_quality_required = "blank", False
            if mode == "bundle":
                from app.modules.mes.models import MesCuttingLine
                op.purchase_source_key = "bundle"
                for i in (1, 2):
                    db.add(MesCuttingLine(org_id=user.org_id, operation_id=task.id, sequence_no=i,
                        material=f"料{i}", usage=i, unit_code="piece", is_quality_required=False))
            db.add(following)
            next_id, version = following.id, following.version_no
            db.commit()
        if mode == "bundle":
            item = pur.stock.get_active_item.return_value
            async def get_item(session, identifier):
                return NS(**{**vars(item), "id": identifier})
            pur.stock.get_active_item.side_effect = get_item
            demands = await pur.listing(user, "")
            await pur.start(demands[0]["id"], user)
            for d in demands:
                await pur.purchase(OrderInput(supplier_id=uuid4(), expected_on="2027-01-01",
                    lines=[dict(source_id=d["id"], quantity=d["quantity"], unit_price=1, item_id=uuid4())]), user)
            for d in await pur.listing(user, ""):
                await pur.receive(d["id"], Arrival(line_id=d["lines"][0]["id"], warehouse_id=store.warehouse,
                                  delivery_no="1", quantity=d["quantity"]), user)
        else:
            await pur.start(task.id, user)
            await pur.purchase(store.body, user)
            line = (await pur.listing(user, ""))[0]["lines"][0]
            for number, qty in [("A", 6), ("B", 4)]:
                await pur.receive(task.id, Arrival(line_id=line["id"], warehouse_id=store.warehouse,
                                  delivery_no=number, quantity=qty), user)
        async with store.sessions() as db:
            op = db.session.get(MesWorkOrderOperation, task.id)
            batches = await issue_options(db, store.order, [op], [])
        expected = {b["lot_id"]: b["quantity"] for b in batches}
        assert len(expected) == 2
        monkeypatch.setattr("app.modules.mes.service.get_session_context", store.sessions)
        monkeypatch.setattr("app.modules.mes.inventory_service.get_session_context", store.sessions)
        monkeypatch.setattr(service, "_ensure_task_access", AsyncMock())
        monkeypatch.setattr(service, "_detail", AsyncMock(return_value=NS(model_dump=lambda **kw: {})))
        monkeypatch.setattr(repository, "is_external", AsyncMock(return_value=False))
        monkeypatch.setattr(schedule_execution, "before_start", AsyncMock(return_value=None))
        monkeypatch.setattr(pur.stock, "get_stock_warehouse", AsyncMock(return_value=dict(
            org_id=user.org_id, warehouse_no="RAW", warehouse_type_code="mes_raw")))
        spec = dict(id=uuid4(), direction_code="out", default_from_status_code="available",
                    is_negative_allowed=False, is_approval_required=mode in {"approval", "pending"})
        monkeypatch.setattr(pur.stock, "get_stock_order_type", AsyncMock(return_value=spec))
        states = {}
        async def create(session, payload, actor):
            assert payload.from_warehouse_id == store.warehouse
            assert payload.lines[0].lot_id in expected
            identifier = uuid4()
            states[identifier] = dict(status_code="submitted", order_no=str(identifier),
                                      is_reversed=False, business_date=None)
            return dict(id=identifier)
        async def confirm(session, identifier, actor):
            if mode == "shortage" and len(states) == 2:
                raise AppException("库存不足", 409)
            states[identifier]["status_code"] = "confirmed"
            await refresh_consumed(session, NS(source_doc_id=store.order.id), None, [], actor)
        monkeypatch.setattr(pur.stock, "create_stock_order", create)
        monkeypatch.setattr(pur.stock, "confirm_stock_order", confirm)
        monkeypatch.setattr(pur.stock, "get_stock_order_states", AsyncMock(return_value=states))
        if mode in {"partial", "manual", "pending"}:
            for b in batches if mode == "manual" else batches[:1]:
                await inventory_service.create(InventoryPostingBody(work_order_id=store.order.id,
                    operation_id=task.id, posting_type_code="issue", item_id=b["item_id"], lot_id=b["lot_id"],
                    warehouse_id=b["warehouse_id"], quantity=b["quantity"] if mode == "manual" else 2,
                    note="手工领料", idempotency_key=str(uuid4())), user)
        body = ProductionActionBody(version_no=version)
        async def start():
            if mode == "mobile":
                return await api.track_in(next_id, body, user)
            return await api.reporting_action(next_id, "track-in", body, user)
        failed = mode in {"shortage", "approval", "pending"}
        if failed:
            with pytest.raises(AppException, match={"shortage":"库存不足", "approval":"未足额记账",
                                                    "pending":"未记账"}[mode]):
                await start()
        else:
            await start()
            with pytest.raises(AppException):
                await api.track_in(next_id, body, user)
            if mode == "web":
                await service.hold(next_id, ProductionActionBody(version_no=version + 1), user)
                await service.release(next_id, ProductionActionBody(version_no=version + 2), user)
        with Session(store.engine) as db:
            postings = db.scalars(select(MesInventoryPosting)).all()
            assert db.get(MesWorkOrderOperation, next_id).status_code == ("pending" if failed else "in_progress")
            if mode == "bundle":
                assert sorted(r.consumed_quantity for r in db.scalars(select(MesOperationMaterialRequirement))) == [10, 20]
            else:
                assert db.scalar(select(MesOperationMaterialRequirement)).consumed_quantity == (0 if failed else 10)
            if failed:
                assert len(postings) == (1 if mode == "pending" else 0)
                return
            assert len(postings) == (3 if mode == "partial" else 2)
            assert all(p.operation_id == task.id and p.warehouse_id == store.warehouse for p in postings)
            for lot, quantity in expected.items():
                assert sum(p.quantity for p in postings if p.lot_id == lot) == quantity
        async with store.sessions() as db:
            ops = await repository.work_order_operations(db, store.order.id)
            await require_material_issue(db, store.order, ops[1], ops, user)
            assert len(states) == len(postings)
    asyncio.run(run())


@pytest.mark.parametrize("same_item", [True, False])
def test_cutting_all_materials_in_one_operation(store, same_item):
    from app.modules.mes.models import MesCuttingLine

    async def run():
        task, user = store.task, store.user
        with Session(store.engine, expire_on_commit=False) as s:
            op = s.get(MesWorkOrderOperation, task.id)
            op.purchase_source_key = "bundle"
            lines = [MesCuttingLine(org_id=user.org_id, operation_id=task.id, sequence_no=i,
                material=f"材料{i}", usage=q, unit_code="piece", is_quality_required=i == 2)
                for i, q in enumerate([1, 9], 1)]
            s.add_all(lines)
            s.commit()
        a, b = lines
        await pur.start(a.id, user)
        demands = await pur.listing(user, "")
        assert [(r["quantity"], r["status"]) for r in demands] == [(10, "in_progress"), (90, "in_progress")]
        with pytest.raises(AppException):
            await pur.start(b.id, user)
        item = pur.stock.get_active_item.return_value
        other = item if same_item else NS(**{**vars(item), "id": uuid4(), "item_no": "R2"})
        async def get_item(session, identifier):
            return item if identifier == item.id else other
        pur.stock.get_active_item.side_effect = get_item
        await pur.purchase(OrderInput(supplier_id=uuid4(), expected_on="2027-01-01",
            lines=[dict(source_id=a.id, quantity=10, unit_price=1, item_id=item.id),
                   dict(source_id=b.id, quantity=90, unit_price=2, item_id=other.id)]), user)
        for demand in await pur.listing(user, ""):
            await pur.receive(demand["id"], Arrival(line_id=demand["lines"][0]["id"],
                warehouse_id=store.warehouse, delivery_no="1", quantity=demand["quantity"]), user)
        partial = await pur.listing(user, "")
        assert partial[0]["completed_count"] == 1 and partial[1]["status"] == "in_progress"
        assert partial[0]["status"] == "completed"
        with Session(store.engine) as s:
            assert s.get(MesWorkOrderOperation, task.id).status_code == "in_progress"
        await pur.receive(b.id, Inspection(receipt_id=partial[1]["lines"][0]["receipts"][0]["id"],
            accepted_quantity=90, disposition_key="accept"), user, inspection=True)
        async with store.sessions() as db:
            op = db.session.get(MesWorkOrderOperation, task.id)
            assert (op.status_code, op.good_quantity) == ("completed", 10)
            reqs = db.session.scalars(select(MesOperationMaterialRequirement)).all()
            assert sorted(r.required_quantity for r in reqs) == ([100] if same_item else [10, 90])
            batches = await issue_options(db, store.order, [op], [])
            assert len(batches) == 2 and all(row["operation_id"] == task.id for row in batches)
    asyncio.run(run())


def test_purchase_per_product_usage(store):
    async def run():
        with Session(store.engine) as s:
            op = s.get(MesWorkOrderOperation, store.task.id)
            op.purchase_usage, op.purchase_unit_code = D(9), "pack"
            op.purchase_kind_key, op.is_quality_required = "blank", False
            s.commit()
        pur.stock.get_active_item.return_value.unit_code = "pack"
        await pur.start(store.task.id, store.user)
        with pytest.raises(AppException):
            await pur.purchase(store.body, store.user)
        store.body.lines[0].quantity = D(90)
        await pur.purchase(store.body, store.user)
        line = (await pur.listing(store.user, ""))[0]["lines"][0]
        await pur.receive(store.task.id, Arrival(line_id=line["id"], warehouse_id=store.warehouse,
            delivery_no="1", quantity=90), store.user)
        with Session(store.engine) as s:
            requirement = s.scalar(select(MesOperationMaterialRequirement))
            assert (requirement.required_quantity, requirement.unit_code) == (90, "pack")
            assert s.get(MesWorkOrderOperation, store.task.id).good_quantity == 10
    asyncio.run(run())


def test_return_and_rework():
    line = NS(quantity=D(10))
    batch = NS(quantity=D(10), accepted_quantity=None)
    pur.inspect(batch, Inspection(receipt_id=uuid4(), accepted_quantity=7, disposition_key="rework", note="返修"), 10)
    assert pur.balance(line, [batch]) == (7, 0, 3, False)
    batch = NS(quantity=D(10), accepted_quantity=None)
    pur.inspect(batch, Inspection(receipt_id=uuid4(), accepted_quantity=0, disposition_key="repurchase", note="退回"), 10)
    assert pur.balance(line, [batch]) == (0, 0, 0, True)
    assert pur.totals([(None, line, [batch])]) == (0, 0)


def test_cutting_material_and_item_matching(store):
    async def run():
        with Session(store.engine) as db:
            db.get(MesWorkOrder, store.order.id).material_name_snapshot = "6061铝合金"
            db.get(MesWorkOrderOperation, store.task.id).purchase_specification = "62×42×12 mm"
            db.commit()
        assert (await pur.listing(store.user, ""))[0]["material"] == "6061铝合金"
        with Session(store.engine) as db:
            db.get(MesWorkOrderOperation, store.task.id).purchase_material = "7075铝合金"
            def add_item(number, spec="62×42×12 mm", **values):
                item = MdItem(item_no=number, item_name="7075铝合金", specification=spec,
                              unit_code=values.pop("unit_code", "piece"), **values)
                db.add(item)
                return item.id
            for i in range(55):
                add_item(f"A{i}", spec="其他规格")
            add_item("B1", unit_code="kg")
            add_item("B2", is_active=False)
            add_item("B3", id=store.order.product_item_id)
            expected = add_item("Z1")
            db.commit()
        assert (await pur.listing(store.user, ""))[0]["material"] == "7075铝合金"
        result = await pur.demand_items(store.task.id, store.user)
        assert result["matched_id"] == expected
        assert result["items"][0]["id"] == expected
        with Session(store.engine) as db:
            add_item("Z2")
            db.commit()
        assert (await pur.demand_items(store.task.id, store.user))["matched_id"] is None
        assert (await pur.demand_items(store.task.id, store.user, "Z1"))["matched_id"] is None
        with pytest.raises(AppException):
            await pur.demand_items(uuid4(), store.user)

    asyncio.run(run())


def test_purchase_kind_controls_inspection():
    for kind in ("semi", "blank"):
        op = WorkOrderOperationCreate(operation_no="10", operation_name="备料", purchase_kind_key=kind,
                                      purchase_material=" 6061 ", is_quality_required=kind == "blank")
        assert op.purchase_material == "6061"
        assert op.is_quality_required == (kind == "semi")
    assert WorkOrderOperationCreate(operation_no="20", operation_name="加工", purchase_material="6061").purchase_material is None


def test_purchase_not_published_to_ai():
    from app.integrations.harness_api_policy import http_registry
    registry = http_registry()
    for method, path in [("GET", "/api/pur/demands"), ("POST", "/api/pur/orders"),
                         ("GET", "/api/pur/demands/{identifier}/items"),
                         ("GET", "/api/pur/demands/{identifier}/drawings")]:
        assert registry.resolve(method, path) is None


def test_repurchase_and_rollback(store):
    from app.modules.pur.todos import load

    async def run():
        user, task = store.user, store.task
        assert (await load(user, 10)).items[0].description == "待下料"
        await pur.start(task.id, user)
        assert (await load(user, 10)).items[0].description == "待采购"
        await pur.purchase(store.body, user)

        async def latest():
            return (await pur.listing(user, ""))[0]["lines"][-1]

        async def arrive():
            await pur.receive(task.id, Arrival(line_id=(await latest())["id"], warehouse_id=store.warehouse,
                              delivery_no="A", quantity=10), user)
            return (await latest())["receipts"][0]["id"]

        batch = await arrive()
        assert (await load(user, 10)).items[0].description == "待检验"
        await pur.receive(task.id, Inspection(receipt_id=batch, accepted_quantity=0, disposition_key="repurchase",
                          note="材质不符"), user, inspection=True)
        assert (await latest())["closed"]
        await pur.purchase(store.body, user)
        batch = await arrive()
        store.post.side_effect = AppException("模拟库存拒绝", 409)
        with pytest.raises(AppException):
            await pur.receive(task.id, Inspection(receipt_id=batch, accepted_quantity=10,
                              disposition_key="accept"), user, inspection=True)
        assert (await latest())["pending"] == 10
        assert (await latest())["accepted"] == 0

    asyncio.run(run())


async def fake_originals(self, session):
    yield "图纸.pdf", self.number.encode()


def test_scope_and_drawings(store, monkeypatch):
    async def run():
        other = actor()
        other.enabled_plugin_keys = ["mes", "pur"]
        other.permission_scopes[pur.MANAGE] = other.permission_scopes[pur.VIEW] = "organization"
        monkeypatch.setattr(Cutting, "originals", fake_originals)
        with pytest.raises(AppException):
            await pur.demand_drawing_package(store.task.id, other)
        with ZipFile(BytesIO(await pur.demand_drawing_package(store.task.id, store.user))) as archive:
            assert [archive.read(name) for name in archive.namelist()] == [b"W1"]
        with pytest.raises(AppException):
            await pur.start(store.task.id, other)
        monkeypatch.setattr(Cutting, "files", AsyncMock(return_value=[]))
        with pytest.raises(AppException):
            await pur.start(store.task.id, store.user)
        assert (await pur.listing(store.user, ""))[0]["status"] == "pending"

    asyncio.run(run())


def test_planned_purchase_completes_as_one_batch(monkeypatch):
    phases = [NS(planned_quantity=n, status_code="pending", is_rework=False, version_no=1) for n in [1, 9]]
    monkeypatch.setattr(schedule_execution.repo, "phases", AsyncMock(return_value=[(p, None, None) for p in phases]))
    task = NS(id=uuid4(), planned_quantity=10)
    user = actor()
    asyncio.run(sync_phases(None, task, user, "in_progress"))
    assert all(p.status_code == "in_progress" for p in phases)
    asyncio.run(sync_phases(None, task, user, "completed"))
    assert all(p.status_code == "completed" for p in phases)


def test_merge_and_new_material(store, monkeypatch):
    async def run():
        extra = MesWorkOrder(org_id=store.user.org_id, work_order_no="W2", product_item_id=uuid4(),
            product_item_no_snapshot="P2", product_item_name_snapshot="轴", unit_code="piece",
            planned_quantity=4, priority_code="normal", status_code="released")
        op = MesWorkOrderOperation(org_id=extra.org_id, work_order_id=extra.id, sequence_no=1,
            operation_no="10", operation_name_snapshot="下料", planned_quantity=4,
            status_code="pending", priority_code="normal", purchase_kind_key="blank")
        with Session(store.engine, expire_on_commit=False) as db:
            db.add(extra)
            db.add(op)
            db.commit()
        await pur.start(store.task.id, store.user)
        await pur.start(op.id, store.user)
        item = NS(id=uuid4(), item_name="毛坯", unit_code="piece", specification="D30", item_no="R2")
        create = AsyncMock(return_value=item)
        monkeypatch.setattr(pur.stock, "ensure_active_item", create)
        body = OrderInput(supplier_id=store.body.supplier_id, expected_on="2027-01-01",
            lines=[store.body.lines[0], dict(source_id=op.id, quantity=4, unit_price="2.55",
                new_item=dict(item_no="R2", item_name="毛坯", specification="D30"))])
        number = await pur.purchase(body, store.user)
        create.assert_awaited_once()
        rows = await pur.listing(store.user, "")
        assert len(rows) == 2 and all(row["lines"][0]["order_no"] == number for row in rows)
        assert {row["lines"][0]["amount"] for row in rows} == {D("10.20"), D("85.50")}
        monkeypatch.setattr(Cutting, "originals", fake_originals)
        package = await pur.drawing_package(rows[0]["lines"][0]["order_id"], store.user)
        with ZipFile(BytesIO(package)) as archive:
            assert sorted(archive.read(name) for name in archive.namelist()) == [b"W1", b"W2"]

    asyncio.run(run())
