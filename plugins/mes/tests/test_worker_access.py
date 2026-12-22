"""扫码任务可见性、操作权限与跨班报工，使用隔离的 SQLite 内存库。"""
import asyncio
from app.modules.mes.models import MesOutsourceOrder
from contextlib import asynccontextmanager
from datetime import timedelta
from uuid import uuid4

import pytest
from sqlalchemy import Column, JSON, MetaData, Table, create_engine, select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Session

from app.core.exceptions import AppException
from app.framework.db.models import utc_now
from app.modules.mes import service as module
from app.modules.mes.models import MesWorkOrder, MesWorkOrderOperation, MesProductionReport, MesExecutionEvent, MesOperationExecution
from app.modules.mes.repository import (
    repository, MES_DELEGATE_PERMISSION, MES_MANAGE_PERMISSION, SysUser, SysUserOrg,
    MdParty, MdPerson, MesProductionPerson, MesPersonProcess, MesOperationProductionPhase,
    MesSchedulePlanOperation, MesSchedulePlan, MesSchedulePlanSegment, MesWorkOrderFirstArticle,
)
from app.modules.mes.archive_models import MesProcess
from app.modules.mes.repository import MES_EXTERNAL_PERMISSION
from app.modules.mes.schemas import ProductionActionBody, ProductionReportBody, ProductionTaskListQuery
from app.modules.mes.service import service
from test_reporting import user


class Adapter:
    def __init__(self, session):
        self.db = session
        self.add = session.add

    async def execute(self, statement):
        return self.db.execute(statement)

    exec = execute

    async def commit(self):
        self.db.commit()

    async def flush(self):
        self.db.flush()


@pytest.fixture
def shop(monkeypatch):
    engine = create_engine("sqlite://")
    metadata = MetaData()
    # 仅复制查询所需的列类型，避免引入 PostgreSQL 默认值和无关外键。
    for model in (MesProcess, MesOutsourceOrder, MesWorkOrder, MesWorkOrderOperation, MesOperationExecution, MesProductionReport,
                  MesExecutionEvent, SysUser, SysUserOrg, MdParty, MdPerson, MesProductionPerson,
                  MesPersonProcess, MesOperationProductionPhase, MesSchedulePlanOperation,
                  MesSchedulePlan, MesSchedulePlanSegment, MesWorkOrderFirstArticle):
        Table(model.__tablename__, metadata, *(
            Column(c.name, JSON() if isinstance(c.type, JSONB) else c.type, primary_key=c.primary_key)
            for c in model.__table__.columns
        ))
    metadata.create_all(engine)
    night = user()
    day = night.model_copy(deep=True, update={"user_id": uuid4()})
    org, process = night.org_id, uuid4()
    order = MesWorkOrder(org_id=org, work_order_no="W1", product_item_id=uuid4(),
        product_item_no_snapshot="P", product_item_name_snapshot="产品", unit_code="piece",
        planned_quantity=100, priority_code="normal", status_code="released")
    task = MesWorkOrderOperation(org_id=org, work_order_id=order.id, sequence_no=1, operation_no="10",
        operation_name_snapshot="加工", process_id=process, planned_quantity=100,
        priority_code="normal", status_code="pending", is_predecessor_ready=True)
    with Session(engine, expire_on_commit=False) as db:
        def insert(model, **values):
            db.execute(metadata.tables[model.__tablename__].insert().values(**values))
        for worker in (night, day):
            party, person = uuid4(), uuid4()
            insert(SysUser, id=worker.user_id, org_id=org, is_active=True)
            insert(MdParty, id=party, is_active=True)
            insert(MdPerson, party_id=party, user_id=worker.user_id)
            insert(MesProductionPerson, id=person, org_id=org, party_id=party, is_active=True)
            insert(MesPersonProcess, id=uuid4(), org_id=org, process_id=process, production_person_id=person,
                   valid_from=utc_now()-timedelta(days=1), is_active=True)
        db.add_all([order, task])
        db.commit()
        session = Adapter(db)

        @asynccontextmanager
        async def sessions():
            yield session

        async def no_change(*args):
            return False

        async def detail(*args):
            return task

        monkeypatch.setattr(module, "get_session_context", sessions)
        monkeypatch.setattr(module.report_repository, "pending_for_order", no_change)
        monkeypatch.setattr(service, "_detail", detail)
        yield session, task, night, day
    engine.dispose()


def count(session, actor):
    rows, total = asyncio.run(repository.list_tasks(session, ProductionTaskListQuery(), actor))
    assert len(rows) == total
    return total


