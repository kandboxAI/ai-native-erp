"""供应商对账、委外进度、交期通知离线测试。"""
import asyncio
from datetime import date, timedelta, datetime, timezone
from uuid import uuid4
from unittest.mock import AsyncMock
import pytest
from sqlalchemy.orm import Session
from app.core.exceptions import AppException
from app.modules.pur import statement_service as service
from app.modules.pur.models import PurchaseOrder, PurchaseLine, Receipt
from app.modules.mes.models import (MesWorkOrderOperation, MesOutsourceOrder,
                                    MesOperationExecution, MesExecutionEvent)
from app.modules.mes import supplier_progress as progress
from test_purchase import store


@pytest.mark.parametrize("cutoff,now,start,end", [
    (31,"2025-01-08","2024-12-01","2024-12-31"),
    (25,"2025-01-08","2024-11-26","2024-12-25"),
    (30,"2024-03-01","2024-01-31","2024-02-29"),
    (25,"2025-01-26","2024-12-26","2025-01-25"),
])
def test_period(cutoff,now,start,end):
    assert service.period(date.fromisoformat(now),cutoff)==(date.fromisoformat(start),date.fromisoformat(end))


@pytest.fixture
def bills(store,monkeypatch):
    store.user.permissions.append(service.PROFILE)
    store.user.permission_scopes[service.PROFILE] = "organization"
    monkeypatch.setattr(service, "statement_supplier", AsyncMock(return_value=dict(name="供货商", phone="0123")))
    org = store.user.org_id
    supplier = store.body.supplier_id
    monkeypatch.setattr(service, "get_session_context", store.sessions)
    monkeypatch.setattr(service, "list_writable_org_options", AsyncMock(return_value=[dict(id=org,org_name="购货商")]))
    monkeypatch.setattr(service, "active_supplier_name", AsyncMock(return_value="供货商"))
    monkeypatch.setattr(progress, "get_session_context", store.sessions)
    monkeypatch.setattr(progress, "notify", AsyncMock())
    stamp = datetime(2024,12,31,15,59,tzinfo=timezone.utc)
    good = uuid4()
    monkeypatch.setattr(service.stock,"get_stock_order_states",AsyncMock(return_value={
        good:dict(status_code="confirmed",is_reversed=False)}))
    with Session(store.engine) as db:
        po=PurchaseOrder(org_id=org,order_no="CG1",supplier_id=supplier,
            supplier_name_snapshot="供货商",expected_on=stamp.date())
        line=PurchaseLine(org_id=org,order_id=po.id,source_key="mes_operation",source_id=store.task.id,
            source_no_snapshot="W1",drawing_snapshot="P",item_id=uuid4(),item_name_snapshot="板",
            unit_code="piece",quantity=10,unit_price="2.50",is_quality_required=True)
        db.add_all([po,line])
        for i,(qty,stock_id) in enumerate([(4,good),(None,None),(0,None),(2,uuid4())]):
            db.add(Receipt(org_id=org,line_id=line.id,warehouse_id=store.warehouse,
                delivery_no=str(i),quantity=5,accepted_quantity=qty,stock_order_id=stock_id,created_at=stamp))
        ticket=MesOutsourceOrder(org_id=org,work_order_id=store.order.id,order_no="WW1",
            supplier_id=supplier,supplier_name_snapshot="供货商",is_whole=False,supply_key="agency",
            material_quantity="1.005",agency_unit_price=3,agency_unit="kg",agency_specification="12mm",
            agency_material_name="板",unit_price="10.25",expected_on=service.today()+timedelta(days=2),
            created_by=store.user.user_id)
        task=db.get(MesWorkOrderOperation,store.task.id)
        task.purchase_kind_key=None
        task.outsource_order_id=ticket.id
        task.status_code="completed"
        task.good_quantity=10
        qa=MesWorkOrderOperation(org_id=org,work_order_id=store.order.id,sequence_no=2,
            operation_no="20",operation_name_snapshot="QA",planned_quantity=10,priority_code="normal",
            status_code="completed",good_quantity=9)
        execution=MesOperationExecution(org_id=org,operation_id=task.id,worker_user_id=store.user.user_id,
            status_code="completed",segment_type_code="external_return",tracked_in_at=stamp-timedelta(days=4),tracked_out_at=stamp)
        store.qa=qa.id
        store.execution=execution.id
        db.add_all([ticket,qa,execution,MesExecutionEvent(org_id=org,operation_id=task.id,
            event_type_code="phase_changed",execution_id=execution.id,created_at=stamp)])
        db.commit()
    store.period=service.Period(org_id=org,supplier_id=supplier,start_on="2024-12-01",end_on="2024-12-31")
    return store


