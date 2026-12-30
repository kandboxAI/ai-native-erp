"""按图采购适配。同一道下料工序按材料明细生成采购需求，锁内启动或结清，事务由采购入口提交。"""
from app.core.exceptions import AppException
from app.framework.db.models import utc_now
from app.modules.file.service import file_item
from app.modules.inventory import public as stock
from app.modules.inventory.stock_order.tracking import register_tracking_provider
from app.modules.pur.public import register_source, material_batches
from .drawing_service import current_files
from .inventory_repository import inventory_repository
from .models import MesOperationExecution, MesOperationMaterialRequirement
from .purchase_repository import demands, cutting_lines, source_operations
from .repository import repository
from .service import service
from .warehouse_policy import allows


async def sync_phases(session, task, user, status):
    """采购整批执行。齐套后同步本工序各计划批次，不变更后续生产首件检验。"""
    from .schedule_execution import touch
    from .schedule_execution_repository import repository as phases
    records = await phases.phases(session, task.id)
    expected = "pending" if status == "in_progress" else "in_progress"
    if records and (sum(phase.planned_quantity for phase, _, _ in records) != task.planned_quantity or
                    any(phase.status_code != expected or phase.is_rework for phase, _, _ in records)):
        raise AppException("下料工序与正式排程批次数量或状态不符，请核对排程", 409)
    for phase, _, _ in records:
        phase.status_code = status
        touch(phase, user)


async def require_material_issue(session, order, task, operations, user):
    """仅在紧接采购下料的生产工序补领，之后的工序只核验，不重新扣料。"""
    previous = {op.id for op in operations if getattr(op, "purchase_kind_key", None)
                and op.sequence_no < task.sequence_no}
    if not previous:
        return
    if any(op.id in previous and op.status_code != "completed" for op in operations):
        raise AppException("前置采购下料尚未齐套", 409)
    requirements = [r for r in await inventory_repository.requirements(session, order.id)
                    if r.operation_id in previous]
    required = {(r.operation_id, r.item_id): r for r in requirements}
    if {r.operation_id for r in requirements} != previous or len(required) != len(requirements):
        raise AppException("采购下料的物料需求缺失或重复，请核对工单", 409)
    if any(r.required_quantity <= 0 or r.consumed_quantity > r.required_quantity for r in requirements):
        raise AppException("采购下料的需求量或已领量异常，请核对领退料记录", 409)
    pending = {key: r for key, r in required.items() if r.consumed_quantity < r.required_quantity}
    if not pending:
        return
    last_production = max((op.sequence_no for op in operations
                           if op.sequence_no < task.sequence_no and op.id not in previous), default=0)
    pending_ops = {key[0] for key in pending}
    sources = [op for op in operations if op.id in pending_ops and op.sequence_no > last_production]
    if len(sources) != len(pending_ops):
        raise AppException("较早工序的下料尚未足额领用，请先在生产领料中核对并补领", 409)

    from .inventory_schemas import InventoryPostingBody
    from .inventory_service import active, inventory_service
    permissions = {"mes:inventory:manage", "inventory_outbound:create", "inventory_outbound:confirm"}
    if not permissions.issubset(user.permissions) or not await inventory_repository.order(session, order.id, user):
        raise AppException("当前账号缺少工单领料或出库记账权限，请有权限的人员先手动领料", 403)
    snapshot = await inventory_service.snapshot(session, order.id)
    if any(row.operation_id in pending_ops and row.posting_type_code in {"issue", "return"}
           and active(state) and not active(state, confirmed=True) for row, state in snapshot):
        raise AppException("下料批次有未记账的领退料单，请先完成或取消该单据", 409)
    batches = await issue_options(session, order, sources, snapshot)
    if any((b["operation_id"], b["item_id"]) not in pending for b in batches):
        raise AppException("采购批次与待领物料不一致", 409)
    for key, requirement in pending.items():
        rows = [b for b in batches if (b["operation_id"], b["item_id"]) == key]
        if (any(b["item_id"] != requirement.item_id for b in rows)
                or sum(b["quantity"] for b in rows) != requirement.required_quantity - requirement.consumed_quantity):
            raise AppException("采购批次剩余量与工单需求不一致，请核对领退料记录", 409)
    for batch in sorted(batches, key=lambda b: (b["warehouse_id"], b["item_id"], b["lot_id"])):
        body = InventoryPostingBody(
            work_order_id=order.id, operation_id=batch["operation_id"], posting_type_code="issue",
            item_id=batch["item_id"], warehouse_id=batch["warehouse_id"], lot_id=batch["lot_id"],
            quantity=batch["quantity"], note=f"工序 {task.operation_no} 开始生产自动领料",
            idempotency_key=f"start:{task.id}:{task.version_no}:{batch['lot_id']}")
        await inventory_service.post_in_session(session, order, body, user)
    # 领料确认回调在同一事务更新实际消耗，待审批的单据不能算作已领。
    await session.flush()
    if any(r.consumed_quantity != r.required_quantity for r in pending.values()):
        raise AppException("生产领料未足额记账，自动领料已回滚。如需审批，请先手动领料并完成审批记账", 409)