def test_two_shifts(shop):
    session, task, night, day = shop
    def action(method, actor):
        asyncio.run(method(task.id, ProductionActionBody(version_no=task.version_no), actor))

    def report(actor, amount):
        asyncio.run(service.report(task.id, ProductionReportBody(version_no=task.version_no,
            good_quantity=amount, idempotency_key=str(uuid4())), actor))

    assert count(session, day) == 1
    action(service.track_in, night)
    assert count(session, night) == 1 and count(session, day) == 0
    for method in (service.hold, service.track_out):
        with pytest.raises(AppException, match="无权操作"):
            action(method, day)
    with pytest.raises(AppException, match="无权操作"):
        report(day, 20)
    action(service.hold, night)
    with pytest.raises(AppException, match="无权操作"):
        action(service.release, day)
    action(service.release, night)
    report(night, 20)
    action(service.track_out, night)
    assert task.status_code == "pending" and count(session, day) == 1
    action(service.track_in, day)
    report(day, 30)
    with pytest.raises(AppException, match="超过"):
        report(day, 51)
    action(service.track_out, day)
    assert task.good_quantity == 50 and task.status_code == "pending"
    assert dict(session.db.execute(select(MesProductionReport.created_by, MesProductionReport.good_quantity)).all()) == {
        night.user_id: 20, day.user_id: 30,
    }


def test_person_dispatch_and_delegated_finish(shop):
    session, task, night, clerk = shop
    task.assigned_production_person_id = session.db.scalar(select(MesProductionPerson.id).join(
        MdPerson, MdPerson.party_id == MesProductionPerson.party_id,
    ).where(MdPerson.user_id == night.user_id))
    assert count(session, night) == 1 and count(session, clerk) == 0
    task.assigned_production_person_id = None
    asyncio.run(service.track_in(task.id, ProductionActionBody(version_no=task.version_no), night))
    clerk.permissions.append(MES_DELEGATE_PERMISSION)
    clerk.permission_scopes[MES_DELEGATE_PERMISSION] = "organization"
    assert count(session, clerk) == 1
    with pytest.raises(AppException, match="结束原因"):
        asyncio.run(service.track_out(task.id, ProductionActionBody(version_no=task.version_no, note="  "), clerk))
    asyncio.run(service.track_out(task.id, ProductionActionBody(version_no=task.version_no, note="设备故障"), clerk))
    assert session.db.scalar(select(MesOperationExecution.worker_user_id)) == night.user_id
    assert session.db.scalar(select(MesExecutionEvent.actor_user_id).where(
        MesExecutionEvent.event_type_code == "tracked_out",
    )) == clerk.user_id


@pytest.mark.parametrize("key", [MES_DELEGATE_PERMISSION, MES_MANAGE_PERMISSION])
def test_qualification_assignment_and_delegate_scope(shop, key):
    session, task, night, day = shop
    task.assigned_user_id = night.user_id
    assert count(session, day) == 0 and count(session, night) == 1
    task.assigned_user_id = None
    process = task.process_id
    for task.process_id in (None, uuid4()):
        assert count(session, day) == 0
        with pytest.raises(AppException, match="无权操作"):
            asyncio.run(service.detail(task.id, day))
    task.process_id = process
    session.db.query(MesPersonProcess).update({"valid_from": utc_now()+timedelta(days=1)})
    assert count(session, day) == 0
    session.db.query(MesPersonProcess).update({"valid_to": utc_now(), "valid_from": utc_now()-timedelta(days=1)})
    assert count(session, day) == 0
    day.permissions.append(key)
    day.permission_scopes[key] = "self"
    assert count(session, day) == 0
    day.permission_scopes[key] = "organization"
    assert count(session, day) == 1
    asyncio.run(service.track_in(task.id, ProductionActionBody(version_no=task.version_no), day))
    assert task.status_code == "in_progress"


def test_scan_handover_read_only(shop):
    session, task, night, day = shop
    night.display_name = "夜班员工"

    def scan(actor):
        return asyncio.run(service.list_my_tasks(ProductionTaskListQuery(keyword="W1", include_occupied=True), actor))["items"]

    def action(method):
        asyncio.run(method(task.id, ProductionActionBody(version_no=task.version_no), night))

    action(service.track_in)
    asyncio.run(service.report(task.id, ProductionReportBody(version_no=task.version_no,
        good_quantity=20, idempotency_key=str(uuid4())), night))
    retry = ProductionReportBody(version_no=task.version_no, good_quantity=20, idempotency_key=str(uuid4()))
    with pytest.raises(AppException, match="上一笔"):
        asyncio.run(service.report(task.id, retry, night))
    row, = scan(day)
    assert row["is_occupied_by_other"] and row["current_worker_name"] == night.display_name
    assert float(row["good_quantity"]) == 20
    assert not scan(night)[0]["is_occupied_by_other"]
    with pytest.raises(AppException, match="无权操作"):
        asyncio.run(service.detail(task.id, day))
    action(service.hold)
    assert scan(day)[0]["is_occupied_by_other"]
    task.assigned_user_id = night.user_id
    assert not scan(day)
    task.assigned_user_id = None
    delegate = day.model_copy(deep=True)
    delegate.permissions.append(MES_DELEGATE_PERMISSION)
    delegate.permission_scopes[MES_DELEGATE_PERMISSION] = "organization"
    assert not scan(delegate)[0]["is_occupied_by_other"]
    action(service.release)
    action(service.track_out)
    assert not scan(day)[0]["is_occupied_by_other"]


