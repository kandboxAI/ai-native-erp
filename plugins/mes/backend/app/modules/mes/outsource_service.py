"""采购负责下单，委外发出及检验与原有生产执行共用工单锁和事务。"""
from collections import defaultdict
from datetime import date
from decimal import Decimal, ROUND_HALF_UP, localcontext
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator
from app.core.exceptions import AppException
from app.framework.db.ids import uuid7
from app.framework.db.session import get_session_context
from app.modules.inventory import public as stock
from app.modules.supplier.public import active_supplier_name, supplier_options
from app.modules.pur.public import drawing_package
from . import outsource_repository as repo
from .inventory_repository import inventory_repository
from .inventory_schemas import InventoryPostingBody
from .inventory_service import active, inventory_service
from .models import MesOutsourceOrder, MesOutsourceCancellation
from .repository import repository
from .service import service
from .warehouse_policy import allows


class OrderInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    version_no: int
    supplier_id: UUID
    supply_key: Literal["supplier", "provided", "agency"]
    unit_price: Decimal = Field(gt=0, max_digits=18, decimal_places=2)
    expected_on: date
    receipt_warehouse_id: UUID | None = None
    issue_warehouse_id: UUID | None = None
    material_item_id: UUID | None = None
    material_lot_id: UUID | None = None
    material_quantity: Decimal | None = Field(default=None, gt=0, max_digits=18, decimal_places=3)
    agency_material_name: str | None = Field(default=None, min_length=1, max_length=128)
    agency_specification: str | None = Field(default=None, min_length=1, max_length=256)
    agency_unit: str | None = Field(default=None, min_length=1, max_length=32)
    agency_unit_price: Decimal | None = Field(default=None, gt=0, max_digits=18, decimal_places=2)
    note: str | None = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def validate_agency(self):
        fields = (self.agency_material_name, self.agency_specification, self.agency_unit, self.agency_unit_price)
        if self.supply_key == "agency":
            if not all(fields) or not self.material_quantity:
                raise ValueError("请填写代购材料名称、规格、单位、数量和单价")
            if self.material_item_id or self.material_lot_id or self.issue_warehouse_id:
                raise ValueError("代购材料由供应商直接收料，不能指定我方库存物料、批次或发料仓")
        elif any(fields):
            raise ValueError("只有代购材料可以填写代购明细")
        return self


def classify(task, order, operations):
    previous = max((op for op in operations if op.sequence_no < task.sequence_no),
                   key=lambda op: op.sequence_no, default=None)
    whole = order.processing_type_code == "outsourced" and all(
        op.id == task.id or (op.purchase_kind_key and op.sequence_no < task.sequence_no) for op in operations)
    source = "stock" if not previous else "cutting" if previous.purchase_kind_key else "wip"
    return whole, source


def ticket_detail(ticket, quantity):
    data = ticket.model_dump(include={"order_no", "supplier_id", "supplier_name_snapshot",
        "supply_key", "unit_price", "expected_on", "material_name_snapshot", "material_quantity",
        "agency_material_name", "agency_specification", "agency_unit", "agency_unit_price", "note", "created_at"})
    with localcontext() as ctx:
        ctx.prec = 40
        ctx.rounding = ROUND_HALF_UP
        cents = Decimal("0.01")
        processing = (quantity * ticket.unit_price).quantize(cents)
        material = Decimal("0.00")
        if ticket.supply_key == "agency":
            material = (ticket.material_quantity * ticket.agency_unit_price).quantize(cents)
        return dict(data, processing_amount=str(processing), material_amount=str(material),
                    total_amount=str(processing + material))


def summary(task, order, ticket, operations):
    whole, source = classify(task, order, operations)
    return dict(id=task.id, version_no=task.version_no, org_id=task.org_id, number=order.work_order_no,
        product=order.product_item_name_snapshot, drawing=order.product_item_no_snapshot,
        revision=order.drawing_revision_label, operation=task.operation_name_snapshot,
        quantity=task.planned_quantity, unit=order.unit_code, good=task.good_quantity,
        is_whole=ticket.is_whole if ticket else whole, source=source,
        inspect=task.is_quality_required or whole, status=task.status_code,
        paused=order.status_code == "paused" or order.is_process_change_pending,
        ticket=ticket_detail(ticket, task.planned_quantity) if ticket else None)


class CancelInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    version_no: int
    order_no: str = Field(min_length=1, max_length=64)
    reason: str = Field(min_length=1, max_length=500)


