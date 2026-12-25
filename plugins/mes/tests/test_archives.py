"""制造档案与采购价的持久化/范围回归；只使用内存 SQLite，不连接业务库。"""
import asyncio
from contextlib import asynccontextmanager
from datetime import date
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from pydantic import ValidationError
from sqlalchemy import create_engine, MetaData, Table, Column, Uuid, JSON, DateTime, String, event, select, func
from sqlalchemy.dialects.postgresql import ExcludeConstraint, JSONB
from sqlalchemy.orm import Session
from app.auth.schemas import AuthenticatedUser
from app.core.exceptions import AppException
from app.modules.mes import archive_service as module, archive_binding as binding
from app.modules.mes.archive_models import MesCustomer, MesCustomerAssignment, MesProjectStage, MesProcess, MesEquipment, MesProcessRequirement, MesProcessDependency, MesEquipmentProcess
from app.modules.mes.archive_repository import CUSTOMER_ASSIGN_PERMISSION, CUSTOMER_LIST_PERMISSION
from app.modules.mes.archive_service import archive_service as service, validate_graph, ARCHIVES
from app.modules.mes.archive_schemas import ArchiveQuery, ProcessBody
from app.modules.mes.delivery_repository import delivery_repository
from app.modules.mes.quotation_repository import repository as quotation_repository
from app.modules.mes.schemas import WorkOrderOperationCreate
from app.modules.inventory_pricing import service as prices
from app.modules.inventory_pricing.models import InvSupplierPrice
from app.modules.inventory_pricing.schemas import PriceBody


@pytest.fixture
def store(monkeypatch):
    from app.framework.db.registry import import_all_models
    import_all_models()
    engine = create_engine("sqlite:///:memory:")
    @event.listens_for(engine, "connect")
    def foreign_keys(connection, _): connection.execute("PRAGMA foreign_keys=ON")
    metadata = MetaData()
    for name in ("sys_org", "md_item", "md_supplier"):
        Table(name, metadata, Column("id", Uuid, primary_key=True))
    Table("sys_user", metadata, Column("id", Uuid, primary_key=True), Column("display_name", String), Column("deleted_at", DateTime))
    from app.modules.mes.archive_models import MesCustomerContact
    models = (MesCustomerContact, MesCustomer, MesCustomerAssignment, MesProjectStage, MesProcessRequirement, MesProcess, MesEquipment, MesProcessDependency, MesEquipmentProcess, InvSupplierPrice)
    for model in models:
        table = model.__table__.to_metadata(metadata)
        for constraint in list(table.constraints):
            if isinstance(constraint, ExcludeConstraint):
                constraint.ddl_if(dialect="postgresql")
        for column in table.columns:
            column.server_default = None
            if isinstance(column.type, JSONB): column.type = JSON()
    metadata.create_all(engine)
    org, other_org, user_id, other_user_id, supplier_id, item_id = (uuid4() for _ in range(6))
    permissions = [f"mes:archive:{resource}:{action}" for resource in ("customer", "stage", "process", "equipment", "requirement") for action in ("list", "manage")]
    permissions += ["inventory_supplier_price:manage", "inventory_supplier_price:list", "mes:work_order:create", CUSTOMER_ASSIGN_PERMISSION]
    actor = AuthenticatedUser(auth_user_id=uuid4(), tenant_id=uuid4(), tenant_no="test", tenant_schema="t_test", user_id=user_id,
        org_id=org, org_access_mode_code="all", permissions=permissions, permission_scopes={key: "all" for key in permissions})
    with engine.begin() as connection:
        for name, ids in (("sys_org", [org, other_org]), ("md_item", [item_id]), ("md_supplier", [supplier_id])):
            for identifier in ids: connection.execute(metadata.tables[name].insert().values(id=identifier))
        connection.execute(metadata.tables["sys_user"].insert(), [
            {"id": user_id, "display_name": "客户管理员"}, {"id": other_user_id, "display_name": "业务员甲"},
        ])
    class Adapter:
        def __init__(self, session): self.session = session
        async def execute(self, statement): return self.session.execute(statement)
        async def flush(self): self.session.flush()
        async def commit(self): self.session.commit()
        def add(self, row): self.session.add(row)
    @asynccontextmanager
    async def sessions():
        with Session(engine, expire_on_commit=False) as session:
            try: yield Adapter(session)
            except BaseException:
                session.rollback()
                raise
    monkeypatch.setattr(module, "get_session_context", sessions)
    monkeypatch.setattr(prices, "get_session_context", sessions)
    monkeypatch.setattr(module.repo, "lock_organization", AsyncMock())
    monkeypatch.setattr(prices.repo, "lock", AsyncMock())
    monkeypatch.setattr(prices.repo, "references", AsyncMock(return_value=(True, NS(unit_code="piece"), True)))
    return NS(actor=actor, org=org, other_org=other_org, other_user_id=other_user_id, engine=engine, sessions=sessions, supplier_id=supplier_id, item_id=item_id)