def test_repeat_confirmation_and_retry(shop):
    session, task, worker, _ = shop
    asyncio.run(service.track_in(task.id, ProductionActionBody(version_no=task.version_no), worker))
    for confirmed in (False, True):
        body = ProductionReportBody(version_no=task.version_no, good_quantity=10,
            idempotency_key=str(uuid4()), confirm_repeat=confirmed)
        for _ in range(2):
            asyncio.run(service.report(task.id, body, worker))
    assert task.good_quantity == 20
    execution = asyncio.run(repository.current_execution(session, task.id))
    assert asyncio.run(repository.execution_output(session, execution.id)) == 20
    assert tuple(asyncio.run(repository.recent_output(session, execution))) == (10, 0, 0)


def test_login_override_controls_worker_access(shop):
    session, task, worker, alternate = shop
    person = session.db.scalar(select(MesProductionPerson).join(
        MdPerson, MdPerson.party_id == MesProductionPerson.party_id,
    ).where(MdPerson.user_id == worker.user_id))
    task.assigned_production_person_id = person.id
    assert count(session, worker) == 1 and count(session, alternate) == 0
    person.has_login_override = True
    assert count(session, worker) == 0
    person.login_user_id = alternate.user_id
    assert count(session, alternate) == 1 and count(session, worker) == 0


@pytest.mark.parametrize("manage", [True, False])
def test_external_only_unscheduled(shop, manage):
    session, task, procurement, _ = shop
    keys = [MES_EXTERNAL_PERMISSION] + ([MES_MANAGE_PERMISSION] if manage else [])
    procurement = procurement.model_copy(update={
        "permissions": keys, "permission_scopes": {k: "organization" for k in keys},
    })
    process = MesProcess(id=task.process_id, org_id=task.org_id, process_no="EXT", process_name="下料",
                         execution_kind_code="external", processing_type_code="outsourced")
    session.add(process)
    session.db.commit()

    def action(method, **options):
        body = ProductionActionBody(version_no=task.version_no, **options)
        return asyncio.run(method(task.id, body, procurement))

    def report():
        body = ProductionReportBody(version_no=task.version_no, good_quantity=10, idempotency_key=str(uuid4()))
        return asyncio.run(service.report(task.id, body, procurement))

    for field, invalid in (("org_id", uuid4()), ("processing_type_code", "internal"),
                           ("execution_kind_code", "manual"), ("is_active", False)):
        old = getattr(process, field)
        setattr(process, field, invalid)
        session.db.commit()
        assert count(session, procurement) == 0
        for method in (service.track_in, service.hold, service.release, service.track_out, service.change_execution_stage):
            with pytest.raises(AppException) as denied:
                action(method)
            assert denied.value.status_code == 404
        with pytest.raises(AppException) as denied:
            report()
        assert denied.value.status_code == 404
        with pytest.raises(AppException):
            asyncio.run(service.detail(task.id, procurement))
        setattr(process, field, old)
        session.db.commit()

    procurement.permission_scopes[MES_EXTERNAL_PERMISSION] = "self"
    assert count(session, procurement) == 0
    procurement.permission_scopes[MES_EXTERNAL_PERMISSION] = "organization"
    assert count(session, procurement) == 1
    with pytest.raises(AppException, match="委外加工单"):
        action(service.track_in)
    from datetime import date
    ticket = MesOutsourceOrder(org_id=task.org_id, work_order_id=task.work_order_id,
        order_no="WW1", supplier_id=uuid4(), supplier_name_snapshot="供应商",
        is_whole=False, supply_key="supplier", unit_price=1, expected_on=date(2027, 1, 1))
    task.outsource_order_id = ticket.id
    session.add(ticket)
    session.db.commit()
    action(service.track_in)
    current = asyncio.run(repository.current_execution(session, task.id))
    assert current.segment_type_code == "external_wait" and current.production_person_id is None
    with pytest.raises(AppException, match="尚未确认回厂"):
        report()
    with pytest.raises(AppException, match="尚未确认回厂"):
        action(service.track_out, note="不能提前结束")
    session.db.rollback()
    action(service.change_execution_stage, execution_id=current.id, segment_type_code="external_return")
    with pytest.raises(AppException):
        action(service.change_execution_stage, execution_id=current.id, segment_type_code="external_return")
    report()
    action(service.track_out)
    assert task.good_quantity == 10 and task.status_code == "pending"
