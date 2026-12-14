"""食堂电子台账业务编排：统一库存聚合、票证完整性与确认前检疫校验。"""

from __future__ import annotations

from calendar import monthrange
from datetime import date, timedelta
from decimal import Decimal
from uuid import UUID

from fastapi import status

from app.auth.schemas import AuthenticatedUser
from app.core.exceptions import AppException
from app.framework.db.session import get_session_context
from app.modules.file.service import (
    DOCUMENT_MAX_BYTES,
    register_file_access,
    register_file_scene,
    service as file_service,
)
from app.modules.inventory.constants import ORDER_VOIDED
from app.modules.inventory.models import InvStockOrder, InvStockOrderLine, InvStockOrderType
from app.modules.inventory.public import StockOrderRule, register_stock_order_rule
from app.modules.inventory.stock_order.confirmation import register_confirmation_validator
from app.modules.supplier.service import service as supplier_service

from .ledger_repository import (
    CONSUME_OUT_TYPE_NO,
    PURCHASE_IN_TYPE_NO,
    repository,
)
from .ledger_schemas import LedgerDocumentWrite, LedgerListQuery, LedgerMonthQuery


BUSINESS_TYPE = "inv_stock_order"
SCENE_INVOICE = "canteen_purchase_invoice"
SCENE_QUALITY = "canteen_quality_certificate"
SCENE_QUARANTINE = "canteen_quarantine_certificate"
DOCUMENT_SCENES = {
    "invoice": (SCENE_INVOICE, "发票"),
    "quality_certificate": (SCENE_QUALITY, "产品合格证"),
    "quarantine_certificate": (SCENE_QUARANTINE, "肉类检疫证"),
}

for _scene, _label in DOCUMENT_SCENES.values():
    register_file_scene(_scene, kinds={"image", "document"}, max_bytes=DOCUMENT_MAX_BYTES, max_count=6)


def month_bounds(month: str) -> tuple[date, date]:
    year, number = (int(part) for part in month.split("-"))
    return date(year, number, 1), date(year, number, monthrange(year, number)[1])


def decimal_text(value, places: str = "0.000") -> str:
    return str(Decimal(value or 0).quantize(Decimal(places)))


def document_completeness(has_meat: bool, documents: dict[str, list[dict]]) -> dict:
    required = ["invoice", "quality_certificate"]
    if has_meat:
        required.append("quarantine_certificate")
    missing = [key for key in required if not documents.get(key)]
    return {
        "document_status": "complete" if not missing else "pending",
        "required_document_types": required,
        "missing_document_types": missing,
        "missing_document_labels": [DOCUMENT_SCENES[key][1] for key in missing],
    }


def mark_usage_fluctuations(daily: list[dict], threshold: Decimal) -> None:
    """以此前最多 7 个有效消耗日为基准；至少 3 个样本后标记波动。"""
    previous: list[Decimal] = []
    for row in daily:
        quantity = Decimal(row["usage_quantity_kg"])
        window = previous[-7:]
        average = sum(window, Decimal("0")) / len(window) if len(window) >= 3 else Decimal("0")
        ratio = abs(quantity - average) / average if average > 0 else Decimal("0")
        row["usage_average_kg"] = decimal_text(average)
        row["fluctuation_ratio"] = decimal_text(ratio, "0.0000")
        row["is_usage_anomaly"] = bool(average > 0 and ratio > threshold)
        if quantity > 0:
            previous.append(quantity)