def body(store, **changes):
    return dict(org_id=store.org, record_no="A-01", record_name="档案一", **changes)


def test_equipment_multiple_processes_save_edit_and_selection(store):
    async def run():
        first = await service.save("processes", body(store), store.actor)
        second = await service.save("processes", {**body(store), "record_no": "P2"}, store.actor)
        machine = await service.save("equipment", {**body(store), "process_ids": [first["id"], second["id"]]}, store.actor)
        assert machine["process_id"] is None and set(machine["process_ids"]) == {first["id"], second["id"]}
        assert len(machine["process_labels"]) == 2
        options = await service.options("equipment", ArchiveQuery(org_id=store.org, applicable_process_id=second["id"]), store.actor)
        assert options["total"] == 1 and len(options["items"][0]["process_ids"]) == 2
        changed = await service.save("equipment", {**body(store), "version_no": machine["version_no"], "process_ids": [second["id"]]}, store.actor, machine["id"])
        assert changed["version_no"] == 2 and changed["process_id"] == second["id"]
        assert changed["process_ids"] == [second["id"]]
    asyncio.run(run())


def test_archive_save_version_organization_and_disabled_selection(store):
    async def run():
        created = await service.save("customers", body(store), store.actor)
        updated = await service.save("customers", {**body(store), "record_name": "新简称", "version_no": created["version_no"], "is_active": False}, store.actor, created["id"])
        assert updated["version_no"] == 2 and not updated["is_active"]
        with pytest.raises(AppException, match="已更新"):
            await service.save("customers", {**body(store), "version_no": 1}, store.actor, created["id"])
        with pytest.raises(AppException, match="不能变更"):
            await service.save("customers", {**body(store), "record_no": "CHANGED", "version_no": 2}, store.actor, created["id"])
        selected = await service.options("customers", ArchiveQuery(org_id=store.org), store.actor)
        assert selected["items"] == []
        async with store.sessions() as session:
            with pytest.raises(AppException, match="已停用"):
                await binding.customer_snapshot(session, NS(customer_id=created["id"]), store.org)
    asyncio.run(run())


def test_archive_cross_organization_links_and_cycles_rollback(store):
    async def run():
        foreign = await service.save("project-stages", {**body(store), "org_id": store.other_org}, store.actor)
        with pytest.raises(AppException, match="不属于当前组织"):
            await service.save("processes", {**body(store), "project_stage_id": foreign["id"]}, store.actor)
        first = await service.save("processes", body(store), store.actor)
        second = await service.save("processes", {**body(store), "record_no": "B-02", "previous_process_ids": [first["id"]]}, store.actor)
        with pytest.raises(AppException, match="形成循环"):
            await service.save("processes", {**body(store), "version_no": 1, "previous_process_ids": [second["id"]]}, store.actor, first["id"])
        with Session(store.engine) as session:
            assert session.scalar(select(func.count()).select_from(MesProcess)) == 2
            assert session.scalar(select(func.count()).select_from(MesProcessDependency)) == 1
    asyncio.run(run())