class Cutting:
    plugin = "mes"
    key = "mes_operation"
    stock_type = "MES_PURCHASE_IN"

    async def rows(self, session, user, permission, **kwargs):
        pairs = await demands(session, user, permission, **kwargs)
        materials = await cutting_lines(session, [task for task, _ in pairs], lock=kwargs.get("lock", False))
        ids = kwargs.get("ids")
        rows = []
        for task, order in pairs:
            if task.purchase_source_key != "bundle":
                rows.append(Cutting(task, order))
                continue
            siblings = materials.get(task.id, [])
            for line in siblings:
                if ids is not None and line.id not in ids:
                    continue
                if kwargs.get("open_only") and line.completed_at:
                    continue
                rows.append(Cutting(task, order, line, siblings))
        return rows

    async def supplier_progress(self, session, user, **filters):
        from .supplier_progress import progress
        return await progress(session, user, **filters)

    async def warehouses(self, session, user):
        rows = await stock.list_stock_warehouses(session, user, "inventory_inbound:list", scope_key="mes")
        return [row for row in rows if allows(row, "issue")]

    def __init__(self, task=None, order=None, line=None, siblings=()):
        self.line, self.siblings = line, siblings
        self.task, self.order = task, order
        if task:
            self.id, self.org_id, self.quantity = task.id, task.org_id, task.planned_quantity
            if line:
                self.id = line.id
            self.quantity *= line.usage if line else getattr(task, "purchase_usage", None) or 1
            key = line.source_key if line else getattr(task, "purchase_source_key", None)
            source = next((m for m in getattr(order, "cutting_materials_snapshot", None) or []
                           if m["source_key"] == key), None)
            self.material_source = None
            if source:
                kind = "组件" if key.startswith("component:") else "附加材料"
                self.material_source = "主材料" if key == "main" else " · ".join(filter(None, (
                    kind, source["name"], source.get("drawing_no"))))
            self.unit = line.unit_code if line else getattr(task, "purchase_unit_code", None) or order.unit_code
            self.product_id = order.product_item_id
            self.number = order.work_order_no
            self.drawing = " / ".join(filter(None, (order.product_item_no_snapshot, order.drawing_revision_label)))
            self.inspect = line.is_quality_required if line else task.purchase_kind_key == "semi"

    def summary(self):
        return dict(id=self.id, org_id=self.org_id, number=self.number, product=self.order.product_item_name_snapshot,
                    drawing=self.drawing, material=self.line.material if self.line else self.task.purchase_material or self.order.material_name_snapshot,
                    specification=self.line.specification if self.line else self.task.purchase_specification,
                    material_source=self.material_source, cutting_operation_id=self.task.id, material_count=len(self.siblings) or 1,
                    completed_count=sum(bool(m.completed_at) for m in self.siblings) if self.line else int(self.task.status_code == "completed"),
                    quantity=self.quantity, unit=self.unit, inspect=self.inspect, status="completed" if self.line and self.line.completed_at else self.task.status_code,
                    due_at=self.order.due_at, updated_at=self.task.updated_at, paused=self.order.status_code == "paused" or self.order.is_process_change_pending)

    async def files(self, session):
        _, rows = await current_files(session, self.order)
        return [file_item(row) for row in rows if row.org_id == self.org_id]

    async def originals(self, session):
        from app.modules.file.service import service as files
        from .drawing_files import DRAWING_TYPE, DRAWING_SCENE
        _, rows = await current_files(session, self.order)
        for row in rows:
            _, content = await files.read_bound_for_ingest(session, row.id, org_id=self.org_id,
                scene_code=DRAWING_SCENE, business_type_code=DRAWING_TYPE, business_id=self.order.id)
            yield row.original_file_name, content

    async def validate(self, session, *, starting=False):
        service._ensure_order_executable(self.order)
        await service._ensure_no_pending_change(session, self.order.id)
        expected = {"pending", "dispatched"} if starting else {"in_progress"}
        if self.task.status_code not in expected or (self.line and self.line.completed_at):
            raise AppException("当前工序状态不允许此采购操作", 409)
        if self.task.planned_quantity > self.order.planned_quantity:
            raise AppException("下料数量超出工单计划", 409)

    async def start(self, session, user):
        await self.validate(session, starting=True)
        task, order = self.task, self.order
        if not await self.files(session):
            raise AppException("请先在生产工单上传产品图纸", 409)
        ops = await repository.work_order_operations(session, order.id)
        if not task.is_predecessor_ready or any(op.sequence_no < task.sequence_no and op.status_code != "completed" for op in ops):
            raise AppException("前置工序尚未完成", 409)
        await sync_phases(session, task, user, "in_progress")
        execution = MesOperationExecution(org_id=self.org_id, operation_id=task.id, worker_user_id=user.user_id,
            worker_name_snapshot=user.display_name, status_code="in_progress", tracked_in_at=utc_now(),
            created_by=user.user_id, updated_by=user.user_id)
        repository.add(session, execution)
        await session.flush()
        previous = task.status_code
        task.status_code = order.status_code = "in_progress"
        service._touch(task, order, user)
        service._event(session, task, user, "tracked_in", execution_id=execution.id, note="开始采购下料",
                       from_status=previous, to_status=task.status_code)

    async def finish(self, session, user, line):
        task, order = self.task, self.order
        current = await repository.current_execution(session, task.id, for_update=True)
        if not current or current.status_code != "in_progress":
            raise AppException("下料执行区间已变化", 409)
        item = await stock.get_active_item(session, line.item_id)
        if not item:
            raise AppException("采购物料已停用", 409)
        existing = next((r for r in await inventory_repository.requirements(session, order.id)
                         if r.operation_id == task.id and r.item_id == item.id), None) if self.line else None
        if existing:
            if existing.unit_code != self.unit or existing.required_quantity + self.quantity >= 10**15:
                raise AppException("同物料合并后的单位或总量异常，请核对", 409)
            existing.required_quantity += self.quantity
            existing.updated_at, existing.updated_by = utc_now(), user.user_id
        else:
            repository.add(session, MesOperationMaterialRequirement(org_id=self.org_id, operation_id=task.id,
                item_id=item.id, item_no_snapshot=item.item_no, item_name_snapshot=item.item_name,
                required_quantity=self.quantity, unit_code=self.unit, is_lot_controlled=item.is_lot_controlled,
                created_by=user.user_id, updated_by=user.user_id))
        if self.line:
            self.line.completed_at = self.line.updated_at = utc_now()
            self.line.updated_by = user.user_id
            if not all(m.completed_at for m in self.siblings):
                service._touch(task, order, user)
                return
        await sync_phases(session, task, user, "completed")
        current.tracked_out_at = current.updated_at = utc_now()
        current.updated_by = user.user_id
        current.status_code = task.status_code = "completed"
        task.good_quantity = task.planned_quantity
        service._touch(task, order, user)
        service._event(session, task, user, "tracked_out", execution_id=current.id, note="采购齐套入库",
                       from_status="in_progress", to_status="completed")