class CanteenLedgerService:
    async def options(self, current_user: AuthenticatedUser) -> dict:
        async with get_session_context() as session:
            warehouse_rows = await repository.warehouses(session, current_user)
            ingredients = await repository.ingredient_options(session)
            type_ids = await repository.order_type_ids(session)
        suppliers = await supplier_service.options(keyword=None, active_only=True)
        warehouses = [
            {
                "id": str(warehouse.id),
                "org_id": str(warehouse.org_id),
                "warehouse_no": warehouse.warehouse_no,
                "warehouse_name": warehouse.warehouse_name,
            }
            for warehouse in warehouse_rows
        ]
        return {
            "warehouses": warehouses,
            "ingredients": [
                {
                    "item_id": str(item.id),
                    "item_no": item.item_no,
                    "item_name": item.item_name,
                    "unit_code": item.unit_code,
                    "unit_price": str(item.unit_price) if item.unit_price is not None else None,
                    "food_category": profile.food_category,
                    "is_meat": profile.food_category == "肉类",
                    "stock_unit_to_kg": str(profile.stock_unit_to_kg),
                }
                for profile, item in ingredients
            ],
            "suppliers": [supplier.model_dump(mode="json") for supplier in suppliers],
            "purchase_in_type_id": str(type_ids[PURCHASE_IN_TYPE_NO]) if PURCHASE_IN_TYPE_NO in type_ids else None,
            "consume_out_type_id": str(type_ids[CONSUME_OUT_TYPE_NO]) if CONSUME_OUT_TYPE_NO in type_ids else None,
            "document_scenes": {key: {"scene": value[0], "label": value[1]} for key, value in DOCUMENT_SCENES.items()},
        }

    async def _resolve_warehouse(self, session, current_user: AuthenticatedUser, requested: UUID | None) -> UUID:
        rows = await repository.warehouses(session, current_user)
        available = {warehouse.id for warehouse in rows}
        if not available:
            raise AppException("当前数据范围内没有可用仓库", status_code=status.HTTP_404_NOT_FOUND)
        if requested is not None and requested not in available:
            raise AppException("食堂仓库不存在或无权访问", status_code=status.HTTP_404_NOT_FOUND)
        return requested or next(iter(available))

    async def _documents(self, session, order_ids: list[UUID]) -> dict[UUID, dict[str, list[dict]]]:
        result = {
            order_id: {key: [] for key in DOCUMENT_SCENES}
            for order_id in order_ids
        }
        for key, (scene_code, _label) in DOCUMENT_SCENES.items():
            grouped = await file_service.items_for_business(
                session, BUSINESS_TYPE, order_ids, scene_code=scene_code
            )
            for order_id in order_ids:
                result[order_id][key] = grouped.get(order_id, [])
        return result

    async def records(self, query: LedgerListQuery, current_user: AuthenticatedUser) -> dict:
        date_from, date_to = month_bounds(query.month)
        async with get_session_context() as session:
            warehouse_id = await self._resolve_warehouse(session, current_user, query.warehouse_id)
            if query.document_status is None:
                total, orders = await repository.receipt_orders(
                    session,
                    current_user=current_user,
                    warehouse_id=warehouse_id,
                    date_from=date_from,
                    date_to=date_to,
                    keyword=query.keyword,
                    page=query.page,
                    page_size=query.page_size,
                )
                items = await self._serialize_records(session, orders, warehouse_id)
                return {
                    "items": items,
                    "total": total,
                    "page": query.page,
                    "page_size": query.page_size,
                    "warehouse_id": str(warehouse_id),
                }

            # 资料状态由附件和食材类别共同决定；过滤时分批扫描，以保持分页准确。
            scan_page, matched = 1, []
            while True:
                batch_total, orders = await repository.receipt_orders(
                    session,
                    current_user=current_user,
                    warehouse_id=warehouse_id,
                    date_from=date_from,
                    date_to=date_to,
                    keyword=query.keyword,
                    page=scan_page,
                    page_size=100,
                )
                if not orders:
                    break
                matched.extend(await self._serialize_records(session, orders, warehouse_id))
                if scan_page * 100 >= batch_total:
                    break
                scan_page += 1
            matched = [row for row in matched if row["document_status"] == query.document_status]
            total = len(matched)
            start = (query.page - 1) * query.page_size
            items = matched[start : start + query.page_size]
        return {
            "items": items,
            "total": total,
            "page": query.page,
            "page_size": query.page_size,
            "warehouse_id": str(warehouse_id),
        }

    async def _serialize_records(self, session, orders: list[InvStockOrder], warehouse_id: UUID) -> list[dict]:
        order_ids = [order.id for order in orders]
        lines = await repository.receipt_lines(session, order_ids, warehouse_id)
        documents = await self._documents(session, order_ids)
        grouped: dict[UUID, list] = {order_id: [] for order_id in order_ids}
        for line, item, profile, lot in lines:
            grouped[line.stock_order_id].append((line, item, profile, lot))
        result = []
        for order in orders:
            order_lines = grouped.get(order.id, [])
            has_meat = any(profile.food_category == "肉类" for _line, _item, profile, _lot in order_lines)
            docs = documents[order.id]
            completeness = document_completeness(has_meat, docs)
            line_items = [
                {
                    "id": str(line.id),
                    "item_id": str(item.id),
                    "item_no": item.item_no,
                    "item_name": item.item_name,
                    "food_category": profile.food_category,
                    "quantity": str(line.quantity),
                    "quantity_kg": decimal_text(Decimal(line.quantity) * Decimal(profile.stock_unit_to_kg)),
                    "unit_code": line.unit_code,
                    "unit_price": str(line.unit_price) if line.unit_price is not None else None,
                    "amount": str(line.amount) if line.amount is not None else None,
                    "lot_no": lot.lot_no if lot else None,
                    "production_date": lot.production_date.isoformat() if lot and lot.production_date else None,
                    "expiry_date": lot.expiry_date.isoformat() if lot and lot.expiry_date else None,
                }
                for line, item, profile, lot in order_lines
            ]
            result.append(
                {
                    "id": str(order.id),
                    "order_no": order.order_no,
                    "business_date": order.business_date.isoformat(),
                    "status_code": order.status_code,
                    "supplier_name": order.counterparty_name_snapshot,
                    "total_amount": str(order.total_amount) if order.total_amount is not None else None,
                    "total_quantity_kg": decimal_text(sum((Decimal(item["quantity_kg"]) for item in line_items), Decimal("0"))),
                    "item_names": "、".join(dict.fromkeys(item["item_name"] for item in line_items)),
                    "has_meat": has_meat,
                    "lines": line_items,
                    "documents": docs,
                    **completeness,
                }
            )
        return result

    async def overview(self, query: LedgerMonthQuery, current_user: AuthenticatedUser) -> dict:
        date_from, date_to = month_bounds(query.month)
        async with get_session_context() as session:
            warehouse_id = await self._resolve_warehouse(session, current_user, query.warehouse_id)
            rows = await repository.transaction_rows(
                session, current_user=current_user, date_from=date_from, date_to=date_to
            )
            total_stock, available_stock = await repository.current_stock(session, warehouse_id, current_user)
            expiring = await repository.expiring_lot_count(
                session, warehouse_id, current_user, date.today(), date.today() + timedelta(days=7)
            )
            total_receipts, receipts = await repository.receipt_orders(
                session,
                current_user=current_user,
                warehouse_id=warehouse_id,
                date_from=date_from,
                date_to=date_to,
                keyword=None,
                page=1,
                page_size=100,
            )
            all_receipts = list(receipts)
            page = 2
            while len(all_receipts) < total_receipts:
                _total, batch = await repository.receipt_orders(
                    session,
                    current_user=current_user,
                    warehouse_id=warehouse_id,
                    date_from=date_from,
                    date_to=date_to,
                    keyword=None,
                    page=page,
                    page_size=100,
                )
                if not batch:
                    break
                all_receipts.extend(batch)
                page += 1
            serialized = await self._serialize_records(session, all_receipts, warehouse_id)

        daily_by_date: dict[date, dict[str, Decimal]] = {}
        day = date_from
        while day <= date_to:
            daily_by_date[day] = {"inbound": Decimal("0"), "usage": Decimal("0"), "amount": Decimal("0")}
            day += timedelta(days=1)
        for business_date, type_no, quantity, unit_price, factor, from_warehouse_id, to_warehouse_id in rows:
            converted = Decimal(quantity) * Decimal(factor)
            values = daily_by_date[business_date]
            if type_no == PURCHASE_IN_TYPE_NO:
                sign = Decimal("1") if to_warehouse_id == warehouse_id and from_warehouse_id != warehouse_id else Decimal("-1") if from_warehouse_id == warehouse_id and to_warehouse_id != warehouse_id else Decimal("0")
                values["inbound"] += sign * converted
                if unit_price is not None:
                    values["amount"] += sign * Decimal(quantity) * Decimal(unit_price)
            elif type_no == CONSUME_OUT_TYPE_NO:
                sign = Decimal("1") if from_warehouse_id == warehouse_id and to_warehouse_id != warehouse_id else Decimal("-1") if to_warehouse_id == warehouse_id and from_warehouse_id != warehouse_id else Decimal("0")
                values["usage"] += sign * converted
        daily = [
            {
                "date": item_date.isoformat(),
                "inbound_quantity_kg": decimal_text(values["inbound"]),
                "usage_quantity_kg": decimal_text(values["usage"]),
                "purchase_amount": decimal_text(values["amount"], "0.00"),
            }
            for item_date, values in daily_by_date.items()
        ]
        analysis_cutoff = min(date_to, date.today())
        historical_daily = [row for row in daily if date.fromisoformat(row["date"]) <= analysis_cutoff]
        future_daily = [row for row in daily if date.fromisoformat(row["date"]) > analysis_cutoff]
        mark_usage_fluctuations(historical_daily, query.fluctuation_threshold)
        for row in future_daily:
            row.update(
                usage_average_kg="0.000",
                fluctuation_ratio="0.0000",
                is_usage_anomaly=False,
            )
        return {
            "warehouse_id": str(warehouse_id),
            "month": query.month,
            "summary": {
                "current_stock_kg": decimal_text(total_stock),
                "available_stock_kg": decimal_text(available_stock),
                "month_inbound_kg": decimal_text(sum(Decimal(row["inbound_quantity_kg"]) for row in daily)),
                "month_usage_kg": decimal_text(sum(Decimal(row["usage_quantity_kg"]) for row in daily)),
                "month_purchase_amount": decimal_text(sum(Decimal(row["purchase_amount"]) for row in daily), "0.00"),
                "pending_document_count": sum(
                    row["status_code"] != ORDER_VOIDED and row["document_status"] == "pending"
                    for row in serialized
                ),
                "expiring_lot_count": expiring,
                "usage_anomaly_count": sum(row["is_usage_anomaly"] for row in daily),
            },
            "daily": daily,
        }

    async def replace_documents(
        self, order_id: UUID, payload: LedgerDocumentWrite, current_user: AuthenticatedUser
    ) -> dict:
        async with get_session_context() as session:
            order = await repository.receipt_order(session, order_id, current_user)
            if order is None or order.status_code == ORDER_VOIDED:
                raise AppException("进货台账不存在或已作废", status_code=status.HTTP_404_NOT_FOUND)
            mapping = {
                SCENE_INVOICE: payload.invoice_file_ids,
                SCENE_QUALITY: payload.quality_certificate_file_ids,
                SCENE_QUARANTINE: payload.quarantine_certificate_file_ids,
            }
            for scene_code, file_ids in mapping.items():
                await file_service.replace(
                    session,
                    file_ids,
                    user=current_user,
                    org_id=order.org_id,
                    scene_code=scene_code,
                    business_type_code=BUSINESS_TYPE,
                    business_id=order.id,
                )
            await session.commit()
            documents = await self._documents(session, [order.id])
            has_meat = await repository.has_meat(session, order.id)
            return {"documents": documents[order.id], **document_completeness(has_meat, documents[order.id])}