def test_archives_require_own_permission_and_options_do_not_publish_customer_notes(store):
    async def run():
        await service.save("customers", body(store, description="内部说明"), store.actor)
        store.actor.permissions = ["mes:work_order:create"]
        result = await service.options("customers", ArchiveQuery(org_id=store.org), store.actor)
        assert len(result["items"]) == 1 and "description" not in result["items"][0]
        assert not {"created_by", "updated_by", "pricing_description"} & result["items"][0].keys()
        with pytest.raises(AppException, match="缺少"):
            await service.page("customers", ArchiveQuery(), store.actor)
        with pytest.raises(AppException, match="缺少"):
            await service.save("customers", body(store), store.actor)
        store.actor.permissions = ["mes:archive:process:manage"]
        with pytest.raises(AppException, match="选用权限"):
            await service.options("customers", ArchiveQuery(org_id=store.org), store.actor)
    asyncio.run(run())


def test_operation_binding_snapshots_requirements_equipment_and_precedence(store):
    async def run():
        stage = await service.save("project-stages", body(store), store.actor)
        requirement = await service.save("requirements", body(store, description="边缘去毛刺"), store.actor)
        process = await service.save("processes", {**body(store), "record_name": "CNC", "project_stage_id": stage["id"], "requirement_id": requirement["id"], "is_quality_required": True}, store.actor)
        equipment = await service.save("equipment", {**body(store), "process_id": process["id"], "work_center_name": "车间一"}, store.actor)
        op = WorkOrderOperationCreate(operation_no="10", operation_name="客户端名称", process_id=process["id"], equipment_id=equipment["id"])
        async with store.sessions() as session:
            snapshot = (await binding.prepare_operations(session, [op], store.org))[0]
            assert op.operation_name == "CNC" and op.workstation_name == equipment["record_no"]
            assert op.is_quality_required and "边缘去毛刺" in op.operation_description
            assert snapshot["project_stage_id"] == stage["id"] and snapshot["requirement_id"] == requirement["id"]
        old = NS(operation_no="10", operation_name_snapshot=op.operation_name, operation_description=op.operation_description,
            work_center_name_snapshot=op.work_center_name, workstation_name_snapshot=op.workstation_name, is_quality_required=True, **snapshot)
        # 后续编辑使用服务端返回的工单定义，其中包含当时自动选用的默认要求 ID。
        op.requirement_id = snapshot["requirement_id"]
        await service.save("processes", {**body(store), "record_name": "修改后的工艺", "is_active": False, "version_no": 1}, store.actor, process["id"])
        async with store.sessions() as session:
            assert await binding.prepare_operations(session, [op], store.org, [old]) == [snapshot]
            assert op.operation_name == "CNC"
            with pytest.raises(AppException, match="已停用"):
                await binding.prepare_operations(session, [op], store.org)
        await service.save("processes", {**body(store), "version_no": 2}, store.actor, process["id"])
        second = await service.save("processes", {**body(store), "record_no": "B-02", "previous_process_ids": [process["id"]]}, store.actor)
        later = WorkOrderOperationCreate(operation_no="20", operation_name="后工艺", process_id=second["id"])
        async with store.sessions() as session:
            with pytest.raises(AppException, match="缺少前置工艺"):
                await binding.prepare_operations(session, [later], store.org)
    asyncio.run(run())


def test_equipment_cannot_be_bound_to_another_process(store):
    async def run():
        first = await service.save("processes", body(store), store.actor)
        second = await service.save("processes", {**body(store), "record_no": "B-02"}, store.actor)
        equipment = await service.save("equipment", {**body(store), "process_id": first["id"]}, store.actor)
        op = WorkOrderOperationCreate(operation_no="10", operation_name="工序", process_id=second["id"], equipment_id=equipment["id"])
        async with store.sessions() as session:
            with pytest.raises(AppException, match="所属工艺"):
                await binding.prepare_operations(session, [op], store.org)
    asyncio.run(run())


