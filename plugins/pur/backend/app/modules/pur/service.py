from collections import defaultdict
from contextvars import ContextVar
from decimal import Decimal
from io import BytesIO
import re
from zipfile import ZipFile

from app.core.exceptions import AppException
from app.framework.db.ids import uuid7
from app.framework.db.models import utc_now
from app.framework.db.session import get_session_context
from app.modules.inventory import public as stock
from app.modules.supplier.public import active_supplier_name, supplier_options
from . import repository as repo
from .models import PurchaseLine, PurchaseOrder, Receipt
from .public import source

VIEW = "pur:order:list"
MANAGE = "pur:order:manage"
INSPECT = "pur:order:inspect"
_posting = ContextVar("purchase_posting", default=None)


async def guard(session, order, user, action):
    if _posting.get() != order.source_doc_id or not _posting.get():
        raise AppException("采购入库仅允许在来源采购单验收时记账", 409)


async def validate_stock(session, order, order_type, lines, user):
    if order.source_doc_type_code == "pur_order":
        await guard(session, order, user, "post")


stock.register_source_mutation_guard("pur_order", guard)
stock.register_write_validator(validate_stock)
stock.register_confirmation_validator(validate_stock)


def group(rows):
    grouped = defaultdict(dict)
    for order, line, receipt in rows:
        entry = grouped[line.source_id].setdefault(line.id, (order, line, []))
        if receipt:
            entry[2].append(receipt)
    return grouped


def balance(line, batches):
    accepted = sum((r.accepted_quantity or Decimal(0) for r in batches), Decimal(0))
    pending = sum((r.quantity for r in batches if r.accepted_quantity is None), Decimal(0))
    closed = any(r.disposition_key == "repurchase" for r in batches)
    remaining = Decimal(0) if closed else line.quantity - accepted - pending
    return accepted, pending, remaining, closed


def totals(entries):
    accepted = reserved = Decimal(0)
    for _, line, batches in entries:
        good, waiting, remaining, _ = balance(line, batches)
        accepted += good
        reserved += good + waiting + remaining
    return accepted, reserved


def describe(order, line, batches, states):
    accepted, pending, remaining, closed = balance(line, batches)
    amount = (line.quantity * line.unit_price).quantize(Decimal("0.01"))
    return dict(id=line.id, amount=amount, order_id=order.id, order_no=order.order_no, supplier=order.supplier_name_snapshot,
        expected_on=order.expected_on, note=order.note, created_at=order.created_at,
        item=line.item_name_snapshot, specification=line.specification_snapshot,
        quantity=line.quantity, unit_price=line.unit_price, accepted=accepted, pending=pending,
        remaining=remaining, closed=closed, receipts=[
            dict(id=r.id, delivery_no=r.delivery_no, quantity=r.quantity, accepted=r.accepted_quantity,
                 received_at=r.created_at, disposition=r.disposition_key, note=r.inspection_note,
                 stock_no=states.get(r.stock_order_id, {}).get("order_no")) for r in batches])


async def listing(user, keyword):
    async with get_session_context() as session:
        provider = source(user)
        rows = await provider.rows(session, user, VIEW, keyword=keyword)
        groups = group(await repo.details(session, provider.key, [r.id for r in rows], user, VIEW))
        ids = {r.stock_order_id for lines in groups.values() for _, _, batches in lines.values()
               for r in batches if r.stock_order_id}
        states = await stock.get_stock_order_states(session, ids) if ids else {}
        return [dict(row.summary(), lines=[describe(*entry, states) for entry in groups[row.id].values()]) for row in rows]


async def options(user, keyword):
    async with get_session_context() as session:
        return dict(items=await stock.list_active_item_options(session, keyword),
                    suppliers=await supplier_options(session, keyword),
                    warehouses=await source(user).warehouses(session, user) if "inventory_inbound:list" in user.permissions else [])


async def demand_items(identifier, user, keyword=None):
    async with get_session_context() as session:
        rows = await source(user).rows(session, user, MANAGE, ids=[identifier], open_only=True)
        if not rows:
            raise AppException("下料需求不存在或无权采购", 404)
        row = rows[0]
        summary = row.summary()
        material = (summary["material"] or "").strip()
        spec = (summary["specification"] or "").strip()
        items = await stock.list_active_item_options(
            session, material if keyword is None else keyword, unit_code=row.unit,
            exclude_id=row.product_id, specification=spec)
        matches = [item["id"] for item in items if material and item["item_name"].strip() == material
                   and (item["specification"] or "").strip() == spec]
        return dict(items=items, matched_id=matches[0] if keyword is None and len(matches) == 1 else None)