service = CanteenLedgerService()

# 食堂模块拥有食材消耗语义，通过库存公开契约登记固定出库规则。
register_stock_order_rule(StockOrderRule(
    CONSUME_OUT_TYPE_NO, "食堂消耗出库", "out", "available", None, False,
    "outbound", "CK", sort_no=100,
))


async def _can_read_files(session, user: AuthenticatedUser, order_id: UUID) -> bool:
    if "canteen_ledger:list" not in user.permissions:
        return False
    return await repository.receipt_order(session, order_id, user) is not None


async def _validate_quarantine_document(
    session,
    order: InvStockOrder,
    order_type: InvStockOrderType,
    _lines: list[InvStockOrderLine],
    _current_user: AuthenticatedUser,
) -> None:
    if order.reversal_of_order_id is not None or order_type.type_no != PURCHASE_IN_TYPE_NO:
        return
    if not await repository.has_meat(session, order.id):
        return
    files = await file_service.list_for_business(
        session, BUSINESS_TYPE, [order.id], scene_code=SCENE_QUARANTINE
    )
    if not files:
        raise AppException("肉类进货缺少肉类检疫证，不能确认入库", status_code=status.HTTP_409_CONFLICT)


register_file_access(BUSINESS_TYPE, _can_read_files)
register_confirmation_validator(_validate_quarantine_document)


__all__ = [
    "BUSINESS_TYPE",
    "DOCUMENT_SCENES",
    "SCENE_INVOICE",
    "SCENE_QUALITY",
    "SCENE_QUARANTINE",
    "document_completeness",
    "mark_usage_fluctuations",
    "month_bounds",
    "service",
]