stock.register_stock_order_rule(stock.StockOrderRule(
    Cutting.stock_type, "采购下料入库", "in", None, "available", False, "inbound", "CGRK",
    sort_no=225, source_managed=True, warehouse_scope_key="mes"))
async def protect_purchase_type(session, order, order_type, lines, user):
    if order_type.type_no == Cutting.stock_type and order.source_doc_type_code != "pur_order":
        raise AppException("请从采购订单办理采购下料入库", 409)


stock.register_write_validator(protect_purchase_type)
stock.register_confirmation_validator(protect_purchase_type)
register_source(Cutting())


async def issue_options(session, order, operations, snapshot, exclude=None):
    from .inventory_service import active
    ids = {op.id for op in operations if getattr(op, "purchase_kind_key", None) and op.status_code == "completed"}
    lines = await cutting_lines(session, [op for op in operations if op.id in ids])
    parents = {line.id: op_id for op_id, group in lines.items() for line in group}
    batches = await material_batches(session, Cutting.key, order.org_id, source_ids=(ids - lines.keys()) | parents.keys())
    result = []
    for batch in batches:
        remaining = batch.accepted_quantity
        for posting, state in snapshot:
            if posting.id == exclude or posting.lot_id != batch.lot_id:
                continue
            if posting.posting_type_code == "issue" and active(state):
                remaining -= posting.quantity
            if posting.posting_type_code == "return" and active(state, confirmed=True):
                remaining += posting.quantity
        if remaining > 0:
            result.append(dict(operation_id=parents.get(batch.source_id, batch.source_id), item_id=batch.item_id, item_name=batch.item_name_snapshot,
                lot_id=batch.lot_id, warehouse_id=batch.warehouse_id, delivery_no=batch.delivery_no, quantity=remaining))
    return result


class PurchaseTracking:
    """过账后在同一事务校验实际分配的批次，涵盖未指定批次的自动扣减。"""
    async def save(self, session, order, line, payload, user):
        if payload is not None:
            raise AppException("采购批次由来源单据自动关联")

    async def read(self, session, line):
        return None

    async def prepare(self, session, order, lines, user, **kwargs):
        return {}

    async def post(self, session, order, order_type, lines, items, warehouses, transactions, user):
        if "pur" not in getattr(user, "enabled_plugin_keys", ()):
            return
        lots = {tx.lot_id for tx in transactions if tx.lot_id}
        protected = await material_batches(session, Cutting.key, order.org_id, lot_ids=lots)
        if not protected:
            return
        posting = None
        if order.source_doc_type_code == "mes_work_order":
            posting = await inventory_repository.posting(session, stock_order_id=order.reversal_of_order_id or order.id)
        parents = await source_operations(session, order.org_id, {b.source_id for b in protected})
        if not posting or posting.posting_type_code not in {"issue", "return"} or any(
            (posting.operation_id, posting.lot_id) != (parents.get(batch.source_id, batch.source_id), batch.lot_id) for batch in protected
        ):
            raise AppException("该采购批次已分配给生产工单，请在原工单生产消耗中选择对应批次", 409)


register_tracking_provider("mes_purchase", PurchaseTracking())