def test_process_prerequisites_explain_missing_and_wrong_order_and_allow_valid_route(store):
    async def run():
        cutting = await service.save("processes", {**body(store), "record_name": "下料"}, store.actor)
        milling = await service.save("processes", {**body(store), "record_no": "CNC-01", "record_name": "CNC 铣削",
            "previous_process_ids": [cutting["id"]]}, store.actor)
        def op(identifier, number):
            return WorkOrderOperationCreate(operation_no=number, operation_name="选用工艺", process_id=identifier)
        async with store.sessions() as session:
            with pytest.raises(AppException) as error:
                await binding.prepare_operations(session, [op(milling["id"], "20")], store.org)
            assert error.value.status_code == 409
            assert "工序 20（CNC 铣削）" in str(error.value) and "缺少前置工艺“A-01 · 下料”" in str(error.value)
            with pytest.raises(AppException, match="移到本工序之前"):
                await binding.prepare_operations(session, [op(milling["id"], "20"), op(cutting["id"], "10")], store.org)
            result = await binding.prepare_operations(session, [op(cutting["id"], "10"), op(milling["id"], "20")], store.org)
            assert [row["process_id"] for row in result] == [cutting["id"], milling["id"]]
        options = await service.options("processes", ArchiveQuery(org_id=store.org), store.actor)
        selected = next(row for row in options["items"] if row["id"] == milling["id"])
        assert selected["previous_process_ids"] == [cutting["id"]]
        assert selected["previous_process_names"] == "A-01 · 下料"
    asyncio.run(run())


def price(store, **changes):
    return PriceBody(**{**dict(org_id=store.org, supplier_id=store.supplier_id, item_id=store.item_id, unit_price="12.34",
        valid_from="2026-01-01", valid_to="2026-02-01"), **changes})


def test_price_period_overlap_adjacent_dates_and_reactivation(store):
    async def run():
        first = await prices.price_service.save(price(store), store.actor)
        await prices.price_service.save(price(store, valid_from="2026-02-01", valid_to=None), store.actor)
        with pytest.raises(AppException, match="重叠有效期"):
            await prices.price_service.save(price(store, valid_from="2026-01-15", valid_to="2026-03-01"), store.actor)
        inactive = await prices.price_service.save(price(store, is_active=False), store.actor)
        with pytest.raises(AppException, match="重叠有效期"):
            await prices.price_service.save(price(store, version_no=1), store.actor, inactive["id"])
        assert first["unit_code"] == "piece" and first["unit_price"] == "12.34"
        with Session(store.engine) as session:
            assert session.scalar(select(func.count()).select_from(InvSupplierPrice)) == 3
    asyncio.run(run())


def test_price_stale_version_and_retired_source_can_be_deactivated(store, monkeypatch):
    async def run():
        first = await prices.price_service.save(price(store), store.actor)
        monkeypatch.setattr(prices.repo, "references", AsyncMock(return_value=(False, None, False)))
        inactive = await prices.price_service.save(price(store, is_active=False, version_no=1), store.actor, first["id"])
        assert not inactive["is_active"]
        prices.repo.references.assert_not_awaited()
        with pytest.raises(AppException, match="已更新"):
            await prices.price_service.save(price(store, version_no=1), store.actor, first["id"])
    asyncio.run(run())


@pytest.mark.parametrize("changes", [{"unit_price": "NaN"}, {"unit_price": "0.001"}, {"unit_price": "-1"}, {"valid_to": "2025-12-31"}])
def test_price_rejects_invalid_amount_and_period(store, changes):
    with pytest.raises(ValidationError): price(store, **changes)