async def cancel(identifier, body: CancelInput, user):
    async with get_session_context() as session:
        pair = await repository.get_task(session, identifier, user, for_update=True, permission="pur:order:manage")
        if not pair or not await repo.rows(session, user, identifier):
            raise AppException("委外任务不存在或无权操作", 404)
        task, order = pair
        service._check_version(task, body.version_no)
        service._ensure_order_executable(order)
        await service._ensure_no_pending_change(session, order.id)
        if (not task.outsource_order_id or order.is_process_change_pending or
                task.status_code not in {"pending", "dispatched"}):
            raise AppException("仅可撤销待发出的委外加工单，工艺变更期间不能撤销", 409)
        ticket = await repo.linked(session, task)
        if ticket.order_no != body.order_no:
            raise AppException("委外加工单已变化，请刷新后重试", 409)
        if task.good_quantity or task.scrap_quantity or task.rework_quantity or await repo.has_activity(session, task):
            raise AppException("该工序已有执行、报工或库存记录，不能直接撤销委外单", 409)
        operations = await repository.work_order_operations(session, order.id)
        _, source = classify(task, order, operations)
        repository.add(session, MesOutsourceCancellation(
            org_id=order.org_id, outsource_order_id=ticket.id, operation_id=task.id,
            operation_name_snapshot=task.operation_name_snapshot, quantity_snapshot=task.planned_quantity,
            is_inspection_required=task.is_quality_required or ticket.is_whole, source_key=source,
            reason=body.reason, operator_name_snapshot=user.display_name,
            created_by=user.user_id, updated_by=user.user_id))
        task.outsource_order_id = None
        service._touch(task, order, user)
        await session.commit()
        return {"order_no": body.order_no}


async def listing(user):
    async with get_session_context() as session:
        rows = await repo.rows(session, user)
        grouped = defaultdict(list)
        for op in await repository.operations_for_orders(session, {task.work_order_id for task, _, _ in rows}):
            grouped[op.work_order_id].append(op)
        times = await repo.milestones(session, [task.id for task, _, ticket in rows if ticket])
        items = [dict(summary(task, order, ticket, grouped[order.id]),
                      **times.get(task.id, {"has_returned": False})) for task, order, ticket in rows]
        for task, order, ticket, record in await repo.history(session, user):
            items.append(dict(id=task.id, version_no=task.version_no, org_id=task.org_id,
                number=order.work_order_no, product=order.product_item_name_snapshot,
                drawing=order.product_item_no_snapshot, revision=order.drawing_revision_label,
                operation=record.operation_name_snapshot, quantity=record.quantity_snapshot,
                unit=order.unit_code, good=0, is_whole=ticket.is_whole, source=record.source_key,
                inspect=record.is_inspection_required, status="cancelled", paused=False,
                cancelled_at=record.created_at, cancelled_by_name=record.operator_name_snapshot,
                cancellation_reason=record.reason, ticket=ticket_detail(ticket, record.quantity_snapshot)))
        return dict(items=items, suppliers=await supplier_options(session))


async def drawings(identifier, user, *, preview=False):
    from .purchase_service import Cutting
    async with get_session_context() as session:
        rows = await repo.rows(session, user, identifier)
        if not rows:
            raise AppException("委外任务不存在或无权查看", 404)
        source = Cutting(*rows[0][:2])
        if preview:
            return await source.files(session)
        return await drawing_package(session, [source])


async def warehouse(session, identifier, purpose, org_id, user):
    permission = "inventory_inbound:create" if purpose == "receipt" else "inventory_outbound:create"
    options = await stock.list_stock_warehouses(session, user, permission, scope_key="mes")
    if not any(str(row["id"]) == str(identifier) and str(row["org_id"]) == str(org_id)
               and allows(row, purpose) for row in options):
        raise AppException("请选择本组织可用且用途正确的仓库", 409)