async def drawings(identifier, user):
    async with get_session_context() as session:
        rows = await source(user).rows(session, user, VIEW, ids=[identifier])
        if not rows:
            raise AppException("下料需求不存在或无权查看", 404)
        return await rows[0].files(session)


async def drawing_package(order_id, user):
    async with get_session_context() as session:
        provider = source(user)
        items = await repo.order_items(session, order_id, user)
        ids = {line.source_id for _, line in items if line.source_key == provider.key}
        rows = await provider.rows(session, user, VIEW, ids=ids)
        if not items or len(rows) != len(items):
            raise AppException("采购单不存在或部分图纸无权下载", 404)
        return await _archive_drawings(session, rows)


async def demand_drawing_package(identifier, user):
    async with get_session_context() as session:
        rows = await source(user).rows(session, user, VIEW, ids=[identifier])
        if len(rows) != 1 or rows[0].id != identifier:
            raise AppException("下料需求不存在或无权查看", 404)
        return await _archive_drawings(session, rows)


async def _archive_drawings(session, rows):
    buffer = BytesIO()
    with ZipFile(buffer, "w") as archive:
        for row in rows:
            count = 0
            async for name, content in row.originals(session):
                count += 1
                if buffer.tell() + len(content) > 128 * 1024 * 1024:
                    raise AppException("图纸包超过 128 MB，请逐张下载", 413)
                filename = re.sub(r"[^一-鿿A-Za-z0-9._-]", "_", f"{row.number}-{count}-{name}")
                archive.writestr(f"{row.id}/{filename}", content)
            if not count:
                raise AppException("工单图纸缺失", 409)
    return buffer.getvalue()


async def locked(session, user, ids, permission):
    provider = source(user)
    rows = await provider.rows(session, user, permission, ids=ids, lock=True)
    if not ids or len(rows) != len(ids) or len({row.org_id for row in rows}) != 1:
        raise AppException("需求重复、跨组织或当前无权操作", 409)
    grouped = group(await repo.details(session, provider.key, ids, user, permission))
    for row in rows:
        if len(grouped[row.id]) != await repo.count_lines(session, provider.key, row.id, row.org_id):
            raise AppException("需要完整的来源采购单数据范围才能操作", 403)
    return rows, grouped


async def start(identifier, user):
    async with get_session_context() as session:
        rows, _ = await locked(session, user, [identifier], MANAGE)
        await rows[0].start(session, user)
        await session.commit()


def check_quantity(required, reserved, requested):
    if requested != required - reserved or requested <= 0:
        raise AppException("采购数量必须等于未采购的需求数量，请刷新后重试", 409)


async def purchase(body, user):
    async with get_session_context() as session:
        rows, grouped = await locked(session, user, [v.source_id for v in body.lines], MANAGE)
        supplier = await active_supplier_name(session, body.supplier_id)
        if not supplier:
            raise AppException("供应商不存在或已停用", 409)
        audit = dict(org_id=rows[0].org_id, created_by=user.user_id, updated_by=user.user_id)
        order = PurchaseOrder(**audit, order_no="CG" + uuid7().hex.upper(), supplier_id=body.supplier_id,
                              supplier_name_snapshot=supplier, expected_on=body.expected_on, note=body.note)
        repo.add(session, order)
        await session.flush()
        requests = {v.source_id: v for v in body.lines}
        for row in sorted(rows, key=lambda r: requests[r.id].new_item.item_no if requests[r.id].new_item else ""):
            await row.validate(session)
            request = requests[row.id]
            entries = grouped[row.id].values()
            _, reserved = totals(entries)
            check_quantity(row.quantity, reserved, request.quantity)
            if request.quantity * request.unit_price >= Decimal("10000000000000000"):
                raise AppException("采购金额超出允许范围")
            if request.new_item:
                item = await stock.ensure_active_item(session, **request.new_item.model_dump(), unit_code=row.unit, user=user)
                if (item.item_name, item.specification or "") != (request.new_item.item_name, request.new_item.specification or ""):
                    raise AppException("该编号已有不同的物料档案，请重新选择", 409)
            else:
                item = await stock.get_active_item(session, request.item_id)
            if not item or item.unit_code != row.unit or item.id == row.product_id or getattr(item, "is_serial_controlled", False):
                raise AppException("请选择同单位、已启用的非序列号原料，不能使用工单成品")
            if any(line.item_id != item.id and balance(line, batches)[0] for _, line, batches in entries):
                raise AppException("已有部分合格入库，剩余数量必须采购同一物料")
            repo.add(session, PurchaseLine(**audit, order_id=order.id, source_key=row.key, source_id=row.id,
                source_no_snapshot=row.number, drawing_snapshot=row.drawing, item_id=item.id,
                item_name_snapshot=item.item_name, specification_snapshot=item.specification,
                unit_code=row.unit, quantity=request.quantity, unit_price=request.unit_price,
                is_quality_required=row.inspect))
        number = order.order_no
        await session.commit()
        return number