def test_customer_self_scope_limits_listing_modification_and_selection(store):
    async def run():
        foreign = await service.save("customers", body(store), store.actor)
        owner = store.actor.model_copy(update={"user_id": store.other_user_id})
        await service.save("customers", {**body(store), "org_id": store.other_org}, owner)
        sales = owner.model_copy(update={
            "org_access_mode_code": "primary_only",
            "permissions": ["mes:archive:customer:list", "mes:archive:customer:manage",
                            "mes:work_order:create", "mes:quotation:manage", "mes:shipment:manage"],
            "permission_scopes": {"mes:archive:customer:list": "self", "mes:archive:customer:manage": "organization",
                                  "mes:work_order:create": "organization", "mes:quotation:manage": "organization",
                                  "mes:shipment:manage": "organization"},
        })
        owned_body = {**body(store), "record_no": "A-02"}
        owned = await service.save("customers", owned_body, sales)
        assert owned["sales_user_id"] == sales.user_id and owned["sales_user_name"] == "业务员甲"
        page = await service.page("customers", ArchiveQuery(page_size=1), sales)
        assert page["total"] == 1 and [row["id"] for row in page["items"]] == [owned["id"]]
        assert (await service.page("customers", ArchiveQuery(keyword="A-01"), sales))["total"] == 0
        assert (await service.page("customers", ArchiveQuery(), store.actor))["total"] == 3

        with pytest.raises(AppException, match="无权修改"):
            await service.save("customers", {**body(store), "version_no": 1}, sales, foreign["id"])
        updated = await service.save("customers", {**owned_body, "version_no": 1}, sales, owned["id"])
        assert updated["version_no"] == 2

        sales.permissions.remove("mes:archive:customer:manage")
        options = await service.options("customers", ArchiveQuery(org_id=store.org), sales)
        assert options["total"] == 1 and [row["id"] for row in options["items"]] == [owned["id"]]
        async with store.sessions() as session:
            quotes = await quotation_repository.customers(session, store.org, sales)
            assert [row.id for row in quotes] == [owned["id"]]
            with pytest.raises(AppException, match="无权选用"):
                await quotation_repository.customer(session, foreign["id"], store.org, sales)
            shipments = await delivery_repository.customer_options(session, sales, "", 20)
            assert [row[0].id for row in shipments] == [owned["id"]]
            assert await delivery_repository.customer(session, foreign["id"], sales) is None
            with pytest.raises(AppException, match="关联档案不存在"):
                await binding.customer_snapshot(session, NS(customer_id=foreign["id"]), store.org,
                    user=sales, permission="mes:work_order:create")

        sales.permission_scopes["mes:archive:customer:list"] = "related"
        assert (await service.page("customers", ArchiveQuery(), sales))["total"] == 0
    asyncio.run(run())


def test_admin_assigns_legacy_customer_and_reassignment_changes_access(store, monkeypatch):
    manager = store.actor
    sales = manager.model_copy(update={
        "user_id": store.other_user_id,
        "permissions": [CUSTOMER_LIST_PERMISSION, "mes:archive:customer:manage", "mes:quotation:manage"],
        "permission_scopes": {CUSTOMER_LIST_PERMISSION: "self", "mes:archive:customer:manage": "self",
                              "mes:quotation:manage": "all"},
    })
    choices = AsyncMock(return_value=[{"id": sales.user_id, "name": "业务员甲"}])
    reference = AsyncMock()
    monkeypatch.setattr(module, "business_assignee_options", choices)
    monkeypatch.setattr(module, "business_assignee_reference", reference)
    with Session(store.engine) as session:
        legacy = MesCustomer(org_id=store.org, customer_no="A-01", customer_name="档案一", created_by=manager.user_id)
        session.add(legacy)
        session.flush()
        identifier = legacy.id
        session.commit()

    async def run():
        assert (await service.page("customers", ArchiveQuery(), manager))["items"][0]["sales_user_id"] is None
        assert (await service.page("customers", ArchiveQuery(), sales))["total"] == 0
        with pytest.raises(AppException, match="权限"):
            await service.salespeople(store.org, "", sales)
        assert (await service.salespeople(store.org, "甲", manager))[0]["id"] == sales.user_id
        choices.assert_awaited_once()
        assert choices.call_args.kwargs["required_permissions"] == [CUSTOMER_LIST_PERMISSION]

        request = {**body(store), "version_no": 1, "sales_user_id": sales.user_id}
        reference.side_effect = AppException("所选账号无权办理该组织业务", 409)
        with pytest.raises(AppException, match="无权办理"):
            await service.save("customers", request, manager, identifier)
        reference.side_effect = None
        updated = await service.save("customers", request, manager, identifier)
        assert updated["created_by"] == manager.user_id and updated["sales_user_id"] == sales.user_id
        assert reference.call_args.args[2:] == (store.org, CUSTOMER_ASSIGN_PERMISSION, sales.user_id)
        assert (await service.page("customers", ArchiveQuery(), sales))["items"][0]["id"] == identifier
        async with store.sessions() as session:
            assert (await quotation_repository.customer(session, identifier, store.org, sales)).id == identifier

        reassignment = {**body(store), "version_no": updated["version_no"], "sales_user_id": manager.user_id}
        with pytest.raises(AppException, match="权限"):
            await service.save("customers", reassignment, sales, identifier)
        with pytest.raises(AppException, match="权限"):
            await service.save("customers", {**reassignment, "record_no": "A-02"}, sales)
        await service.save("customers", reassignment, manager, identifier)
        assert (await service.page("customers", ArchiveQuery(), sales))["total"] == 0
        async with store.sessions() as session:
            with pytest.raises(AppException, match="无权选用"):
                await quotation_repository.customer(session, identifier, store.org, sales)

    asyncio.run(run())
    with Session(store.engine) as session:
        assignments = session.scalars(select(MesCustomerAssignment).order_by(MesCustomerAssignment.valid_from)).all()
        assert [row.sales_user_id for row in assignments] == [sales.user_id, manager.user_id]
        assert assignments[0].valid_to == assignments[1].valid_from
        assert assignments[1].valid_to is None