async def place(identifier, body, user):
    async with get_session_context() as session:
        pair = await repository.get_task(session, identifier, user, for_update=True, permission="pur:order:manage")
        if not pair or not await repo.rows(session, user, identifier):
            raise AppException("委外任务不存在或无权操作", 404)
        task, order = pair
        service._check_version(task, body.version_no)
        service._ensure_order_executable(order)
        await service._ensure_no_pending_change(session, order.id)
        if task.outsource_order_id or order.is_process_change_pending:
            raise AppException("已下单或正在变更工艺，不能生成委外加工单", 409)
        operations = await repository.work_order_operations(session, order.id)
        whole, source = classify(task, order, operations)
        if task.planned_quantity <= 0 or task.planned_quantity > order.planned_quantity:
            raise AppException("委外数量必须为正且不能超过工单计划", 409)
        supplier = await active_supplier_name(session, body.supplier_id)
        if not supplier:
            raise AppException("供应商不存在或已停用", 409)
        if whole:
            await warehouse(session, body.receipt_warehouse_id, "receipt", order.org_id, user)
            task.is_quality_required = True
        elif body.receipt_warehouse_id:
            raise AppException("单工序委外沿用生产流转，不能指定成品仓")
        if source == "cutting" and body.supply_key != "provided":
            raise AppException("前序已采购下料，请选择我方供料")
        material = None
        if source == "stock" and body.supply_key == "provided":
            if not body.material_item_id or not body.material_quantity or body.material_item_id == order.product_item_id:
                raise AppException("请选择原料并填写供料数量")
            await warehouse(session, body.issue_warehouse_id, "issue", order.org_id, user)
            item = await stock.get_active_item(session, body.material_item_id)
            if item and len(f"{item.item_name}（{item.unit_code}）") > 256:
                raise AppException("物料名称和单位过长，请先核对物料档案")
            if not item or getattr(item, "is_serial_controlled", False):
                raise AppException("原料不可用或需要序列号跟踪")
            if body.material_lot_id and not any(str(row["id"]) == str(body.material_lot_id)
                    for row in await stock.list_item_lots(session, item.id)):
                raise AppException("请选择该原料的有效批次")
            material = f"{item.item_name}（{item.unit_code}）"
        elif body.supply_key != "agency" and any((body.material_item_id, body.material_quantity,
                                                  body.material_lot_id, body.issue_warehouse_id)):
            raise AppException("该供料方式无需另行领料")
        ticket = MesOutsourceOrder(**body.model_dump(exclude={"version_no"}), org_id=order.org_id,
            work_order_id=order.id, order_no="WW" + uuid7().hex.upper(), is_whole=whole,
            supplier_name_snapshot=supplier, material_name_snapshot=material,
            created_by=user.user_id, updated_by=user.user_id)
        repository.add(session, ticket)
        await session.flush()
        task.outsource_order_id = ticket.id
        service._touch(task, order, user)
        result = summary(task, order, ticket, operations)
        await session.commit()
        return result


async def post(session, order, task, user, ticket, kind, quantity):
    receipt = kind == "receipt"
    prefix = "inventory_inbound" if receipt else "inventory_outbound"
    if not {"mes:inventory:manage", prefix+":create", prefix+":confirm"}.issubset(user.permissions) or not (
            await inventory_repository.order(session, order.id, user)):
        raise AppException("缺少工单库存管理及对应出入库制单、确认权限", 403)
    body = InventoryPostingBody(work_order_id=order.id, operation_id=task.id, posting_type_code=kind,
        item_id=order.product_item_id if receipt else ticket.material_item_id,
        warehouse_id=ticket.receipt_warehouse_id if receipt else ticket.issue_warehouse_id,
        lot_id=None if receipt else ticket.material_lot_id, quantity=quantity,
        note=ticket.order_no + (" 委外合格入库" if receipt else " 委外供料"),
        idempotency_key=f"outsource:{ticket.id}:{kind}:{task.version_no}")
    row = await inventory_service.post_in_session(session, order, body, user)
    states = await stock.get_stock_order_states(session, [row.stock_order_id])
    if not active(states.get(row.stock_order_id), confirmed=True):
        raise AppException("委外库存单据未能直接记账，请检查库存审批配置，本次操作已回滚", 409)


async def dispatch(session, order, task, user):
    ticket = await repo.linked(session, task)
    if ticket.supply_key != "provided" or not ticket.material_item_id:
        return
    remaining = ticket.material_quantity
    for row, state in await inventory_service.snapshot(session, order.id):
        if row.posting_type_code not in {"issue", "return"} or row.item_id != ticket.material_item_id or not active(state):
            continue
        if row.operation_id is None:
            raise AppException("工单有同物料未指定工序的领退料，请核对后再发出", 409)
        if row.operation_id != task.id:
            continue
        if not active(state, confirmed=True) or row.warehouse_id != ticket.issue_warehouse_id or (
                ticket.material_lot_id and ticket.material_lot_id != row.lot_id):
            raise AppException("存在未记账或仓库、批次不一致的领退料，请核对后再发出", 409)
        remaining += row.quantity if row.posting_type_code == "return" else -row.quantity
    if remaining < 0 or remaining > ticket.material_quantity:
        raise AppException("已领数量与委外供料数量不符", 409)
    if remaining:
        await post(session, order, task, user, ticket, "issue", remaining)


async def receive(session, order, task, user):
    if not getattr(task, "outsource_order_id", None) or task.status_code != "completed" or task.good_quantity <= 0:
        return
    ticket = await repo.linked(session, task)
    if ticket.is_whole:
        await session.flush()
        await post(session, order, task, user, ticket, "receipt", task.good_quantity)