def inspect(receipt, body, pending):
    good = body.accepted_quantity
    action = body.disposition_key
    if receipt.accepted_quantity is not None:
        raise AppException("本批已验收，请勿重复提交", 409)
    if good > receipt.quantity or (good == receipt.quantity) != (action == "accept"):
        raise AppException("合格数量与检验结果不符")
    if action == "repurchase" and (good or pending != receipt.quantity):
        raise AppException("整批退货须合格数为零，且先处理同一明细的其他待检批次")
    if action != "accept" and not (body.note or "").strip():
        raise AppException("请填写不合格原因")
    receipt.accepted_quantity = good
    receipt.disposition_key = action
    receipt.inspection_note = body.note


async def post(session, row, order, line, receipt, user):
    spec = await stock.get_stock_order_type(session, row.stock_type)
    if spec["direction_code"] != "in" or spec["is_approval_required"] or spec["is_negative_allowed"]:
        raise AppException("请检查采购入库类型配置", 409)
    payload = stock.StockOrderCreate(order_type_id=spec["id"], org_id=row.org_id, supplier_id=order.supplier_id,
        source_doc_type_code="pur_order", source_doc_id=order.id, to_warehouse_id=receipt.warehouse_id,
        reason=f"采购下料 {order.order_no} / {receipt.delivery_no}", confirm=True,
        lines=[stock.StockOrderLine(item_id=line.item_id, quantity=receipt.accepted_quantity,
            unit_code=line.unit_code, unit_price=line.unit_price, to_stock_status_code="available",
            lot_no="CG-" + receipt.id.hex)])
    token = _posting.set(order.id)
    try:
        result = await stock.create_stock_order(session, payload, user)
        if result["status_code"] != "confirmed":
            raise AppException("采购入库未确认，验收已回滚", 409)
        receipt.stock_order_id = result["id"]
        lots = await stock.get_stock_order_lots(session, receipt.stock_order_id)
        if len(lots) != 1 or not lots[0]["lot_id"] or lots[0]["quantity"] != receipt.accepted_quantity:
            raise AppException("库存批次与采购验收数量不符，已撤销本次验收", 409)
        receipt.lot_id = lots[0]["lot_id"]
    finally:
        _posting.reset(token)


async def receive(identifier, body, user, *, inspection=False):
    async with get_session_context() as session:
        rows, grouped = await locked(session, user, [identifier], INSPECT if inspection else MANAGE)
        row = rows[0]
        await row.validate(session)
        entries = grouped[identifier].values()
        for order, line, batches in entries:
            _, pending, remaining, closed = balance(line, batches)
            if closed:
                continue
            if inspection:
                receipt = next((r for r in batches if r.id == body.receipt_id), None)
                if not receipt or not line.is_quality_required:
                    continue
                inspect(receipt, body, pending)
                receipt.updated_at, receipt.updated_by = utc_now(), user.user_id
            else:
                if line.id != body.line_id:
                    continue
                if body.quantity > remaining or any(r.delivery_no == body.delivery_no for r in batches):
                    raise AppException("送货批号重复或数量超过待收数量", 409)
                warehouses = await row.warehouses(session, user)
                if not any(w["id"] == body.warehouse_id and w["org_id"] == row.org_id for w in warehouses):
                    raise AppException("请选择有权限的同组织原料仓或在制品仓", 403)
                receipt = Receipt(**body.model_dump(), org_id=row.org_id, created_by=user.user_id, updated_by=user.user_id)
                if not line.is_quality_required:
                    receipt.accepted_quantity, receipt.disposition_key = receipt.quantity, "exempt"
                repo.add(session, receipt)
                batches.append(receipt)
            if receipt.accepted_quantity:
                await post(session, row, order, line, receipt, user)
                if totals(entries)[0] == row.quantity:
                    await row.finish(session, user, line)
            await session.commit()
            return
        raise AppException("采购明细或待检批次已变更，请刷新", 409)