async def add_buyer(user, q):
    item = await service.update_buyer(user, service.BuyerInput(
        org_id=q.org_id, party={"name":"测试公司","account_no":"00123"}))
    return item["id"]


def test_bill_cycle(bills):
    async def run():
        user,q=bills.user,bills.period
        assert not (await service.listing(user,q.model_copy(update={"supplier_id":uuid4()})))["items"]
        with pytest.raises(AppException):
            await service.listing(user,q.model_copy(update={"org_id":uuid4()}))
        for kind,n in [("purchase",1),("outsource",2),("all",3)]:
            items=(await service.listing(user,q.model_copy(update={"kind":kind})))["items"]
            assert len(items)==n
        assert sorted(r["amount"] for r in items)==["10.00","3.02","92.25"]
        assert all(r["delivery_on"]==q.end_on for r in items)
        body=service.Create(**q.model_dump(),seller={"name":"供货商"},buyer_profile_id=await add_buyer(user,q),statement_on="2025-01-08",expected_total="105.27",
                            selections=list({r["selection"] for r in items}))
        with pytest.raises(AppException):
            await service.create(user,body.model_copy(update={"expected_total":0}))
        bill=await service.create(user,body)
        assert len(bill["lines"])==3 and bill["total"]=="105.27"
        assert not (await service.listing(user,q))["items"]
        with pytest.raises(AppException):
            await service.create(user,body)
        assert (await service.document(user,bill["id"],"void"))["status"]=="已作废"
        new=await service.create(user,body)
        assert (await service.document(user,new["id"],"confirm"))["status"]=="已对账"
        with pytest.raises(AppException):
            await service.document(user,new["id"],"void")
    asyncio.run(run())


def test_qa_and_reminder(bills):
    async def run():
        user,q=bills.user,bills.period
        with Session(bills.engine) as db:
            db.get(MesWorkOrderOperation,bills.qa).status_code="pending"
            db.commit()
        assert len((await service.listing(user,q))["items"])==1
        track=await service.tracking(user,q.org_id,None,None,None)
        assert track[0]["stage"]=="待 QA/QC" and track[0]["elapsed"]==4
        await progress.remind()
        progress.notify.assert_not_called()
        with Session(bills.engine) as db:
            ex=db.get(MesOperationExecution,bills.execution)
            ex.segment_type_code="external_wait"
            ex.status_code="in_progress"
            db.get(MesWorkOrderOperation,bills.task.id).status_code="in_progress"
            db.commit()
        await progress.remind()
        assert progress.notify.call_args.kwargs["actors"]=={"buyer":[user.user_id]}
        await service.policy(user,q.org_id,q.supplier_id,service.Policy(org_id=q.org_id,
            supplier_id=q.supplier_id,cutoff_day=25,notice_days=1))
        await progress.remind()
        assert progress.notify.call_count==1
        assert (await service.tracking(user,q.org_id,None,None,None))[0]["alert"]=="normal"
    asyncio.run(run())


def test_reminder_contract():
    from app.modules.notification_center.tenant_setup import builtin_scene_specs
    from app.modules.notification_center.scene_policies import is_in_app_only_scene
    from app.modules.mes.jobs import JOBS
    scene, = [s for s in builtin_scene_specs() if s["scene_key"] == "mes.outsource.due"]
    assert scene["routes"][0]["actor_key"] == "buyer"
    assert is_in_app_only_scene(scene["scene_key"])
    assert any(job.run == progress.remind for job in JOBS)


def test_modified_source_blocks_confirmation(bills):
    async def run():
        user,q=bills.user,bills.period
        items=(await service.listing(user,q))["items"]
        body=service.Create(**q.model_dump(),seller={"name":"供货商"},buyer_profile_id=await add_buyer(user,q),statement_on="2025-01-08",expected_total="105.27",
                            selections=list({r["selection"] for r in items}))
        bill=await service.create(user,body)
        with Session(bills.engine) as db:
            db.get(MesWorkOrderOperation,bills.qa).good_quantity=8
            db.commit()
        with pytest.raises(AppException,match="来源已变化"):
            await service.document(user,bill["id"],"confirm")
        assert (await service.document(user,bill["id"]))["total"]=="105.27"
        await service.document(user,bill["id"],"void")
        assert "82.00" in {r["amount"] for r in (await service.listing(user,q))["items"]}
    asyncio.run(run())