def test_new_archives_and_prices_are_not_automatically_published_as_ai_tools():
    from app.integrations.harness_api_policy import http_registry
    registry = http_registry()
    assert registry.resolve("GET", "/api/inventory_supplier_price") is None
    assert registry.resolve("POST", "/api/inventory_supplier_price") is None
    assert registry.resolve("GET", "/api/mes/archives/customers") is None
    assert registry.resolve("POST", "/api/mes/archives/customers/search") is None
    assert registry.resolve("GET", "/api/mes/archives/customers/salespeople") is None


def test_scheduling_equipment_options_filter_compatible_devices_before_pagination(store):
    async def run():
        first = await service.save("processes", body(store), store.actor)
        second = await service.save("processes", {**body(store), "record_no": "P2"}, store.actor)
        with Session(store.engine) as session:
            rows = [MesEquipment(org_id=store.org, equipment_no=f"A-{index:03}", equipment_name="其他工艺", process_id=second["id"]) for index in range(55)]
            rows += [MesEquipment(org_id=store.org, equipment_no="Y-GENERIC", equipment_name="通用设备"),
                MesEquipment(org_id=store.org, equipment_no="Z-MATCH", equipment_name="适用设备", process_id=first["id"]),
                MesEquipment(org_id=store.org, equipment_no="X-INACTIVE", equipment_name="停用设备", process_id=first["id"], is_active=False),
                MesEquipment(org_id=store.other_org, equipment_no="X-FOREIGN", equipment_name="其他组织", process_id=first["id"])]
            session.add_all(rows); session.commit()
        store.actor.permissions = ["mes:schedule:manage"]
        store.actor.permission_scopes = {"mes:schedule:manage": "all"}
        selected = await service.options("equipment", ArchiveQuery(org_id=store.org, applicable_process_id=first["id"], page_size=1, page=2), store.actor)
        assert selected["total"] == 2 and selected["items"][0]["record_no"] == "Z-MATCH"
        assert "description" not in selected["items"][0]
        generic = await service.options("equipment", ArchiveQuery(org_id=store.org, generic_equipment_only=True), store.actor)
        assert generic["total"] == 1 and generic["items"][0]["record_no"] == "Y-GENERIC"
    asyncio.run(run())


