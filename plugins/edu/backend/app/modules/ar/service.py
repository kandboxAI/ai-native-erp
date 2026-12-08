"""应收与计费（``ar``，L2）业务服务：账户、收费项目/标准、计费、出账、收款核销、调整、退费、统计。

分层边界（erp-layered-architecture / ar-billing-design §2.1）
------------------------------------------------------------
- 本层只依赖 L1（``md_party``、``sys_*``）与 L2 自身；**不得引用 L3 行业表**（``edu_*`` 等）。
- L3 只通过本文件“公开服务”一节的方法写 L2 数据，不直接写 ``ar_`` 表。公开方法都接收外部
  ``session``，与调用方处在同一个事务里（如教育模块出账：``ensure_account`` → ``create_charges``
  → ``issue_bills`` → 自己写 ``edu_fee_bill``）。

金额不变式（由本层在事务内维护，外部不得直接写）
------------------------------------------------
- ``bill_line.adjusted_amount`` = 该明细审批通过的调整之和；
- ``bill_line.paid_amount``     = 未冲回的分配之和 − 已完成退费之和（R-FEE-01）；
- ``bill.total/adjusted/paid``  = 各明细对应金额之和；``balance = total − adjusted − paid``；
- ``payment.unallocated_amount`` = 收款金额 − 未冲回分配之和 − 从未分配部分退回的退款之和；
- 账单状态由金额推导（R-FEE-02），禁止手工改。

业务事件写 ``int_outbox_event``（ar-billing-design §5.7），随业务事务一起提交。
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal
from uuid import UUID

from sqlmodel import select

from app.auth.scope_filters import ensure_org_access, resolve_write_org_id
from app.core.exceptions import AppException
from app.framework.datetime_local import local_now
from app.framework.db.ids import uuid7
from app.framework.db.models import utc_now
from app.framework.db.session import get_session_context
from app.modules.message_bus.service import enqueue_event

from .models import (
    ArAccount,
    ArAdjustment,
    ArBill,
    ArBillLine,
    ArCharge,
    ArFeeItem,
    ArFeeStandard,
    ArPayment,
    ArPaymentAllocation,
    ArRefund,
)
from .repository import repository

ZERO = Decimal("0")
CENT = Decimal("0.01")

MODULE_CODE = "ar"

# 权限键：模块编码 ar 与字典 sys_module('ar','应收计费') 一致；代码只按权限键判断，不看角色
PERM_ACCOUNT = "ar_account:list"
PERM_ACCOUNT_WRITE = "ar_account:manage"
PERM_FEE_ITEM = "ar_fee_item:list"
PERM_FEE_ITEM_WRITE = "ar_fee_item:manage"
PERM_FEE_STANDARD = "ar_fee_standard:list"
PERM_FEE_STANDARD_WRITE = "ar_fee_standard:manage"
PERM_CHARGE = "ar_charge:list"
PERM_CHARGE_WRITE = "ar_charge:manage"
PERM_BILL = "ar_bill:list"
PERM_BILL_WRITE = "ar_bill:manage"
PERM_PAYMENT = "ar_payment:list"
PERM_PAYMENT_WRITE = "ar_payment:manage"
PERM_REFUND = "ar_refund:list"
PERM_REFUND_WRITE = "ar_refund:manage"

# 账单状态由金额推导（R-FEE-02）
BILL_STATUS_CODES = ("draft", "unpaid", "partially_paid", "paid", "waived", "refunded", "voided")
# 参与出账的计费明细状态
CHARGE_PENDING = "pending"
CHARGE_BILLED = "billed"
CHARGE_CANCELLED = "cancelled"


def money(value) -> Decimal:
    """金额统一量化到 2 位小数（numeric(18,2)）。"""
    return Decimal(str(value if value is not None else 0)).quantize(CENT, rounding=ROUND_HALF_UP)


def clean(value):
    return (value.strip() or None) if isinstance(value, str) else value


def _iso(value):
    return value.isoformat() if value is not None else None


def _number(prefix: str) -> str:
    return f"{prefix}-{local_now():%Y%m%d}-{str(uuid7()).replace('-', '')[-8:].upper()}"


_bill_watchers: list = []


def watch_bill_status(handler) -> None:
    """L3 登记账单金额重算后的同事务回调。L2 不引用行业表。"""
    if handler not in _bill_watchers:
        _bill_watchers.append(handler)


async def _notify_bill_status(session, bill) -> None:
    for handler in list(_bill_watchers):
        await handler(session, bill)


def _emit(session, event_type_code: str, payload: dict, *, created_by: UUID | None = None) -> None:
    """登记领域事件（同一事务提交，由后台投递）。"""
    enqueue_event(
        session,
        producer_module_code=MODULE_CODE,
        event_type_code=event_type_code,
        routing_key=event_type_code.replace("_", "."),
        payload=payload,
        created_by=created_by,
    )


# ══════════════════════════════════════════════════════════════════════════
# 序列化
# ══════════════════════════════════════════════════════════════════════════


def account_item(row: ArAccount) -> dict:
    return {
        "id": str(row.id), "org_id": str(row.org_id), "account_no": row.account_no,
        "account_name": row.account_name, "account_type_code": row.account_type_code,
        "party_id": str(row.party_id),
        "bill_to_party_id": str(row.bill_to_party_id) if row.bill_to_party_id else None,
        "default_payer_party_id": str(row.default_payer_party_id) if row.default_payer_party_id else None,
        "currency_code": row.currency_code, "payment_term_code": row.payment_term_code,
        "bill_cycle_day": row.bill_cycle_day,
        "credit_limit": money(row.credit_limit) if row.credit_limit is not None else None,
        "status_code": row.status_code, "opened_on": _iso(row.opened_on), "closed_on": _iso(row.closed_on),
        "created_at": _iso(row.created_at), "updated_at": _iso(row.updated_at),
    }


def fee_item_item(row: ArFeeItem) -> dict:
    return {
        "id": str(row.id), "org_id": str(row.org_id), "item_no": row.item_no, "item_name": row.item_name,
        "item_type_code": row.item_type_code, "unit_code": row.unit_code,
        "is_refundable": row.is_refundable, "is_deposit": row.is_deposit,
        "default_tax_rate": str(row.default_tax_rate) if row.default_tax_rate is not None else None,
        "is_active": row.is_active, "created_at": _iso(row.created_at), "updated_at": _iso(row.updated_at),
    }


def fee_standard_item(row: ArFeeStandard) -> dict:
    return {
        "id": str(row.id), "org_id": str(row.org_id), "fee_item_id": str(row.fee_item_id),
        "standard_name": row.standard_name, "price_model_code": row.price_model_code,
        "unit_price": money(row.unit_price), "currency_code": row.currency_code,
        "billing_cycle_code": row.billing_cycle_code, "valid_from": _iso(row.valid_from),
        "valid_to": _iso(row.valid_to), "created_at": _iso(row.created_at),
    }


def charge_item(row: ArCharge) -> dict:
    return {
        "id": str(row.id), "org_id": str(row.org_id), "account_id": str(row.account_id),
        "fee_item_id": str(row.fee_item_id),
        "fee_standard_id": str(row.fee_standard_id) if row.fee_standard_id else None,
        "description": row.description, "quantity": str(row.quantity), "unit_price": money(row.unit_price),
        "amount": money(row.amount), "currency_code": row.currency_code, "charge_date": _iso(row.charge_date),
        "service_start": _iso(row.service_start), "service_end": _iso(row.service_end),
        "source_type_code": row.source_type_code,
        "source_id": str(row.source_id) if row.source_id else None,
        "source_line_id": str(row.source_line_id) if row.source_line_id else None,
        "status_code": row.status_code,
        "bill_line_id": str(row.bill_line_id) if row.bill_line_id else None,
        "created_at": _iso(row.created_at),
    }


def bill_line_item(row: ArBillLine, fee_item: ArFeeItem | None = None) -> dict:
    return {
        "id": str(row.id), "bill_id": str(row.bill_id), "line_no": row.line_no,
        "charge_id": str(row.charge_id) if row.charge_id else None,
        "fee_item_id": str(row.fee_item_id),
        "fee_item_name": fee_item.item_name if fee_item else None,
        "description": row.description, "quantity": str(row.quantity),
        "unit_price_snapshot": money(row.unit_price_snapshot), "amount_snapshot": money(row.amount_snapshot),
        "adjusted_amount": money(row.adjusted_amount), "paid_amount": money(row.paid_amount),
        "outstanding_amount": money(money(row.amount_snapshot) - money(row.adjusted_amount) - money(row.paid_amount)),
        "service_start": _iso(row.service_start), "service_end": _iso(row.service_end),
    }


def bill_item(row: ArBill) -> dict:
    return {
        "id": str(row.id), "org_id": str(row.org_id), "bill_no": row.bill_no,
        "account_id": str(row.account_id), "party_id": str(row.party_id),
        "bill_to_name_snapshot": row.bill_to_name_snapshot, "period_label": row.period_label,
        "period_start": _iso(row.period_start), "period_end": _iso(row.period_end),
        "bill_date": _iso(row.bill_date), "due_date": _iso(row.due_date), "currency_code": row.currency_code,
        "total_amount": money(row.total_amount), "adjusted_amount": money(row.adjusted_amount),
        "paid_amount": money(row.paid_amount), "balance_amount": money(row.balance_amount),
        "status_code": row.status_code, "created_at": _iso(row.created_at),
    }


def adjustment_item(row: ArAdjustment) -> dict:
    return {
        "id": str(row.id), "org_id": str(row.org_id), "adjustment_no": row.adjustment_no,
        "bill_line_id": str(row.bill_line_id), "adjustment_type_code": row.adjustment_type_code,
        "amount": money(row.amount), "reason": row.reason, "status_code": row.status_code,
        "wf_instance_id": str(row.wf_instance_id) if row.wf_instance_id else None,
        "created_at": _iso(row.created_at),
    }


def payment_item(row: ArPayment) -> dict:
    return {
        "id": str(row.id), "org_id": str(row.org_id), "payment_no": row.payment_no,
        "account_id": str(row.account_id),
        "payer_party_id": str(row.payer_party_id) if row.payer_party_id else None,
        "payer_name": row.payer_name, "amount": money(row.amount),
        "unallocated_amount": money(row.unallocated_amount), "currency_code": row.currency_code,
        "pay_method_code": row.pay_method_code, "channel_trade_no": row.channel_trade_no,
        "paid_at": _iso(row.paid_at), "status_code": row.status_code, "created_at": _iso(row.created_at),
    }


def _outstanding(line: ArBillLine) -> Decimal:
    """账单明细未结金额 = 应收快照 − 调整 − 已收；与 `_allocate_one` 的校验口径一致。"""
    return money(money(line.amount_snapshot) - money(line.adjusted_amount) - money(line.paid_amount))


def allocation_item(row: ArPaymentAllocation) -> dict:
    return {
        "id": str(row.id), "payment_id": str(row.payment_id), "bill_line_id": str(row.bill_line_id),
        "amount": money(row.amount), "reversed_at": _iso(row.reversed_at), "created_at": _iso(row.created_at),
    }


def refund_item(row: ArRefund) -> dict:
    return {
        "id": str(row.id), "org_id": str(row.org_id), "refund_no": row.refund_no,
        "account_id": str(row.account_id), "payment_id": str(row.payment_id),
        "bill_line_id": str(row.bill_line_id) if row.bill_line_id else None,
        "amount": money(row.amount), "refund_method_code": row.refund_method_code, "reason": row.reason,
        "is_receivable_reduced": row.is_receivable_reduced,
        "status_code": row.status_code, "refunded_at": _iso(row.refunded_at),
        "wf_instance_id": str(row.wf_instance_id) if row.wf_instance_id else None,
        "created_at": _iso(row.created_at),
    }


# ══════════════════════════════════════════════════════════════════════════
# 服务
# ══════════════════════════════════════════════════════════════════════════


class ArService:
    # ─────────────────────────── 金额重算（核心不变式）───────────────────────────

    async def recalc_bill_line(self, session, line: ArBillLine) -> ArBillLine:
        """重算明细的调整/已收：调整 = 审批通过的调整之和；已收 = 分配 − 退费（R-FEE-01）。"""
        line.adjusted_amount = money(await repository.approved_adjustment_sum(session, line.id))
        allocated = await repository.allocated_sum(session, line.id)
        refunded = await repository.completed_refund_sum_by_line(session, line.id)
        line.paid_amount = money(allocated - refunded)
        await repository.save(session, line)
        return line

    async def recalc_bill(self, session, bill: ArBill) -> ArBill:
        """按明细汇总账单金额并推导状态（R-FEE-02）。作废/草稿态不参与推导。"""
        lines = await repository.bill_lines(session, bill.id)
        bill.total_amount = money(sum((money(x.amount_snapshot) for x in lines), ZERO))
        bill.adjusted_amount = money(sum((money(x.adjusted_amount) for x in lines), ZERO))
        bill.paid_amount = money(sum((money(x.paid_amount) for x in lines), ZERO))
        bill.balance_amount = money(bill.total_amount - bill.adjusted_amount - bill.paid_amount)
        if bill.status_code not in ("voided", "draft"):
            refunded = await repository.completed_refund_sum_by_bill(session, bill.id)
            bill.status_code = self.derive_bill_status(bill, refunded)
        await repository.save(session, bill)
        await _notify_bill_status(session, bill)
        return bill

    @staticmethod
    def derive_bill_status(bill: ArBill, refunded: Decimal = ZERO) -> str:
        total, adjusted, paid, balance = (
            money(bill.total_amount), money(bill.adjusted_amount),
            money(bill.paid_amount), money(bill.balance_amount),
        )
        if balance <= ZERO:
            return "waived" if adjusted > ZERO and paid <= ZERO else "paid"
        if paid > ZERO:
            return "partially_paid"
        if refunded > ZERO:
            return "refunded"
        return "unpaid"

    # ─────────────────────────── 公开服务（供 L3 在同一事务内调用）───────────────────────────

    async def ensure_account(
        self,
        session,
        *,
        org_id: UUID,
        party_id: UUID,
        account_type_code: str,
        account_no: str | None = None,
        account_name: str | None = None,
        currency_code: str = "CNY",
        opened_on: date | None = None,
        default_payer_party_id: UUID | None = None,
        created_by: UUID | None = None,
    ) -> ArAccount:
        """按主体取得或创建账户（幂等）：给了户号按户号查，否则按主体+类型取活动账户。"""
        if account_no:
            existing = await repository.account_by_no(session, org_id, account_no)
            if existing:
                return existing
        else:
            candidates = [
                row
                for row in await repository.accounts_of_party(session, party_id)
                if row.account_type_code == account_type_code
            ]
            if candidates:
                return candidates[0]
        number = account_no or _number("ZH")
        row = ArAccount(
            org_id=org_id, account_no=number, account_name=account_name or number,
            account_type_code=account_type_code, party_id=party_id,
            default_payer_party_id=default_payer_party_id, currency_code=currency_code,
            status_code="active", opened_on=opened_on or local_now().date(),
            created_by=created_by, updated_by=created_by,
        )
        return await repository.add(session, row)

    async def create_charges(
        self, session, *, org_id: UUID, items: list, created_by: UUID | None = None
    ) -> list[ArCharge]:
        """批量生成计费明细；按（来源类型、来源单据、来源明细、收费项目）幂等，重复调用返回已有记录。"""
        if not items:
            return []
        accounts = {row.id: row for row in await repository.accounts_by_ids(
            session, list({item.account_id for item in items}))}
        fee_items = {row.id: row for row in await repository.fee_items_by_ids(
            session, list({item.fee_item_id for item in items}))}
        rows: list[ArCharge] = []
        for item in items:
            account = accounts.get(item.account_id)
            if account is None:
                raise AppException("收费账户不存在", 404)
            if account.org_id != org_id:
                raise AppException("收费账户不属于当前组织", 409)
            if account.status_code == "closed":
                raise AppException(f"账户 {account.account_no} 已销户，不能计费", 409)
            fee_item = fee_items.get(item.fee_item_id)
            if fee_item is None:
                raise AppException("收费项目不存在", 404)
            if not fee_item.is_active:
                raise AppException(f"收费项目 {fee_item.item_no} 已停用", 409)
            existing = await repository.charge_by_source(
                session, source_type_code=item.source_type_code, source_id=item.source_id,
                source_line_id=item.source_line_id, fee_item_id=item.fee_item_id,
            )
            if existing:
                rows.append(existing)
                continue
            amount = money(item.amount) if item.amount is not None else money(
                Decimal(str(item.quantity)) * Decimal(str(item.unit_price)))
            row = ArCharge(
                org_id=org_id, account_id=item.account_id, fee_item_id=item.fee_item_id,
                fee_standard_id=item.fee_standard_id, description=clean(item.description),
                quantity=item.quantity, unit_price=money(item.unit_price), amount=amount,
                currency_code=item.currency_code or account.currency_code,
                charge_date=item.charge_date, service_start=item.service_start, service_end=item.service_end,
                source_type_code=item.source_type_code, source_id=item.source_id,
                source_line_id=item.source_line_id, status_code=CHARGE_PENDING,
                created_by=created_by, updated_by=created_by,
            )
            rows.append(await repository.add(session, row))
        return rows

    async def cancel_charge(self, session, charge_id: UUID, *, created_by: UUID | None = None) -> ArCharge:
        """取消待出账的计费明细；已出账的不能取消（R-FEE-03）。"""
        row = await repository.charge(session, charge_id, lock=True)
        if row is None:
            raise AppException("计费明细不存在", 404)
        if row.status_code != CHARGE_PENDING:
            raise AppException("已出账的计费明细不能取消", 409)
        row.status_code = CHARGE_CANCELLED
        row.updated_by = created_by
        return await repository.save(session, row)

    async def issue_bills(
        self,
        session,
        *,
        org_id: UUID,
        bill_date: date,
        charge_ids: list[UUID] | None = None,
        account_ids: list[UUID] | None = None,
        due_date: date | None = None,
        period_start: date | None = None,
        period_end: date | None = None,
        period_label: str | None = None,
        apply_prepaid: bool = False,
        created_by: UUID | None = None,
    ) -> list[ArBill]:
        """把待出账的计费明细按账户合并成账单；返回账单（供 L3 写扩展表）。"""
        charges = await repository.pending_charges(
            session, charge_ids=charge_ids, account_ids=account_ids, lock=True
        )
        if not charges:
            return []
        grouped: dict[UUID, list[ArCharge]] = {}
        for charge in charges:
            grouped.setdefault(charge.account_id, []).append(charge)
        accounts = {row.id: row for row in await repository.accounts_by_ids(
            session, list(grouped.keys()), lock=True)}
        bills: list[ArBill] = []
        for account_id, items in grouped.items():
            account = accounts.get(account_id)
            if account is None:
                raise AppException("收费账户不存在", 404)
            if account.org_id != org_id:
                raise AppException("收费账户不属于当前组织", 409)
            bill = ArBill(
                org_id=org_id, bill_no=_number("ZD"), account_id=account_id, party_id=account.party_id,
                bill_to_name_snapshot=account.account_name, period_start=period_start,
                period_end=period_end, period_label=clean(period_label), bill_date=bill_date,
                due_date=due_date, currency_code=account.currency_code,
                total_amount=ZERO, adjusted_amount=ZERO, paid_amount=ZERO, balance_amount=ZERO,
                status_code="unpaid", created_by=created_by, updated_by=created_by,
            )
            await repository.add(session, bill)
            for index, charge in enumerate(items, start=1):
                line = ArBillLine(
                    org_id=org_id, bill_id=bill.id, line_no=index, charge_id=charge.id,
                    fee_item_id=charge.fee_item_id, fee_standard_id=charge.fee_standard_id,
                    description=charge.description, quantity=charge.quantity,
                    unit_price_snapshot=money(charge.unit_price), amount_snapshot=money(charge.amount),
                    service_start=charge.service_start, service_end=charge.service_end,
                    adjusted_amount=ZERO, paid_amount=ZERO,
                    created_by=created_by, updated_by=created_by,
                )
                await repository.add(session, line)
                charge.status_code = CHARGE_BILLED
                charge.bill_line_id = line.id
                charge.updated_by = created_by
                await repository.save(session, charge)
            await self.recalc_bill(session, bill)
            if apply_prepaid:
                await self._apply_prepaid(session, bill, created_by=created_by)
                await self.recalc_bill(session, bill)
            bills.append(bill)
            _emit(session, "ar_bill_issued", {
                "bill_id": str(bill.id), "bill_no": bill.bill_no, "account_id": str(account_id),
                "total_amount": str(money(bill.total_amount)), "period_label": bill.period_label,
            }, created_by=created_by)
        return bills

    async def record_payment(
        self,
        session,
        *,
        org_id: UUID,
        account_id: UUID,
        amount: Decimal,
        pay_method_code: str,
        currency_code: str = "CNY",
        paid_at: datetime | None = None,
        payer_party_id: UUID | None = None,
        payer_name: str | None = None,
        channel_trade_no: str | None = None,
        allocations: list | None = None,
        auto_allocate: bool = True,
        created_by: UUID | None = None,
    ) -> ArPayment:
        """登记一笔收款；第三方交易号已存在时直接返回原记录（幂等，防重复入账）。"""
        amount = money(amount)
        if amount <= ZERO:
            raise AppException("收款金额必须大于 0", 400)
        if channel_trade_no:
            existing = await repository.payment_by_trade_no(session, channel_trade_no)
            if existing:
                return existing
        account = await repository.account(session, account_id, lock=True)
        if account is None:
            raise AppException("收费账户不存在", 404)
        if account.org_id != org_id:
            raise AppException("收费账户不属于当前组织", 409)
        if account.status_code == "closed":
            raise AppException("账户已销户，不能收款", 409)
        payment = ArPayment(
            org_id=org_id, payment_no=_number("SK"), account_id=account_id,
            payer_party_id=payer_party_id, payer_name=clean(payer_name), amount=amount,
            unallocated_amount=amount, currency_code=currency_code, pay_method_code=pay_method_code,
            channel_trade_no=channel_trade_no, paid_at=paid_at or utc_now(), status_code="succeeded",
            created_by=created_by, updated_by=created_by,
        )
        await repository.add(session, payment)
        if allocations:
            await self._allocate_manual(session, payment, account, allocations, created_by=created_by)
        elif auto_allocate:
            await self._allocate_auto(session, payment, account, created_by=created_by)
        await self.recalc_payment(session, payment)
        _emit(session, "ar_payment_received", {
            "payment_id": str(payment.id), "payment_no": payment.payment_no,
            "account_id": str(account_id), "amount": str(money(payment.amount)),
            "pay_method_code": payment.pay_method_code,
        }, created_by=created_by)
        if payment.unallocated_amount < payment.amount:
            _emit(session, "ar_payment_allocated", {
                "payment_id": str(payment.id), "payment_no": payment.payment_no,
                "allocated_amount": str(money(payment.amount - payment.unallocated_amount)),
            }, created_by=created_by)
        return payment

    async def apply_payment(self, session, *, payment_id, allocations, created_by=None):
        """公开事务内分配能力；调用方已校验账户、项目和组织范围。锁账户并保留在途退款占用。"""
        payment = await repository.payment(session, payment_id)
        if payment is None or payment.status_code != "succeeded":
            raise AppException("收款不可用于抵扣", 409)
        account = await repository.account(session, payment.account_id, lock=True)
        payment = await repository.payment(session, payment_id, lock=True)
        _, _, refunds = await repository.refund_sources(session, account.id, account.org_id)
        reserved = sum((money(r.amount) for r in refunds if r.payment_id == payment.id
            and r.bill_line_id is None and r.status_code in ("pending_approval", "approved")), ZERO)
        total = money(sum((money(x.amount) for x in allocations), ZERO))
        if total > money(payment.unallocated_amount) - reserved:
            raise AppException("分配金额超过扣除在途退款后的可用预收余额", 409)
        await self._allocate_manual(session, payment, account, allocations, created_by=created_by)
        await self.recalc_payment(session, payment)
        return payment

    async def withdraw_unpaid_bills(self, session, bill_ids, reason, user, *, expected_line_ids, extra_blockers=None, is_preview=True):
        """在调用者事务内预检/撤回整组无资金历史账单；作废后取消原计费来源。"""
        bills = await repository.withdrawal_bills(session, bill_ids, user)
        if {b.id for b in bills} != set(bill_ids):
            raise AppException("部分账单不存在或不在账单管理范围，不能整批撤回", 403)
        # 与缴费、退费统一先锁账户，之后再锁账单，防止并发收款穿透预检。
        for account_id in sorted({b.account_id for b in bills}, key=str):
            await repository.account(session, account_id, lock=True)
        bills = [await repository.bill(session, b.id, lock=True) for b in bills]
        funded = await repository.bill_withdrawal_blockers(session, bill_ids)
        blockers, charges_by_bill = (await extra_blockers(session) if extra_blockers else []), {}
        expected = set(expected_line_ids)
        actual = set()
        for bill in bills:
            ensure_org_access(user, bill.org_id, "ar_bill:manage")
            lines = await repository.bill_lines(session, bill.id)
            actual.update(line.id for line in lines)
            charges = await repository.withdrawal_charges(session, bill.id)
            charges_by_bill[bill.id] = charges
            if bill.id in funded or money(bill.paid_amount) > ZERO:
                blockers.append(dict(student_name=bill.bill_to_name_snapshot, bill_no=bill.bill_no, reason=funded.get(bill.id, "账单已有实收，请通过单笔退费处理")))
            elif {line.charge_id for line in lines} != {c.id for c in charges} or any(c.bill_line_id and c.bill_line_id not in expected for c in charges):
                blockers.append(dict(student_name=bill.bill_to_name_snapshot, bill_no=bill.bill_no, reason="计费来源不完整或已关联其他账单，请先核对"))
            elif money(bill.adjusted_amount) > ZERO:
                if "ar_adjustment:manage" not in user.permissions:
                    blockers.append(dict(student_name=bill.bill_to_name_snapshot, bill_no=bill.bill_no, reason="含减免调整，需账单调整权限才能整批撤回"))
                else:
                    ensure_org_access(user, bill.org_id, "ar_adjustment:manage")
                    for line in lines:
                        if money(line.adjusted_amount) > ZERO and await repository.authorized_bill_line(session, line.id, user, "ar_adjustment:manage") is None:
                            blockers.append(dict(student_name=bill.bill_to_name_snapshot, bill_no=bill.bill_no, reason="部分减免明细不在账单调整范围，不能整批撤回"))
                            break
        if actual != expected:
            raise AppException("本批次关联账单含其他收费明细或缺少明细，不能整体撤回", 409)
        if not is_preview and blockers:
            raise AppException(f"本批次有{len(blockers)}张账单不能撤回：{blockers[0]['bill_no']}，{blockers[0]['reason']}；本次未撤回任何账单", 409)
        if not is_preview:
            for bill in bills:
                # 账单与已审批的减免保留为历史，不冲销或删除资金流水。
                charges = charges_by_bill[bill.id]
                if bill.status_code != "voided":
                    await self.void_bill(session, bill.id, reason, created_by=user.user_id, allow_adjustments=True)
                for charge in charges:
                    charge.status_code = CHARGE_CANCELLED
                    charge.updated_by = user.user_id
                    await repository.save(session, charge)
        return dict(bill_count=len(bills), blockers=blockers, can_withdraw=not blockers)

    async def void_bill(self, session, bill_id: UUID, reason: str, *, created_by: UUID | None = None, allow_adjustments: bool = False) -> ArBill:
        """作废账单：明细退回待出账（R-FEE-03：已有收款/调整的账单不能直接作废）。"""
        bill = await repository.bill(session, bill_id, lock=True)
        if bill is None:
            raise AppException("账单不存在", 404)
        if bill.status_code == "voided":
            raise AppException("账单已作废", 409)
        if money(bill.paid_amount) > ZERO or (money(bill.adjusted_amount) > ZERO and not allow_adjustments):
            raise AppException("该账单已有收款或调整，请先冲回或退费", 409)
        for charge in await repository.charges_by_bill(session, bill.id, lock=True):
            charge.status_code = CHARGE_PENDING
            charge.bill_line_id = None
            charge.updated_by = created_by
            await repository.save(session, charge)
        bill.status_code = "voided"
        bill.flex_form = {**(bill.flex_form or {}), "void_reason": clean(reason)}
        bill.updated_by = created_by
        await repository.save(session, bill)
        await _notify_bill_status(session, bill)
        _emit(session, "ar_bill_voided", {
            "bill_id": str(bill.id), "bill_no": bill.bill_no, "reason": clean(reason),
        }, created_by=created_by)
        return bill

    # ─────────────────────────── 核销 ───────────────────────────

    async def _allocate_manual(self, session, payment, account, allocations, *, created_by=None) -> None:
        if money(sum((money(item.amount) for item in allocations), ZERO)) > money(payment.unallocated_amount):
            raise AppException("缴费分配合计超过该收款可用余额", 409)
        pairs = await repository.bill_lines_of_account(session, account.id)
        lines = {line.id: line for line, _bill in pairs}
        for item in allocations:
            line = lines.get(item.bill_line_id)
            if line is None:
                raise AppException("账单明细不存在或不属于同一账户", 409)
            await self._allocate_one(session, payment, line, money(item.amount), created_by=created_by)

    async def _allocate_auto(self, session, payment, account, *, created_by=None) -> None:
        """按应缴日期、出账日期从早到晚依次分配（ar-billing-design §5.4）。"""
        remaining = money(payment.amount)
        pairs = await repository.bill_lines_of_account(session, account.id)
        for line, _bill in pairs:
            if remaining <= ZERO:
                break
            outstanding = money(money(line.amount_snapshot) - money(line.adjusted_amount) - money(line.paid_amount))
            if outstanding <= ZERO:
                continue
            take = outstanding if outstanding < remaining else remaining
            await self._allocate_one(session, payment, line, take, created_by=created_by)
            remaining = money(remaining - take)

    async def _allocate_one(self, session, payment, line, amount: Decimal, *, created_by=None) -> None:
        if amount <= ZERO:
            raise AppException("分配金额必须大于 0", 400)
        outstanding = money(money(line.amount_snapshot) - money(line.adjusted_amount) - money(line.paid_amount))
        if amount > outstanding:
            raise AppException("分配金额超过该明细未结金额", 409)
        allocation = ArPaymentAllocation(
            org_id=payment.org_id, payment_id=payment.id, bill_line_id=line.id, amount=money(amount),
            created_by=created_by, updated_by=created_by,
        )
        await repository.add(session, allocation)
        await self.recalc_bill_line(session, line)
        bill = await repository.bill(session, line.bill_id)
        if bill is not None:
            await self.recalc_bill(session, bill)

    async def _apply_prepaid(self, session, bill: ArBill, *, created_by=None) -> None:
        """出账时用账户下的预收款抵扣本账单（ar-billing-design §5.4，可选）。"""
        payments = await repository.prepaid_payments_of_account(session, bill.account_id, lock=True)
        if not payments:
            return
        _, _, refunds = await repository.refund_sources(session, bill.account_id, bill.org_id)
        remaining = money(bill.balance_amount)
        for payment in payments:
            if remaining <= ZERO:
                break
            lines = await repository.bill_lines(session, bill.id)
            for line in lines:
                outstanding = money(money(line.amount_snapshot) - money(line.adjusted_amount) - money(line.paid_amount))
                if outstanding <= ZERO:
                    continue
                reserved = sum((money(r.amount) for r in refunds if r.payment_id == payment.id
                    and r.bill_line_id is None and r.status_code in ("pending_approval", "approved")), ZERO)
                available = money(payment.unallocated_amount) - reserved
                if available <= ZERO:
                    break
                take = min(outstanding, remaining, available)
                if take <= ZERO:
                    continue
                await self._allocate_one(session, payment, line, take, created_by=created_by)
                remaining = money(remaining - take)
                await self.recalc_payment(session, payment)
            await self.recalc_bill(session, bill)

    async def recalc_payment(self, session, payment: ArPayment) -> ArPayment:
        """未分配 = 收款金额 − 未冲回分配之和 − 从预收部分退回的退款。"""
        allocated = await repository.allocated_sum_by_payment(session, payment.id)
        refunded = await repository.unallocated_refund_sum_by_payment(session, payment.id)
        payment.unallocated_amount = money(money(payment.amount) - allocated - refunded)
        return await repository.save(session, payment)

    async def reverse_allocation(self, session, allocation_id: UUID, *, created_by=None) -> ArPaymentAllocation:
        """冲回一条分配（不删记录，写冲回时间）。"""
        allocation = await repository.allocation(session, allocation_id)
        if allocation is None:
            raise AppException("分配记录不存在", 404)
        payment = await repository.payment(session, allocation.payment_id)
        if payment is None:
            raise AppException("原收款不存在", 404)
        await repository.account(session, payment.account_id, lock=True)
        allocation = await repository.allocation(session, allocation_id, lock=True)
        if allocation.reversed_at is not None:
            raise AppException("该分配已冲回", 409)
        refunds = await repository.refunds_by_line(session, allocation.bill_line_id)
        if any(r.payment_id == allocation.payment_id and r.status_code in ("pending_approval", "approved", "refunded") for r in refunds):
            raise AppException("该缴费分配存在在途或已完成退费，不能整笔冲回；请通过退费记录核对", 409)
        allocation.reversed_at = utc_now()
        allocation.updated_by = created_by
        await repository.save(session, allocation)
        line = await repository.bill_line(session, allocation.bill_line_id)
        if line is not None:
            await self.recalc_bill_line(session, line)
            bill = await repository.bill(session, line.bill_id)
            if bill is not None:
                await self.recalc_bill(session, bill)
        payment = await repository.payment(session, allocation.payment_id)
        if payment is not None:
            await self.recalc_payment(session, payment)
        return allocation

    async def void_payment(self, session, payment_id: UUID, reason: str = "", *, created_by=None) -> ArPayment:
        """作废收款：冲回全部未冲回分配，余额归还（预收清零）。"""
        payment = await repository.payment(session, payment_id)
        if payment is None:
            raise AppException("收款记录不存在", 404)
        account = await repository.account(session, payment.account_id, lock=True)
        payment = await repository.payment(session, payment_id, lock=True)
        if payment.status_code == "voided":
            raise AppException("收款已作废", 409)
        _, _, refunds = await repository.refund_sources(session, account.id, account.org_id)
        if any(r.payment_id == payment.id for r in refunds):
            raise AppException("该收款已有在途或已完成退费，不能直接作废", 409)
        for allocation in await repository.allocations_by_payment(session, payment.id, active_only=True):
            await self.reverse_allocation(session, allocation.id, created_by=created_by)
        payment.status_code = "voided"
        payment.unallocated_amount = ZERO
        payment.flex_form = {**(payment.flex_form or {}), "void_reason": clean(reason)}
        payment.updated_by = created_by
        return await repository.save(session, payment)

    # ─────────────────────────── 调整 ───────────────────────────

    async def request_adjustment(
        self, session, *, org_id: UUID, bill_line_id: UUID, adjustment_type_code: str,
        amount: Decimal, reason: str | None = None, created_by: UUID | None = None,
    ) -> ArAdjustment:
        """发起账单调整（减免/折扣/更正/坏账核销）；审批通过前不影响账单金额（R-FEE-06）。"""
        line = await repository.bill_line(session, bill_line_id)
        if line is None:
            raise AppException("账单明细不存在", 404)
        bill = await repository.bill(session, line.bill_id)
        if bill is None or bill.status_code == "voided" or bill.org_id != org_id:
            raise AppException("账单不存在或已作废", 409)
        await repository.account(session, bill.account_id, lock=True)
        line = await repository.bill_line(session, bill_line_id, lock=True)
        amount = money(amount)
        if amount <= ZERO:
            raise AppException("调整金额必须大于 0", 400)
        ceiling = money(money(line.amount_snapshot) - money(line.paid_amount))
        if money(line.adjusted_amount) + amount > ceiling:
            raise AppException("调整后金额不能超过该明细应收", 409)
        row = ArAdjustment(
            org_id=org_id, adjustment_no=_number("TZ"), bill_line_id=bill_line_id,
            adjustment_type_code=adjustment_type_code, amount=amount, reason=clean(reason),
            status_code="pending_approval", created_by=created_by, updated_by=created_by,
        )
        return await repository.add(session, row)

    async def decide_adjustment(
        self, session, adjustment_id: UUID, *, approve: bool, note: str | None = None,
        wf_instance_id: UUID | None = None, current_user=None,
    ) -> ArAdjustment:
        """审批调整（由 workflow 回调或接口直接调用）；通过后重算明细与账单。"""
        row = await repository.adjustment(session, adjustment_id, lock=True)
        if row is None:
            raise AppException("调整单不存在", 404)
        if row.status_code != "pending_approval":
            raise AppException("该调整单已处理", 409)
        if approve:
            bill_line = await repository.bill_line(session, row.bill_line_id)
            bill = await repository.bill(session, bill_line.bill_id) if bill_line else None
            if bill is None or bill.status_code == "voided":
                raise AppException("账单不存在或已作废", 409)
            await repository.account(session, bill.account_id, lock=True)
            line = await repository.bill_line(session, row.bill_line_id, lock=True)
            if line is None or money(line.adjusted_amount)+money(row.amount)+money(line.paid_amount) > money(line.amount_snapshot):
                raise AppException("费用余额已变化，调整金额超过当前可调减金额", 409)
        actor = getattr(current_user, "user_id", None)
        row.status_code = "approved" if approve else "rejected"
        if note is not None:
            row.flex_form = {**(row.flex_form or {}), "decision_note": clean(note)}
        if wf_instance_id is not None:
            row.wf_instance_id = wf_instance_id
        row.updated_by = actor
        await repository.save(session, row)
        if approve:
            line = await repository.bill_line(session, row.bill_line_id)
            if line is not None:
                await self.recalc_bill_line(session, line)
                bill = await repository.bill(session, line.bill_id)
                if bill is not None:
                    await self.recalc_bill(session, bill)
            _emit(session, "ar_adjustment_approved", {
                "adjustment_id": str(row.id), "adjustment_no": row.adjustment_no,
                "bill_line_id": str(row.bill_line_id), "amount": str(money(row.amount)),
                "adjustment_type_code": row.adjustment_type_code,
            }, created_by=actor)
        return row

    # ─────────────────────────── 退费 ───────────────────────────

    async def refundable_sources(self, session, *, account_id, org_id, exclude_refund_id=None, diagnostics=None):
        """公开读契约：调用方先校验账户权限；金额为资金上限，不代表核定应退金额。"""
        payments, allocations, refunds = await repository.refund_sources(session, account_id, org_id)
        refunds = [r for r in refunds if r.id != exclude_refund_id]
        pending = [r for r in refunds if r.status_code != "refunded"]
        sources = []
        for payment in payments:
            reserved = sum((money(r.amount) for r in pending if r.payment_id == payment.id and r.bill_line_id is None), ZERO)
            available = max(ZERO, money(payment.unallocated_amount) - reserved)
            if available > ZERO:
                sources.append({"payment_id": str(payment.id), "payment_no": payment.payment_no,
                                "bill_line_id": None, "item_name": "未核销预收款", "refundable_amount": available})
        grouped = {}
        for allocation, line, bill, item in allocations:
            key = (allocation.payment_id, line.id)
            if key not in grouped:
                grouped[key] = [ZERO, line, bill, item]
            grouped[key][0] += money(allocation.amount)
        by_payment = {p.id: p for p in payments}
        for (payment_id, line_id), (allocated, line, bill, item) in grouped.items():
            used = sum((money(r.amount) for r in refunds if r.payment_id == payment_id and r.bill_line_id == line_id), ZERO)
            reserved = sum((money(r.amount) for r in pending if r.bill_line_id == line_id), ZERO)
            available = max(ZERO, min(allocated - used, money(line.paid_amount) - reserved))
            if available > ZERO:
                sources.append({"payment_id": str(payment_id), "payment_no": by_payment[payment_id].payment_no,
                                "bill_line_id": str(line_id), "bill_no": bill.bill_no,
                                "item_name": item.item_name, "refundable_amount": available})
        if diagnostics is not None:
            diagnostics.update(successful_payment_count=len(payments),
                               refundable_allocation_count=len(allocations),
                               active_refund_count=len(refunds))
        return sources

    async def request_refund(
        self, session, *, org_id: UUID, account_id: UUID, payment_id: UUID, amount: Decimal,
        bill_line_id: UUID | None = None, refund_method_code: str | None = None,
        reason: str | None = None, created_by: UUID | None = None, is_receivable_reduced: bool = False,
    ) -> ArRefund:
        """发起退费（须审批，R-FEE-06）。指定明细时不得超过该明细已收；不指定时不得超过预收余额。"""
        if is_receivable_reduced and bill_line_id is None:
            raise AppException("退回预收款不需要减少应收", 409)
        account = await repository.account(session, account_id, lock=True)
        if account is None or account.org_id != org_id or account.deleted_at is not None:
            raise AppException("收费账户不存在或组织不一致", 409)
        payment = await repository.payment(session, payment_id, lock=True)
        if payment is None:
            raise AppException("原收款不存在", 404)
        if payment.account_id != account_id:
            raise AppException("收款与账户不一致", 409)
        if payment.org_id != org_id:
            raise AppException("收款与组织不一致", 409)
        if payment.status_code == "voided":
            raise AppException("原收款已作废，不能退费", 409)
        amount = money(amount)
        if amount <= ZERO:
            raise AppException("退费金额必须大于 0", 400)
        sources = await self.refundable_sources(session, account_id=account_id, org_id=org_id)
        source = next((s for s in sources if s["payment_id"] == str(payment_id)
                       and s["bill_line_id"] == (str(bill_line_id) if bill_line_id else None)), None)
        if source is None or amount > source["refundable_amount"]:
            raise AppException("退费来源无效、项目不可退或金额超过扣除在途退费后的可退余额", 409)
        if bill_line_id is not None:
            line = await repository.bill_line(session, bill_line_id)
            if line is None:
                raise AppException("账单明细不存在", 404)
            if amount > money(line.paid_amount):
                raise AppException("退费金额超过该明细已收金额", 409)
        else:
            refundable = money(payment.amount) - await repository.completed_refund_sum_by_payment(session, payment.id)
            if amount > money(payment.unallocated_amount) or amount > money(refundable):
                raise AppException("退费金额超过可退的预收余额", 409)
        row = ArRefund(
            org_id=org_id, refund_no=_number("TK"), account_id=account_id, payment_id=payment_id,
            bill_line_id=bill_line_id, amount=amount, refund_method_code=refund_method_code,
            reason=clean(reason), status_code="pending_approval", is_receivable_reduced=is_receivable_reduced,
            created_by=created_by, updated_by=created_by,
        )
        return await repository.add(session, row)

    async def complete_refund(self, session, refund_id: UUID, *, current_user=None) -> ArRefund:
        """确认退款完成：重算明细/账单/收款余额；退回预收时从 unallocated 里扣。"""
        row = await repository.refund(session, refund_id, lock=True)
        if row is None:
            raise AppException("退费单不存在", 404)
        if row.status_code == "refunded":
            raise AppException("该退费单已完成", 409)
        if row.status_code == "rejected":
            raise AppException("该退费单已被驳回", 409)
        if row.is_receivable_reduced:
            if current_user is None or "ar_adjustment:manage" not in current_user.permissions:
                raise AppException("同时减少应收需要账单调整权限", 403)
            ensure_org_access(current_user, row.org_id, "ar_adjustment:manage")
            if await repository.authorized_bill_line(session, row.bill_line_id, current_user, "ar_adjustment:manage") is None:
                raise AppException("对应费用不在应收调整权限范围", 403)
        await repository.account(session, row.account_id, lock=True)
        await repository.payment(session, row.payment_id, lock=True)
        sources = await self.refundable_sources(session, account_id=row.account_id, org_id=row.org_id, exclude_refund_id=row.id)
        source = next((s for s in sources if s["payment_id"] == str(row.payment_id)
                       and s["bill_line_id"] == (str(row.bill_line_id) if row.bill_line_id else None)), None)
        if source is None or money(row.amount) > source["refundable_amount"]:
            raise AppException("退费来源余额已变化，请重新核定后办理", 409)
        actor = getattr(current_user, "user_id", None)
        row.status_code = "refunded"
        row.refunded_at = utc_now()
        row.updated_by = actor
        await repository.save(session, row)
        if row.bill_line_id is not None:
            line = await repository.bill_line(session, row.bill_line_id)
            if line is not None:
                await self.recalc_bill_line(session, line)
                bill = await repository.bill(session, line.bill_id)
                if bill is not None:
                    await self.recalc_bill(session, bill)
        payment = await repository.payment(session, row.payment_id)
        if payment is not None:
            await self.recalc_payment(session, payment)
        if row.is_receivable_reduced:
            adjustment = await self.request_adjustment(session, org_id=row.org_id,
                bill_line_id=row.bill_line_id, adjustment_type_code="correction", amount=row.amount,
                reason=f"退费 {row.refund_no} 同时减少应收：{row.reason or ''}", created_by=actor)
            await self.decide_adjustment(session, adjustment.id, approve=True, current_user=current_user)
        _emit(session, "ar_refund_paid", {
            "refund_id": str(row.id), "refund_no": row.refund_no, "account_id": str(row.account_id),
            "amount": str(money(row.amount)),
        }, created_by=actor)
        return row

    async def void_refund(self, session, refund_id: UUID, *, current_user=None) -> ArRefund:
        row = await repository.refund(session, refund_id, lock=True)
        if row is None:
            raise AppException("退费单不存在", 404)
        if row.status_code == "refunded":
            raise AppException("已完成的退费不能作废", 409)
        row.status_code = "rejected"
        row.updated_by = getattr(current_user, "user_id", None)
        return await repository.save(session, row)

    # ══════════════════════════════════════════════════════════════════════
    # 面向接口（自带事务与权限）；API 层直接调用
    # ══════════════════════════════════════════════════════════════════════

    # ── 收费账户 ──

    async def account_create(self, body, user):
        async with get_session_context() as session, session.begin():
            org_id = resolve_write_org_id(user, None, PERM_ACCOUNT_WRITE)
            row = await self.ensure_account(
                session, org_id=org_id, party_id=body.party_id,
                account_type_code=body.account_type_code, account_no=body.account_no,
                account_name=body.account_name, currency_code=body.currency_code,
                opened_on=body.opened_on, default_payer_party_id=body.default_payer_party_id,
                created_by=user.user_id,
            )
            for field in ("bill_to_party_id", "payment_term_code", "bill_cycle_day", "credit_limit",
                          "status_code", "closed_on"):
                value = getattr(body, field, None)
                if value is not None:
                    setattr(row, field, value)
            await repository.save(session, row)
        return await self.account_detail(row.id, user)

    async def account_update(self, account_id: UUID, body, user):
        async with get_session_context() as session, session.begin():
            row = await repository.account_scoped(session, account_id, user, PERM_ACCOUNT_WRITE, lock=True)
            if row is None:
                raise AppException("收费账户不存在", 404)
            data = body.model_dump(exclude={"account_no", "party_id"})
            for field, value in data.items():
                setattr(row, field, clean(value))
            row.updated_by = user.user_id
            await repository.save(session, row)
        return await self.account_detail(account_id, user)

    async def account_list(self, params, user):
        async with get_session_context() as session:
            rows, total = await repository.accounts(session, params, user)
            return {
                "items": [account_item(row) for row in rows], "total": total,
                "page": params.page, "page_size": params.page_size,
            }

    async def account_detail(self, account_id: UUID, user):
        async with get_session_context() as session:
            row = await repository.account_scoped(session, account_id, user, PERM_ACCOUNT)
            if row is None:
                raise AppException("收费账户不存在", 404)
            return account_item(row)

    async def account_options(self, user, keyword: str | None = None):
        async with get_session_context() as session:
            rows = await repository.account_options(session, user, keyword=keyword)
            return [{"value": str(row.id), "label": f"{row.account_no} · {row.account_name}"} for row in rows]

    # ── 收费项目 ──

    async def create_fee_item_in_session(self, session, *, org_id, item_name, item_type_code,
                                         created_by=None, is_refundable=False, unit_code=None, default_tax_rate=None):
        """调用方已校验业务写权限及组织；与其标准保存处于同一事务，不改写旧项目。"""
        row = ArFeeItem(org_id=org_id, item_no=_number("FI"), item_name=item_name,
                        item_type_code=item_type_code, is_refundable=is_refundable,
                        is_deposit=item_type_code == "deposit", unit_code=unit_code,
                        default_tax_rate=default_tax_rate, is_active=True,
                        created_by=created_by, updated_by=created_by)
        return await repository.add(session, row)

    async def save_fee_standard_in_session(self, session, row, *, is_new=False):
        """行业层校验适用范围后，在同一事务保存标准。"""
        return await repository.add(session, row) if is_new else await repository.save(session, row)

    async def fee_item_create(self, body, user):
        async with get_session_context() as session, session.begin():
            org_id = resolve_write_org_id(user, None, PERM_FEE_ITEM_WRITE)
            item_no = body.item_no or _number("FI")
            if await repository.fee_item_by_no(session, item_no):
                raise AppException(f"收费项目编号 {item_no} 已存在", 409)
            row = ArFeeItem(
                org_id=org_id, item_no=item_no, item_name=body.item_name.strip(),
                item_type_code=body.item_type_code, unit_code=body.unit_code,
                is_refundable=body.is_refundable, is_deposit=body.is_deposit,
                default_tax_rate=body.default_tax_rate, is_active=body.is_active,
                created_by=user.user_id, updated_by=user.user_id,
            )
            await repository.add(session, row)
        return await self.fee_item_detail(row.id, user)

    async def fee_item_update(self, fee_item_id: UUID, body, user):
        async with get_session_context() as session, session.begin():
            row = await repository.fee_item(session, fee_item_id, lock=True)
            if row is None:
                raise AppException("收费项目不存在", 404)
            ensure_org_access(user, row.org_id, PERM_FEE_ITEM_WRITE)
            data = body.model_dump(exclude={"item_no"})
            for field, value in data.items():
                setattr(row, field, clean(value))
            row.updated_by = user.user_id
            await repository.save(session, row)
        return await self.fee_item_detail(fee_item_id, user)

    async def fee_item_list(self, params, user):
        async with get_session_context() as session:
            rows, total = await repository.fee_items(session, params, user)
            return {
                "items": [fee_item_item(row) for row in rows], "total": total,
                "page": params.page, "page_size": params.page_size,
            }

    async def fee_item_detail(self, fee_item_id: UUID, user):
        async with get_session_context() as session:
            row = await repository.fee_item(session, fee_item_id)
            if row is None:
                raise AppException("收费项目不存在", 404)
            ensure_org_access(user, row.org_id, PERM_FEE_ITEM)
            return fee_item_item(row)

    # ── 收费标准 ──

    async def fee_standard_create(self, body, user):
        async with get_session_context() as session, session.begin():
            org_id = resolve_write_org_id(user, None, PERM_FEE_STANDARD_WRITE)
            if await repository.fee_item(session, body.fee_item_id) is None:
                raise AppException("收费项目不存在", 404)
            row = ArFeeStandard(
                org_id=org_id, fee_item_id=body.fee_item_id, standard_name=body.standard_name.strip(),
                price_model_code=body.price_model_code, unit_price=money(body.unit_price),
                currency_code=body.currency_code, billing_cycle_code=body.billing_cycle_code,
                valid_from=body.valid_from, valid_to=body.valid_to,
                created_by=user.user_id, updated_by=user.user_id,
            )
            await repository.add(session, row)
        return await self.fee_standard_detail(row.id, user)

    async def fee_standard_update(self, fee_standard_id: UUID, body, user):
        async with get_session_context() as session, session.begin():
            row = await repository.fee_standard(session, fee_standard_id, lock=True)
            if row is None:
                raise AppException("收费标准不存在", 404)
            ensure_org_access(user, row.org_id, PERM_FEE_STANDARD_WRITE)
            for field, value in body.model_dump().items():
                setattr(row, field, clean(value))
            row.unit_price = money(body.unit_price)
            row.updated_by = user.user_id
            await repository.save(session, row)
        return await self.fee_standard_detail(fee_standard_id, user)

    async def delete_fee_standard_in_session(self, session, ident, user):
        row = await repository.fee_standard(session, ident, lock=True)
        if row is None:
            raise AppException("收费标准不存在", 404)
        ensure_org_access(user, row.org_id, PERM_FEE_STANDARD_WRITE)
        if await repository.fee_standard_has_transactions(session, ident):
            raise AppException("该收费标准已有计费或账单记录，不能删除，请保留历史并另建正确标准", 409)
        row.deleted_at = row.updated_at = utc_now()
        row.deleted_by = row.updated_by = user.user_id
        await repository.save(session, row)
        return {"id": str(ident), "deleted": True}

    async def fee_standard_list(self, params, user):
        async with get_session_context() as session:
            rows, total = await repository.fee_standards(session, params, user)
            return {
                "items": [fee_standard_item(row) for row in rows], "total": total,
                "page": params.page, "page_size": params.page_size,
            }

    async def fee_standard_detail(self, fee_standard_id: UUID, user):
        async with get_session_context() as session:
            row = await repository.fee_standard(session, fee_standard_id)
            if row is None:
                raise AppException("收费标准不存在", 404)
            ensure_org_access(user, row.org_id, PERM_FEE_STANDARD)
            return fee_standard_item(row)

    # ── 计费明细 ──

    async def charge_batch_create(self, body, user):
        async with get_session_context() as session, session.begin():
            org_id = resolve_write_org_id(user, None, PERM_CHARGE_WRITE)
            rows = await self.create_charges(
                session, org_id=org_id, items=body.charges, created_by=user.user_id
            )
            payload = [charge_item(row) for row in rows]
        return {"items": payload, "total": len(payload)}

    async def charge_list(self, params, user):
        async with get_session_context() as session:
            rows, total = await repository.charges(session, params, user)
            return {
                "items": [charge_item(row) for row in rows], "total": total,
                "page": params.page, "page_size": params.page_size,
            }

    async def charge_cancel(self, charge_id: UUID, user):
        async with get_session_context() as session, session.begin():
            row = await repository.charge(session, charge_id, lock=True)
            if row is None:
                raise AppException("计费明细不存在", 404)
            ensure_org_access(user, row.org_id, PERM_CHARGE_WRITE)
            row = await self.cancel_charge(session, charge_id, created_by=user.user_id)
            payload = charge_item(row)
        return payload

    # ── 出账 ──

    async def bill_generate(self, body, user):
        async with get_session_context() as session, session.begin():
            org_id = resolve_write_org_id(user, None, PERM_BILL_WRITE)
            bills = await self.issue_bills(
                session, org_id=org_id, bill_date=body.bill_date, charge_ids=body.charge_ids,
                account_ids=body.account_ids, due_date=body.due_date, period_start=body.period_start,
                period_end=body.period_end, period_label=body.period_label,
                apply_prepaid=getattr(body, "apply_prepaid", False), created_by=user.user_id,
            )
            payload = [bill_item(row) for row in bills]
        return {"items": payload, "total": len(payload)}

    async def bill_list(self, params, user):
        async with get_session_context() as session:
            rows, total = await repository.bills(session, params, user)
            return {
                "items": [bill_item(row) for row in rows], "total": total,
                "page": params.page, "page_size": params.page_size,
            }

    async def bill_detail(self, bill_id: UUID, user):
        async with get_session_context() as session:
            bill = await repository.bill_scoped(session, bill_id, user, PERM_BILL)
            if bill is None:
                raise AppException("账单不存在", 404)
            data = bill_item(bill)
            data["lines"] = [
                bill_line_item(line, item) for line, item in await repository.bill_lines_with_item(session, bill.id)
            ]
            data["payments"] = [
                {**payment_item(payment), "allocations": [
                    allocation_item(a) for a in await repository.allocations_by_payment(session, payment.id)
                ]}
                for payment in await repository.payments_of_account(session, bill.account_id)
            ]
            return data

    async def bill_void(self, bill_id: UUID, body, user):
        async with get_session_context() as session, session.begin():
            bill = await repository.bill_scoped(session, bill_id, user, PERM_BILL_WRITE, lock=True)
            if bill is None:
                raise AppException("账单不存在", 404)
            await self.void_bill(session, bill_id, body.reason, created_by=user.user_id)
        return await self.bill_detail(bill_id, user)

    # ── 调整 ──

    async def adjustment_create(self, body, user):
        async with get_session_context() as session, session.begin():
            org_id = resolve_write_org_id(user, None, PERM_BILL_WRITE)
            row = await self.request_adjustment(
                session, org_id=org_id, bill_line_id=body.bill_line_id,
                adjustment_type_code=body.adjustment_type_code, amount=body.amount,
                reason=body.reason, created_by=user.user_id,
            )
            payload = adjustment_item(row)
        return payload

    async def adjustment_list(self, params, user):
        async with get_session_context() as session:
            rows, total = await repository.adjustments(session, params, user)
            return {
                "items": [adjustment_item(row) for row in rows], "total": total,
                "page": params.page, "page_size": params.page_size,
            }

    async def adjustment_decide(self, adjustment_id: UUID, body, user):
        async with get_session_context() as session, session.begin():
            row = await repository.adjustment(session, adjustment_id, lock=True)
            if row is None:
                raise AppException("调整单不存在", 404)
            ensure_org_access(user, row.org_id, PERM_BILL_WRITE)
            row = await self.decide_adjustment(
                session, adjustment_id, approve=body.approve, note=body.note, current_user=user
            )
            payload = adjustment_item(row)
        return payload

    # ── 收款 ──

    async def payment_create(self, body, user):
        async with get_session_context() as session, session.begin():
            org_id = resolve_write_org_id(user, None, PERM_PAYMENT_WRITE)
            payment = await self.record_payment(
                session, org_id=org_id, account_id=body.account_id, amount=body.amount,
                pay_method_code=body.pay_method_code, currency_code=body.currency_code,
                paid_at=body.paid_at, payer_party_id=body.payer_party_id, payer_name=body.payer_name,
                channel_trade_no=body.channel_trade_no, allocations=body.allocations,
                auto_allocate=body.auto_allocate, created_by=user.user_id,
            )
        return await self.payment_detail(payment.id, user)

    async def payment_list(self, params, user):
        async with get_session_context() as session:
            rows, total = await repository.payments(session, params, user)
            return {
                "items": [payment_item(row) for row in rows], "total": total,
                "page": params.page, "page_size": params.page_size,
            }

    async def payment_detail(self, payment_id: UUID, user):
        async with get_session_context() as session:
            row = await repository.payment(session, payment_id)
            if row is None:
                raise AppException("收款记录不存在", 404)
            ensure_org_access(user, row.org_id, PERM_PAYMENT)
            data = payment_item(row)
            data["allocations"] = [
                allocation_item(a) for a in await repository.allocations_by_payment(session, payment_id)
            ]
            return data

    async def payment_void(self, payment_id: UUID, reason: str, user):
        async with get_session_context() as session, session.begin():
            row = await repository.payment(session, payment_id, lock=True)
            if row is None:
                raise AppException("收款记录不存在", 404)
            ensure_org_access(user, row.org_id, PERM_PAYMENT_WRITE)
            await self.void_payment(session, payment_id, reason, created_by=user.user_id)
        return await self.payment_detail(payment_id, user)

    # ── 登记后手工核销（需求 87 收尾）：`auto_allocate=false` 的收款要靠这里补核销 ──

    async def allocation_plan(self, payment_id: UUID, user) -> dict:
        """某笔收款的核销视图：未核销余额 + 可核销明细 + 已核销记录。"""
        async with get_session_context() as session:
            payment = await repository.authorized_payment(session, payment_id, user, PERM_PAYMENT)
            if payment is None:
                raise AppException("收款记录不存在", 404)
            ensure_org_access(user, payment.org_id, PERM_PAYMENT)
            bill_details = {str(line_id): dict(bill_no=bill_no, fee_item_name=item_name, period_label=period_label)
                for line_id, bill_no, item_name, period_label in await repository.allocated_bill_details(
                    session, payment_id, payment.account_id, payment.org_id)}
            lines = []
            for line, bill, item in await repository.allocatable_lines_of_account(session, payment.account_id):
                outstanding = _outstanding(line)
                if outstanding <= ZERO:
                    continue
                lines.append({
                    "bill_line_id": str(line.id),
                    "bill_id": str(bill.id),
                    "bill_no": bill.bill_no,
                    "bill_status_code": bill.status_code,
                    "due_date": bill.due_date.isoformat() if bill.due_date else None,
                    "period_label": bill.period_label,
                    "fee_item_id": str(line.fee_item_id),
                    "fee_item_name": item.item_name if item is not None else None,
                    "description": line.description,
                    "amount_snapshot": money(line.amount_snapshot),
                    "adjusted_amount": money(line.adjusted_amount),
                    "paid_amount": money(line.paid_amount),
                    "outstanding_amount": outstanding,
                })
            allocations = [
                {**allocation_item(a), **bill_details.get(str(a.bill_line_id), {})}
                for a in await repository.allocations_by_payment(session, payment_id)
            ]
            return {
                "payment": payment_item(payment),
                "unallocated_amount": money(payment.unallocated_amount),
                "allocatable_lines": lines,
                "allocations": allocations,
            }

    async def allocate_payment(self, payment_id: UUID, items: list, user):
        """把一笔收款的预收余额手工核销到指定账单明细。"""
        if not items:
            raise AppException("请至少选择一条要核销的账单明细", 400)
        async with get_session_context() as session, session.begin():
            payment = await repository.payment(session, payment_id)
            if payment is None:
                raise AppException("收款记录不存在", 404)
            ensure_org_access(user, payment.org_id, PERM_PAYMENT_WRITE)
            if payment.status_code == "voided":
                raise AppException("收款已作废，不能核销", 409)
            account = await repository.account(session, payment.account_id)
            if account is None:
                raise AppException("收费账户不存在", 404)
            total = money(sum((money(item.amount) for item in items), ZERO))
            if total > money(payment.unallocated_amount):
                raise AppException(
                    f"核销合计 {total} 超过该收款的未核销余额 {money(payment.unallocated_amount)}", 409
                )
            await self.apply_payment(session, payment_id=payment.id, allocations=items, created_by=user.user_id)
            _emit(session, "ar_payment_allocated", {
                "payment_id": str(payment.id), "payment_no": payment.payment_no,
                "allocated_amount": str(money(payment.amount - payment.unallocated_amount)),
            }, created_by=user.user_id)
        return await self.allocation_plan(payment_id, user)

    async def allocation_reverse(self, allocation_id: UUID, user):
        """冲回一条核销（不删记录，写冲回时间；收款余额回到预收）。"""
        async with get_session_context() as session, session.begin():
            allocation = await repository.allocation(session, allocation_id)
            if allocation is None:
                raise AppException("核销记录不存在", 404)
            ensure_org_access(user, allocation.org_id, PERM_PAYMENT_WRITE)
            payment_id = allocation.payment_id
            await self.reverse_allocation(session, allocation_id, created_by=user.user_id)
        return await self.allocation_plan(payment_id, user)

    # ── 退费 ──

    async def refund_create(self, body, user):
        async with get_session_context() as session, session.begin():
            payment = await repository.authorized_payment(session, body.payment_id, user, PERM_REFUND_WRITE)
            if payment is None:
                raise AppException("收款不存在或无权退费", 404)
            org_id = resolve_write_org_id(user, payment.org_id, PERM_REFUND_WRITE)
            if body.bill_line_id and await repository.authorized_bill_line(session, body.bill_line_id, user, PERM_REFUND_WRITE) is None:
                raise AppException("对应费用不在退费权限范围", 403)
            if body.is_receivable_reduced:
                if "ar_adjustment:manage" not in user.permissions:
                    raise AppException("同时减少应收需要账单调整权限", 403)
                ensure_org_access(user, org_id, "ar_adjustment:manage")
                if await repository.authorized_bill_line(session, body.bill_line_id, user, "ar_adjustment:manage") is None:
                    raise AppException("对应费用不在应收调整权限范围", 403)
            row = await self.request_refund(
                session, org_id=org_id, account_id=body.account_id, payment_id=body.payment_id,
                amount=body.amount, bill_line_id=body.bill_line_id,
                refund_method_code=body.refund_method_code, reason=body.reason, created_by=user.user_id,
                is_receivable_reduced=body.is_receivable_reduced,
            )
            payload = refund_item(row)
        return payload

    async def payment_refund_sources(self, payment_id, user):
        async with get_session_context() as session:
            payment = await repository.authorized_payment(session, payment_id, user, PERM_REFUND_WRITE)
            if payment is None:
                raise AppException("收款不存在或无权退费", 404)
            sources = await self.refundable_sources(session, account_id=payment.account_id, org_id=payment.org_id)
            return {"items": [s for s in sources if s["payment_id"] == str(payment_id)]}

    async def refund_list(self, params, user):
        async with get_session_context() as session:
            rows, total = await repository.refunds(session, params, user)
            items = [refund_item(row) for row in rows]
            # 退费记录页要能看出「退的哪笔收款、哪个账户」，补收款号与户号（同层 ``ar_`` 表，不跨层）
            payment_ids = [row.payment_id for row in rows]
            account_ids = [row.account_id for row in rows]
            payment_nos, account_nos = {}, {}
            if payment_ids:
                payment_nos = {
                    str(p.id): p.payment_no
                    for p in (
                        await session.exec(
                            select(ArPayment.payment_no, ArPayment.id).where(
                                ArPayment.id.in_(payment_ids)
                            )
                        )
                    ).all()
                }
            if account_ids:
                account_nos = {
                    str(a.id): a.account_no
                    for a in (
                        await session.exec(
                            select(ArAccount.account_no, ArAccount.id).where(
                                ArAccount.id.in_(account_ids)
                            )
                        )
                    ).all()
                }
            for item in items:
                item["payment_no"] = payment_nos.get(item["payment_id"])
                item["account_no"] = account_nos.get(item["account_id"])
            return {
                "items": items, "total": total,
                "page": params.page, "page_size": params.page_size,
            }

    async def refund_complete(self, refund_id: UUID, user):
        async with get_session_context() as session, session.begin():
            row = await repository.authorized_refund(session, refund_id, user, PERM_REFUND_WRITE)
            if row is None:
                raise AppException("退费单不存在", 404)
            ensure_org_access(user, row.org_id, PERM_REFUND_WRITE)
            row = await self.complete_refund(session, refund_id, current_user=user)
            payload = refund_item(row)
        return payload

    async def refund_void(self, refund_id: UUID, user):
        async with get_session_context() as session, session.begin():
            row = await repository.authorized_refund(session, refund_id, user, PERM_REFUND_WRITE)
            if row is None:
                raise AppException("退费单不存在", 404)
            ensure_org_access(user, row.org_id, PERM_REFUND_WRITE)
            row = await self.void_refund(session, refund_id, current_user=user)
            payload = refund_item(row)
        return payload

    # ── 统计 ──

    async def bill_status_summary(self, user, params=None):
        async with get_session_context() as session:
            return await repository.bill_status_summary(session, user, params)

    async def summary(self, user, params=None):
        async with get_session_context() as session:
            data = await repository.receivable_summary(session, user, params)
            return {key: (money(value) if isinstance(value, Decimal) else value) for key, value in data.items()}

    async def account_status_summary(self, user):
        async with get_session_context() as session:
            return await repository.account_status_summary(session, user)


service = ArService()

__all__ = ["ArService", "service"]