def test_statement_profiles(bills):
    async def run():
        user, q = bills.user, bills.period
        options = await service.party_options(user, q.org_id, q.supplier_id)
        assert options["seller"].phone == "0123" and not options["buyers"]
        items = (await service.listing(user, q))["items"]
        form = service.BuyerInput(org_id=q.org_id, is_default=True,
            party={"name": "购货公司", "account_no": "00123456789012345678", "address": "旧址"})
        form.id = (await service.update_buyer(user, form))["id"]
        body = service.Create(**q.model_dump(), seller=options["seller"], buyer_profile_id=form.id,
            statement_on="2025-01-08", expected_total="105.27", selections=list({r["selection"] for r in items}))
        with pytest.raises(AppException):
            await service.create(user, body.model_copy(update={"seller": service.Party(name="其他供应商")}))
        first = await service.create(user, body)
        await service.document(user, first["id"], "void")
        form.party.address = "新址"
        changed = await service.update_buyer(user, form)
        with pytest.raises(AppException, match="抬头"):
            await service.create(user, body)
        body.buyer_profile_id = changed["id"]
        second = await service.create(user, body)
        assert (await service.document(user, first["id"]))["buyer_profile"].address == "旧址"
        assert (await service.document(user, second["id"]))["buyer_profile"] == form.party
        opts = await service.party_options(user, q.org_id, q.supplier_id)
        assert opts["buyers"] == [changed]
        assert opts["seller"] == body.seller
        with Session(bills.engine) as db:
            rows = db.query(service.StatementProfile).all()
            assert len(rows) == 3
            assert all(form.party.account_no not in row.details_encrypted for row in rows)
        with pytest.raises(AppException):
            await service.party_options(user, uuid4(), q.supplier_id)
        user.permissions.remove(service.PROFILE)
        with pytest.raises(AppException):
            await service.party_options(user, q.org_id, q.supplier_id)
        with pytest.raises(AppException):
            await service.create(user, body)
        assert "buyer_profile" not in await service.document(user, second["id"])
        assert "seller_profile" not in (await service.listing(user, q))["records"][0]
    asyncio.run(run())


def test_buyer_defaults_and_disable(bills):
    async def run():
        user, q = bills.user, bills.period
        form = service.BuyerInput(org_id=q.org_id, party={"name":"甲公司"}, is_default=True)
        first = await service.update_buyer(user, form)
        with pytest.raises(AppException, match="同名"):
            await service.update_buyer(user, form)
        form.party.name = "乙公司"
        second = await service.update_buyer(user, form)
        rows = await service.buyers(user, q.org_id)
        assert len(rows) == 2
        assert [r["id"] for r in rows if r["is_default"]] == [second["id"]]
        form.id = second["id"]
        form.is_active = False
        with pytest.raises(AppException, match="停用"):
            await service.update_buyer(user, form)
        form.is_default = False
        form.id = (await service.update_buyer(user, form))["id"]
        options = await service.party_options(user, q.org_id, q.supplier_id)
        assert [r["id"] for r in options["buyers"]] == [first["id"]]
        form.party.name = "乙公司新名称"
        form.is_active = True
        await service.update_buyer(user, form)
        assert {r["party"].name for r in await service.buyers(user, q.org_id)} == {"甲公司","乙公司新名称"}
        with pytest.raises(AppException):
            await service.update_buyer(user, form.model_copy(update={"org_id":uuid4()}))
        user.permissions.remove(service.PROFILE)
        with pytest.raises(AppException):
            await service.buyers(user, q.org_id)
    asyncio.run(run())