def test_customer_contact_scope_encryption_and_partial_updates(store, monkeypatch):
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from app.modules.mes import customer_contact
    from app.modules.mes.archive_models import MesCustomerContact
    from app.modules.mes.archive_repository import CUSTOMER_CONTACT_PERMISSION as key
    cipher = AESGCM(AESGCM.generate_key(bit_length=256))
    monkeypatch.setattr(customer_contact, "contact_cipher", lambda: cipher)
    owner = store.actor.model_copy(update={
        "permissions": [*store.actor.permissions, key],
        "permission_scopes": {**store.actor.permission_scopes, key: "self"},
    })
    other = owner.model_copy(update={"user_id": store.other_user_id})
    fields = dict(company_name="示例公司", company_address="示例地址", contact_name="测试人", contact_info="test@example.org")

    async def read(actor):
        return (await service.page("customers", ArchiveQuery(), actor))["items"][0]

    async def run():
        created = await service.save("customers", body(store, contact=fields), owner)
        assert (await read(owner))["contact"] == fields
        assert "contact" not in await read(other)
        assert "contact" not in await read(store.actor)
        async with module.get_session_context() as session:
            shipment = NS(org_id=store.org, customer_no_snapshot=body(store)["record_no"])
            async def assigned(session, user, org_id, permission, assignee_id):
                assert org_id == store.org and permission == key
                return {"contact_name": "Sales"} if assignee_id == owner.user_id else {}
            monkeypatch.setattr(module, "assigned_business_contact", assigned)
            buyer, seller = await service.shipment_contacts(session, shipment, owner)
            assert buyer.model_dump() == fields and seller["contact_name"] == "Sales"
            assert await service.shipment_contacts(session, shipment, other) == (None, {})
            assert await service.shipment_contacts(session, shipment, store.actor) == (None, {})
            shipment.org_id = uuid4()
            assert await service.shipment_contacts(session, shipment, owner) == (None, {})
        for word in ("示例公", "试人", " TEST@Example ", "A-01", "档案一"):
            page = await service.page("customers", ArchiveQuery(keyword=word), owner)
            assert page["total"] == 1 and page["items"][0]["id"] == created["id"]
        for actor in (store.actor, other):
            assert (await service.page("customers", ArchiveQuery(keyword="示例公"), actor))["total"] == 0
            assert (await service.page("customers", ArchiveQuery(keyword="A-01"), actor))["total"] == 1
        for word in ("示例地址", "_", "%"):
            assert (await service.page("customers", ArchiveQuery(keyword=word), owner))["total"] == 0
        assert (await service.options("customers", ArchiveQuery(org_id=store.org, keyword="示例公"), owner))["total"] == 0
        assert "contact" not in (await service.options("customers", ArchiveQuery(org_id=store.org), owner))["items"][0]
        with Session(store.engine) as session:
            row = session.scalars(select(MesCustomerContact)).one()
            assert all(value not in row.contact_encrypted for value in fields.values())
            with pytest.raises(AppException):
                customer_contact.decrypt_contact(owner.model_copy(update={"tenant_id": uuid4()}), row)
        for actor in (store.actor, other):
            with pytest.raises(AppException):
                await service.save("customers", body(store, version_no=1, contact=fields), actor, created["id"])
        await service.save("customers", body(store, version_no=1), store.actor, created["id"])
        assert (await read(owner))["contact"] == fields
        await service.save("customers", body(store, version_no=2, contact={"contact_info": None}), owner, created["id"])
        assert (await read(owner))["contact"] == {**fields, "contact_info": None}
        assert (await service.page("customers", ArchiveQuery(keyword="test@"), owner))["total"] == 0
        second = await service.save("customers", {
            **body(store), "record_no": "A-02", "record_name": "示例公司二", "is_active": False,
            "contact": {"company_name": "示例公司二", "contact_info": "13812345678"},
        }, owner)
        page = await service.page("customers", ArchiveQuery(keyword="示例公司", page=2, page_size=1), owner)
        assert page["total"] == 2 and page["items"][0]["id"] == second["id"]
        assert (await service.page("customers", ArchiveQuery(keyword="123456", is_active=False), owner))["total"] == 1
        assert (await service.page("customers", ArchiveQuery(keyword="示例公司", is_active=True), owner))["total"] == 1

    asyncio.run(run())