def test_legacy_buyer_versions(bills):
    async def run():
        user, q = bills.user, bills.period
        with Session(bills.engine) as db:
            for phone in ("001", "002"):
                party = service.Party(name="旧公司", phone=phone)
                db.add(service.StatementProfile(org_id=q.org_id, name=party.name,
                    details_encrypted=service.cipher().encrypt(party.model_dump_json().encode()).decode()))
            db.commit()
        legacy, = await service.buyers(user, q.org_id)
        assert legacy["party"].phone == "002"
        await service.update_buyer(user, service.BuyerInput(
            org_id=q.org_id, id=legacy["id"], party={"name":"更名公司"}, is_default=True))
        current, = await service.buyers(user, q.org_id)
        assert current["party"].name == "更名公司" and current["is_default"]
    asyncio.run(run())


def test_import_profiles_atomic_and_scoped(bills):
    async def run():
        user, q = bills.user, bills.period
        buyer = service.BuyerInput(org_id=q.org_id, party={"name":"购方"}, is_default=True)
        seller = service.SellerInput(supplier_id=q.supplier_id, party={"name":"错误公司"})
        body = service.ProfileInput(org_id=q.org_id, buyer=buyer, seller=seller)
        with pytest.raises(AppException, match="供应商"):
            await service.update_profiles(user, body)
        assert not await service.buyers(user, q.org_id)
        assert not await service.sellers(user, q.org_id)
        seller.party.name = "供货商"
        seller.party.phone = "012345"
        both = await service.update_profiles(user, body)
        assert both["buyer"]["is_default"]
        assert both["seller"]["supplier_id"] == q.supplier_id
        assert await service.sellers(user, q.org_id) == [both["seller"]]
        buyer.id = both["buyer"]["id"]
        buyer.party.name = "购方更名"
        with pytest.raises(AppException, match="已有抬头"):
            await service.update_profiles(user, body)
        assert await service.buyers(user, q.org_id) == [both["buyer"]]
        seller.id = both["seller"]["id"]
        with pytest.raises(AppException):
            await service.update_profiles(user, body.model_copy(update={"org_id":uuid4()}))
        with pytest.raises(AppException):
            await service.update_profiles(user, body.model_copy(update={
                "seller":seller.model_copy(update={"supplier_id":uuid4()})}))
        with pytest.raises(AppException):
            await service.update_profiles(user, body.model_copy(update={
                "buyer":buyer.model_copy(update={"org_id":uuid4()})}))
        assert (await service.party_options(user, q.org_id, q.supplier_id))["seller"].phone == "012345"
        user.permissions.remove(service.PROFILE)
        with pytest.raises(AppException):
            await service.sellers(user, q.org_id)
        with pytest.raises(AppException):
            await service.update_profiles(user, body)
    asyncio.run(run())


def test_seller_history_and_disable(bills):
    async def run():
        user, q = bills.user, bills.period
        items = (await service.listing(user, q))["items"]
        body = service.Create(**q.model_dump(), seller={"name":"供货商","address":"原地址"},
            buyer_profile_id=await add_buyer(user,q), statement_on="2025-01-08",
            expected_total="105.27", selections=list({r["selection"] for r in items}))
        first = await service.create(user, body)
        await service.document(user, first["id"], "void")
        old, = await service.sellers(user, q.org_id)
        form = service.ProfileInput(org_id=q.org_id,seller=service.SellerInput(
            id=old["id"],supplier_id=q.supplier_id,party={"name":"供货商","address":"新地址"}))
        saved = (await service.update_profiles(user, form))["seller"]
        assert (await service.document(user,first["id"]))["seller_profile"].address == "原地址"
        assert (await service.party_options(user,q.org_id,q.supplier_id))["seller"].address == "新地址"
        body.seller_profile_id = old["id"]
        with pytest.raises(AppException,match="已更新"):
            await service.create(user,body)
        body.seller_profile_id = saved["id"]
        temporary = await service.create(user,body)
        assert (await service.document(user,temporary["id"]))["seller_profile"].address == "原地址"
        assert await service.sellers(user,q.org_id) == [saved]
        await service.document(user,temporary["id"],"void")
        form.seller.id = saved["id"]
        form.seller.is_active = False
        disabled = (await service.update_profiles(user,form))["seller"]
        with pytest.raises(AppException,match="停用"):
            await service.party_options(user,q.org_id,q.supplier_id)
        with pytest.raises(AppException,match="停用"):
            await service.create(user,body)
        form.seller.id = disabled["id"]
        form.seller.is_active = True
        await service.update_profiles(user,form)
        assert (await service.party_options(user,q.org_id,q.supplier_id))["seller"].address == "新地址"
    asyncio.run(run())
