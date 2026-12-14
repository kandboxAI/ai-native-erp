"""应收与计费（``ar``，L2）数据访问层：只在本层写 SQL/ORM，service 不拼查询。

分层边界（erp-layered-architecture）：
- 本层可以引用 L1（``md_party``、``sys_*``）与 L2 自身（``ar_*``）；
- **不得引用 L3 行业表**（``edu_*`` 等）。按学生、班级、专业的报表属 L3，由教育模块自己的
  repository 通过 join 本层表实现（见 ar-billing-design §2.1）。
- 金额累计列（``paid_amount``、``adjusted_amount``、``balance_amount``、``unallocated_amount``）
  由 service 在事务内维护，本层只提供“汇总查询”与“写入”两类方法，不做业务判断。
"""

from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import func, or_
from sqlmodel import select

from app.auth.scope_filters import scoped_conditions
from app.modules.masterdata.models import MdParty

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

ZERO = Decimal("0")

PERM_ACCOUNT = "ar_account:list"
PERM_FEE_ITEM = "ar_fee_item:list"
PERM_FEE_STANDARD = "ar_fee_standard:list"
PERM_CHARGE = "ar_charge:list"
PERM_BILL = "ar_bill:list"
PERM_PAYMENT = "ar_payment:list"
PERM_REFUND = "ar_refund:list"


class ArRepository:
    # ─────────────────────────── 通用 ───────────────────────────

    async def add(self, session, row):
        session.add(row)
        await session.flush()
        return row

    async def add_all(self, session, rows):
        session.add_all(rows)
        await session.flush()
        return rows

    async def save(self, session, row):
        session.add(row)
        await session.flush()
        return row

    @staticmethod
    async def _count(session, query) -> int:
        return int((await session.exec(select(func.count()).select_from(query.subquery()))).one())

    @staticmethod
    def _page(query, params, order_by):
        return query.order_by(*order_by).offset((params.page - 1) * params.page_size).limit(params.page_size)

    # ─────────────────────── 收费账户 ar_account ───────────────────────

    async def account(self, session, account_id: UUID, *, lock: bool = False):
        query = select(ArAccount).where(ArAccount.id == account_id, ArAccount.deleted_at.is_(None))
        return (await session.exec(query.with_for_update() if lock else query)).first()

    async def account_scoped(self, session, account_id: UUID, user, permission: str = PERM_ACCOUNT, *, lock: bool = False):
        conditions = [ArAccount.id == account_id, *scoped_conditions(ArAccount, user, permission)]
        query = select(ArAccount).where(*conditions)
        return (await session.exec(query.with_for_update() if lock else query)).first()

    async def account_by_no(self, session, org_id: UUID, account_no: str):
        return (
            await session.exec(
                select(ArAccount).where(
                    ArAccount.org_id == org_id,
                    ArAccount.account_no == account_no,
                    ArAccount.deleted_at.is_(None),
                )
            )
        ).first()

    async def account_with_party(self, session, account_id: UUID, user, permission: str = PERM_ACCOUNT):
        conditions = [ArAccount.id == account_id, *scoped_conditions(ArAccount, user, permission)]
        return (
            await session.exec(
                select(ArAccount, MdParty, MdParty)
                .join(MdParty, MdParty.id == ArAccount.party_id, isouter=True)
                .where(*conditions)
            )
        ).first()

    async def accounts(self, session, params, user):
        conditions = list(scoped_conditions(ArAccount, user, PERM_ACCOUNT))
        if params.status_code:
            conditions.append(ArAccount.status_code == params.status_code)
        elif not params.include_closed:
            conditions.append(ArAccount.status_code != "closed")
        if params.account_type_code:
            conditions.append(ArAccount.account_type_code == params.account_type_code)
        if params.party_id:
            conditions.append(ArAccount.party_id == params.party_id)
        if params.keyword:
            word = f"%{params.keyword.strip()}%"
            conditions.append(or_(ArAccount.account_no.ilike(word), ArAccount.account_name.ilike(word)))
        query = select(ArAccount).where(*conditions)
        total = await self._count(session, query)
        rows = (await session.exec(self._page(query, params, (ArAccount.created_at.desc(),)))).all()
        return list(rows), total

    async def accounts_of_party(self, session, party_id: UUID):
        return list(
            (
                await session.exec(
                    select(ArAccount).where(
                        ArAccount.party_id == party_id,
                        ArAccount.deleted_at.is_(None),
                        ArAccount.status_code != "closed",
                    )
                )
            ).all()
        )

    async def accounts_by_ids(self, session, account_ids: list[UUID], *, lock: bool = False):
        """批量取账户（供批量计费/出账时一次性校验，避免 N+1）。"""
        if not account_ids:
            return []
        query = select(ArAccount).where(ArAccount.id.in_(account_ids), ArAccount.deleted_at.is_(None))
        return list((await session.exec(query.with_for_update() if lock else query)).all())

    async def account_options(self, session, user, *, keyword: str | None = None, limit: int = 200):
        conditions = list(scoped_conditions(ArAccount, user, PERM_ACCOUNT))
        conditions.append(ArAccount.status_code == "active")
        if keyword:
            word = f"%{keyword.strip()}%"
            conditions.append(or_(ArAccount.account_no.ilike(word), ArAccount.account_name.ilike(word)))
        return list(
            (
                await session.exec(select(ArAccount).where(*conditions).order_by(ArAccount.account_no).limit(limit))
            ).all()
        )

    # ─────────────────────── 收费项目 ar_fee_item ───────────────────────

    async def fee_item(self, session, fee_item_id: UUID, *, lock: bool = False):
        query = select(ArFeeItem).where(ArFeeItem.id == fee_item_id, ArFeeItem.deleted_at.is_(None))
        return (await session.exec(query.with_for_update() if lock else query)).first()

    async def fee_item_by_no(self, session, item_no: str):
        return (
            await session.exec(
                select(ArFeeItem).where(ArFeeItem.item_no == item_no, ArFeeItem.deleted_at.is_(None))
            )
        ).first()

    async def fee_items(self, session, params, user):
        conditions = list(scoped_conditions(ArFeeItem, user, PERM_FEE_ITEM))
        if params.item_type_code:
            conditions.append(ArFeeItem.item_type_code == params.item_type_code)
        if params.is_active is not None:
            conditions.append(ArFeeItem.is_active.is_(params.is_active))
        if params.keyword:
            word = f"%{params.keyword.strip()}%"
            conditions.append(or_(ArFeeItem.item_no.ilike(word), ArFeeItem.item_name.ilike(word)))
        query = select(ArFeeItem).where(*conditions)
        total = await self._count(session, query)
        rows = (await session.exec(self._page(query, params, (ArFeeItem.item_no,)))).all()
        return list(rows), total

    async def active_fee_items(self, session, user):
        conditions = list(scoped_conditions(ArFeeItem, user, PERM_FEE_ITEM))
        conditions.append(ArFeeItem.is_active.is_(True))
        return list((await session.exec(select(ArFeeItem).where(*conditions).order_by(ArFeeItem.item_no))).all())

    async def fee_items_by_ids(self, session, fee_item_ids: list[UUID]):
        """批量取收费项目（供批量计费校验）。"""
        if not fee_item_ids:
            return []
        return list(
            (
                await session.exec(
                    select(ArFeeItem).where(
                        ArFeeItem.id.in_(fee_item_ids), ArFeeItem.deleted_at.is_(None)
                    )
                )
            ).all()
        )

    # ─────────────────────── 收费标准 ar_fee_standard ───────────────────────

    async def fee_standard(self, session, fee_standard_id: UUID, *, lock: bool = False):
        query = select(ArFeeStandard).where(
            ArFeeStandard.id == fee_standard_id, ArFeeStandard.deleted_at.is_(None)
        )
        return (await session.exec(query.with_for_update() if lock else query)).first()

    async def fee_standard_has_transactions(self, session, ident):
        for model in (ArCharge, ArBillLine):
            if (await session.exec(select(model.id).where(model.fee_standard_id == ident).limit(1))).first() is not None:
                return True
        return False

    async def fee_standards(self, session, params, user):
        conditions = list(scoped_conditions(ArFeeStandard, user, PERM_FEE_STANDARD))
        if params.fee_item_id:
            conditions.append(ArFeeStandard.fee_item_id == params.fee_item_id)
        if params.billing_cycle_code:
            conditions.append(ArFeeStandard.billing_cycle_code == params.billing_cycle_code)
        if params.valid_on:
            conditions.append(ArFeeStandard.valid_from <= params.valid_on)
            conditions.append(
                or_(ArFeeStandard.valid_to.is_(None), ArFeeStandard.valid_to > params.valid_on)
            )
        if params.keyword:
            conditions.append(ArFeeStandard.standard_name.ilike(f"%{params.keyword.strip()}%"))
        query = select(ArFeeStandard).where(*conditions)
        total = await self._count(session, query)
        rows = (await session.exec(self._page(query, params, (ArFeeStandard.valid_from.desc(),)))).all()
        return list(rows), total

    async def effective_standard(self, session, fee_item_id: UUID, on_date: date):
        """取该项目在指定日期生效的标准（有效期不重叠由 L3 保证；这里取最新生效的一条）。"""
        return (
            await session.exec(
                select(ArFeeStandard)
                .where(
                    ArFeeStandard.fee_item_id == fee_item_id,
                    ArFeeStandard.deleted_at.is_(None),
                    ArFeeStandard.valid_from <= on_date,
                    or_(ArFeeStandard.valid_to.is_(None), ArFeeStandard.valid_to > on_date),
                )
                .order_by(ArFeeStandard.valid_from.desc())
                .limit(1)
            )
        ).first()

    async def standards_of_item(self, session, fee_item_id: UUID):
        return list(
            (
                await session.exec(
                    select(ArFeeStandard).where(
                        ArFeeStandard.fee_item_id == fee_item_id,
                        ArFeeStandard.deleted_at.is_(None),
                    )
                )
            ).all()
        )

    # ─────────────────────── 计费明细 ar_charge ───────────────────────

    async def charge(self, session, charge_id: UUID, *, lock: bool = False):
        query = select(ArCharge).where(ArCharge.id == charge_id)
        return (await session.exec(query.with_for_update() if lock else query)).first()

    async def charge_by_source(
        self,
        session,
        *,
        source_type_code: str,
        source_id: UUID | None,
        source_line_id: UUID | None,
        fee_item_id: UUID,
    ):
        """按来源做幂等查询；对应唯一索引 uk_ar_charge_source（排除已取消）。"""
        conditions = [
            ArCharge.source_type_code == source_type_code,
            ArCharge.fee_item_id == fee_item_id,
            ArCharge.status_code != "cancelled",
            ArCharge.source_id.is_(None) if source_id is None else ArCharge.source_id == source_id,
            ArCharge.source_line_id.is_(None) if source_line_id is None else ArCharge.source_line_id == source_line_id,
        ]
        return (await session.exec(select(ArCharge).where(*conditions))).first()

    async def pending_charges(
        self,
        session,
        *,
        charge_ids: list[UUID] | None = None,
        account_ids: list[UUID] | None = None,
        lock: bool = False,
    ):
        conditions = [ArCharge.status_code == "pending"]
        if charge_ids:
            conditions.append(ArCharge.id.in_(charge_ids))
        if account_ids:
            conditions.append(ArCharge.account_id.in_(account_ids))
        query = select(ArCharge).where(*conditions).order_by(ArCharge.charge_date, ArCharge.created_at)
        return list((await session.exec(query.with_for_update() if lock else query)).all())

    async def charges_by_bill(self, session, bill_id: UUID, *, lock: bool = False):
        """账单下的计费明细（作废账单时退回待出账）。"""
        query = (
            select(ArCharge)
            .join(ArBillLine, ArBillLine.id == ArCharge.bill_line_id)
            .where(ArBillLine.bill_id == bill_id)
        )
        return list((await session.exec(query.with_for_update() if lock else query)).all())

    async def charges(self, session, params, user):
        conditions = list(scoped_conditions(ArCharge, user, PERM_CHARGE))
        if params.account_id:
            conditions.append(ArCharge.account_id == params.account_id)
        if params.fee_item_id:
            conditions.append(ArCharge.fee_item_id == params.fee_item_id)
        if params.status_code:
            conditions.append(ArCharge.status_code == params.status_code)
        if params.source_type_code:
            conditions.append(ArCharge.source_type_code == params.source_type_code)
        if params.source_id:
            conditions.append(ArCharge.source_id == params.source_id)
        if params.charge_date_start:
            conditions.append(ArCharge.charge_date >= params.charge_date_start)
        if params.charge_date_end:
            conditions.append(ArCharge.charge_date <= params.charge_date_end)
        query = select(ArCharge).where(*conditions)
        total = await self._count(session, query)
        rows = (await session.exec(self._page(query, params, (ArCharge.charge_date.desc(),)))).all()
        return list(rows), total

    # ─────────────────────── 账单 ar_bill ───────────────────────

    async def bill(self, session, bill_id: UUID, *, lock: bool = False):
        query = select(ArBill).where(ArBill.id == bill_id)
        return (await session.exec(query.with_for_update().execution_options(populate_existing=True) if lock else query)).first()

    async def bill_scoped(self, session, bill_id: UUID, user, permission: str = PERM_BILL, *, lock: bool = False):
        query = select(ArBill).where(ArBill.id == bill_id, *scoped_conditions(ArBill, user, permission))
        return (await session.exec(query.with_for_update() if lock else query)).first()

    async def bill_by_no(self, session, bill_no: str):
        return (await session.exec(select(ArBill).where(ArBill.bill_no == bill_no))).first()

    async def bills(self, session, params, user):
        conditions = list(scoped_conditions(ArBill, user, PERM_BILL))
        if params.account_id:
            conditions.append(ArBill.account_id == params.account_id)
        if params.party_id:
            conditions.append(ArBill.party_id == params.party_id)
        if params.status_code:
            conditions.append(ArBill.status_code == params.status_code)
        if params.period_start:
            conditions.append(or_(ArBill.period_end.is_(None), ArBill.period_end > params.period_start))
        if params.period_end:
            conditions.append(or_(ArBill.period_start.is_(None), ArBill.period_start < params.period_end))
        if params.bill_date_start:
            conditions.append(ArBill.bill_date >= params.bill_date_start)
        if params.bill_date_end:
            conditions.append(ArBill.bill_date <= params.bill_date_end)
        if params.only_arrears:
            conditions.append(ArBill.balance_amount > ZERO)
            conditions.append(ArBill.status_code.not_in(("draft", "voided")))
        if params.keyword:
            conditions.append(ArBill.bill_no.ilike(f"%{params.keyword.strip()}%"))
        query = select(ArBill).where(*conditions)
        total = await self._count(session, query)
        rows = (await session.exec(self._page(query, params, (ArBill.bill_date.desc(), ArBill.bill_no.desc())))).all()
        return list(rows), total

    async def bills_of_account(self, session, account_id: UUID):
        return list(
            (
                await session.exec(
                    select(ArBill).where(ArBill.account_id == account_id).order_by(ArBill.bill_date.desc())
                )
            ).all()
        )

    async def open_bills_of_account(self, session, account_id: UUID, *, lock: bool = False):
        """账户下未结清、可用于自动分配的账单。"""
        query = (
            select(ArBill)
            .where(
                ArBill.account_id == account_id,
                ArBill.balance_amount > ZERO,
                ArBill.status_code.in_(("unpaid", "partially_paid")),
            )
            .order_by(ArBill.due_date, ArBill.bill_date)
        )
        return list((await session.exec(query.with_for_update() if lock else query)).all())

    # ─────────────────────── 账单明细 ar_bill_line ───────────────────────

    async def bill_withdrawal_blockers(self, session, bill_ids):
        """任何历史资金关联都阻止整批撤回，包含已冲回、在途和已作废退款。"""
        ids = select(ArBillLine.id).where(ArBillLine.bill_id.in_(bill_ids))
        paid = select(ArBillLine.bill_id).join(ArPaymentAllocation, ArPaymentAllocation.bill_line_id == ArBillLine.id).where(ArBillLine.id.in_(ids))
        refunded = select(ArBillLine.bill_id).join(ArRefund, ArRefund.bill_line_id == ArBillLine.id).where(ArBillLine.id.in_(ids))
        result = {ident: "已有收款、预收抵扣或退款历史，请通过单笔减免/退费处理" for ident in
            set((await session.exec(paid)).all()) | set((await session.exec(refunded)).all())}
        pending = select(ArBillLine.bill_id).join(ArAdjustment, ArAdjustment.bill_line_id == ArBillLine.id).where(
            ArBillLine.id.in_(ids), ArAdjustment.status_code == "pending_approval")
        for ident in (await session.exec(pending)).all():
            result.setdefault(ident, "存在待审批的金额调整，请先处理该调整")
        return result

    async def withdrawal_charges(self, session, bill_id):
        return list((await session.exec(select(ArCharge).join(ArBillLine, ArBillLine.charge_id == ArCharge.id)
            .where(ArBillLine.bill_id == bill_id).with_for_update(of=ArCharge))).all())

    async def withdrawal_bills(self, session, bill_ids, user):
        return list((await session.exec(select(ArBill).where(ArBill.id.in_(bill_ids),
            *scoped_conditions(ArBill, user, "ar_bill:manage")).order_by(ArBill.id))).all())

    async def bill_lines(self, session, bill_id: UUID):
        return list(
            (
                await session.exec(
                    select(ArBillLine).where(ArBillLine.bill_id == bill_id).order_by(ArBillLine.line_no)
                )
            ).all()
        )

    async def bill_lines_with_item(self, session, bill_id: UUID):
        return list(
            (
                await session.exec(
                    select(ArBillLine, ArFeeItem)
                    .join(ArFeeItem, ArFeeItem.id == ArBillLine.fee_item_id, isouter=True)
                    .where(ArBillLine.bill_id == bill_id)
                    .order_by(ArBillLine.line_no)
                )
            ).all()
        )

    async def bill_line(self, session, bill_line_id: UUID, *, lock: bool = False):
        query = select(ArBillLine).where(ArBillLine.id == bill_line_id)
        return (await session.exec(query.with_for_update() if lock else query)).first()

    async def bill_line_with_bill(self, session, bill_line_id: UUID, *, lock: bool = False):
        query = (
            select(ArBillLine, ArBill)
            .join(ArBill, ArBill.id == ArBillLine.bill_id)
            .where(ArBillLine.id == bill_line_id)
        )
        return (await session.exec(query.with_for_update() if lock else query)).first()

    async def bill_lines_of_account(self, session, account_id: UUID):
        """账户下全部账单明细（用于自动分配时按明细粒度核销）。"""
        return list(
            (
                await session.exec(
                    select(ArBillLine, ArBill)
                    .join(ArBill, ArBill.id == ArBillLine.bill_id)
                    .where(ArBill.account_id == account_id, ArBill.status_code.in_(("unpaid", "partially_paid")))
                    .order_by(ArBill.due_date, ArBill.bill_date, ArBillLine.line_no)
                )
            ).all()
        )

    async def allocatable_lines_of_account(self, session, account_id: UUID):
        """账户下未结清的账单明细（含账单与收费项目），供**登记后手工核销**选择。

        与 `bill_lines_of_account` 的区别：多带一个收费项目（`ar_fee_item`），
        前端核销弹窗要显示「核到哪个收费项目上」。
        """
        return list(
            (
                await session.exec(
                    select(ArBillLine, ArBill, ArFeeItem)
                    .join(ArBill, ArBill.id == ArBillLine.bill_id)
                    .join(ArFeeItem, ArFeeItem.id == ArBillLine.fee_item_id, isouter=True)
                    .where(ArBill.account_id == account_id, ArBill.status_code.in_(("unpaid", "partially_paid")))
                    .order_by(ArBill.due_date, ArBill.bill_date, ArBillLine.line_no)
                )
            ).all()
        )

    # ─────────────────────── 账单调整 ar_adjustment ───────────────────────

    async def adjustment(self, session, adjustment_id: UUID, *, lock: bool = False):
        query = select(ArAdjustment).where(ArAdjustment.id == adjustment_id)
        return (await session.exec(query.with_for_update() if lock else query)).first()

    async def adjustments(self, session, params, user):
        conditions = list(scoped_conditions(ArAdjustment, user, PERM_BILL))
        if params.bill_line_id:
            conditions.append(ArAdjustment.bill_line_id == params.bill_line_id)
        if params.status_code:
            conditions.append(ArAdjustment.status_code == params.status_code)
        if params.adjustment_type_code:
            conditions.append(ArAdjustment.adjustment_type_code == params.adjustment_type_code)
        query = select(ArAdjustment).where(*conditions)
        total = await self._count(session, query)
        rows = (await session.exec(self._page(query, params, (ArAdjustment.created_at.desc(),)))).all()
        return list(rows), total

    async def adjustments_by_line(self, session, bill_line_id: UUID):
        return list(
            (
                await session.exec(
                    select(ArAdjustment)
                    .where(ArAdjustment.bill_line_id == bill_line_id)
                    .order_by(ArAdjustment.created_at)
                )
            ).all()
        )

    async def approved_adjustment_sum(self, session, bill_line_id: UUID) -> Decimal:
        total = (
            await session.exec(
                select(func.coalesce(func.sum(ArAdjustment.amount), 0)).where(
                    ArAdjustment.bill_line_id == bill_line_id,
                    ArAdjustment.status_code == "approved",
                )
            )
        ).one()
        return Decimal(total or 0)

    # ─────────────────────── 收款 ar_payment ───────────────────────

    async def payment(self, session, payment_id: UUID, *, lock: bool = False):
        query = select(ArPayment).where(ArPayment.id == payment_id)
        return (await session.exec(query.with_for_update() if lock else query)).first()

    async def payment_by_trade_no(self, session, channel_trade_no: str):
        return (
            await session.exec(select(ArPayment).where(ArPayment.channel_trade_no == channel_trade_no))
        ).first()

    async def payments(self, session, params, user):
        conditions = list(scoped_conditions(ArPayment, user, PERM_PAYMENT))
        if params.account_id:
            conditions.append(ArPayment.account_id == params.account_id)
        if params.payer_party_id:
            conditions.append(ArPayment.payer_party_id == params.payer_party_id)
        if params.status_code:
            conditions.append(ArPayment.status_code == params.status_code)
        if params.pay_method_code:
            conditions.append(ArPayment.pay_method_code == params.pay_method_code)
        if params.paid_at_start:
            conditions.append(ArPayment.paid_at >= params.paid_at_start)
        if params.paid_at_end:
            conditions.append(ArPayment.paid_at <= params.paid_at_end)
        if params.only_unallocated:
            conditions.append(ArPayment.unallocated_amount > ZERO)
        if params.keyword:
            word = f"%{params.keyword.strip()}%"
            conditions.append(or_(ArPayment.payment_no.ilike(word), ArPayment.channel_trade_no.ilike(word)))
        query = select(ArPayment).where(*conditions)
        total = await self._count(session, query)
        rows = (await session.exec(self._page(query, params, (ArPayment.paid_at.desc(),)))).all()
        return list(rows), total

    async def payments_of_account(self, session, account_id: UUID):
        return list(
            (
                await session.exec(
                    select(ArPayment).where(ArPayment.account_id == account_id).order_by(ArPayment.paid_at.desc())
                )
            ).all()
        )

    async def prepaid_payments_of_account(self, session, account_id: UUID, *, lock: bool = False):
        """账户下还有预收余额的收款；出账时按到账时间先进先出抵扣（ar-billing-design §5.4）。"""
        query = (
            select(ArPayment)
            .where(
                ArPayment.account_id == account_id,
                ArPayment.status_code == "succeeded",
                ArPayment.unallocated_amount > ZERO,
            )
            .order_by(ArPayment.paid_at, ArPayment.id)
        )
        return list((await session.exec(query.with_for_update() if lock else query)).all())

    # ─────────────────── 收款分配 ar_payment_allocation ───────────────────

    async def allocation(self, session, allocation_id: UUID, *, lock: bool = False):
        query = select(ArPaymentAllocation).where(ArPaymentAllocation.id == allocation_id)
        return (await session.exec(query.with_for_update() if lock else query)).first()

    async def allocations_by_payment(self, session, payment_id: UUID, *, active_only: bool = False):
        conditions = [ArPaymentAllocation.payment_id == payment_id]
        if active_only:
            conditions.append(ArPaymentAllocation.reversed_at.is_(None))
        return list(
            (
                await session.exec(
                    select(ArPaymentAllocation).where(*conditions).order_by(ArPaymentAllocation.created_at)
                )
            ).all()
        )

    async def allocated_bill_details(self, session, payment_id, account_id, org_id):
        """已授权收款的分配记录对应账单信息，包含已结清账单及已撤销分配。"""
        return list((await session.exec(
            select(ArBillLine.id, ArBill.bill_no, ArFeeItem.item_name, ArBill.period_label)
            .join(ArBill, ArBill.id == ArBillLine.bill_id)
            .join(ArPaymentAllocation, ArPaymentAllocation.bill_line_id == ArBillLine.id)
            .join(ArFeeItem, ArFeeItem.id == ArBillLine.fee_item_id, isouter=True)
            .where(ArPaymentAllocation.payment_id == payment_id, ArBill.account_id == account_id,
                   ArBill.org_id == org_id)
        )).all())

    async def allocations_by_line(self, session, bill_line_id: UUID, *, active_only: bool = False):
        conditions = [ArPaymentAllocation.bill_line_id == bill_line_id]
        if active_only:
            conditions.append(ArPaymentAllocation.reversed_at.is_(None))
        return list(
            (
                await session.exec(
                    select(ArPaymentAllocation).where(*conditions).order_by(ArPaymentAllocation.created_at)
                )
            ).all()
        )

    async def allocated_sum(self, session, bill_line_id: UUID) -> Decimal:
        """未冲回的分配金额之和。"""
        total = (
            await session.exec(
                select(func.coalesce(func.sum(ArPaymentAllocation.amount), 0)).where(
                    ArPaymentAllocation.bill_line_id == bill_line_id,
                    ArPaymentAllocation.reversed_at.is_(None),
                )
            )
        ).one()
        return Decimal(total or 0)

    async def allocated_sum_by_payment(self, session, payment_id: UUID) -> Decimal:
        total = (
            await session.exec(
                select(func.coalesce(func.sum(ArPaymentAllocation.amount), 0)).where(
                    ArPaymentAllocation.payment_id == payment_id,
                    ArPaymentAllocation.reversed_at.is_(None),
                )
            )
        ).one()
        return Decimal(total or 0)

    # ─────────────────────── 退费 ar_refund ───────────────────────

    async def refund_sources(self, session, account_id, org_id):
        """已获授权账户的退款来源契约；不读取行业数据，不返回支付凭据。"""
        payments = (await session.exec(select(ArPayment).where(
            ArPayment.account_id == account_id, ArPayment.org_id == org_id,
            ArPayment.status_code == "succeeded",
        ).order_by(ArPayment.id))).all()
        allocations = (await session.exec(select(ArPaymentAllocation, ArBillLine, ArBill, ArFeeItem)
            .join(ArBillLine, ArBillLine.id == ArPaymentAllocation.bill_line_id)
            .join(ArBill, ArBill.id == ArBillLine.bill_id)
            .join(ArFeeItem, ArFeeItem.id == ArBillLine.fee_item_id)
            .where(ArPaymentAllocation.payment_id.in_([p.id for p in payments]),
                   ArPaymentAllocation.org_id == org_id, ArPaymentAllocation.reversed_at.is_(None),
                   ArBill.account_id == account_id, ArBill.org_id == org_id,
                   ArBillLine.org_id == org_id, ArFeeItem.org_id == org_id,
                   ArBill.status_code.not_in(["draft", "voided"]),
                   ArFeeItem.deleted_at.is_(None), ArFeeItem.is_refundable.is_(True)))).all()
        refunds = (await session.exec(select(ArRefund).where(
            ArRefund.account_id == account_id, ArRefund.org_id == org_id,
            ArRefund.status_code.in_(["pending_approval", "approved", "refunded"]),
        ))).all()
        return payments, allocations, refunds

    async def authorized_payment(self, session, payment_id, user, permission):
        return (await session.exec(select(ArPayment).where(ArPayment.id == payment_id,
            *scoped_conditions(ArPayment, user, permission)))).first()

    async def authorized_refund(self, session, refund_id, user, permission):
        return (await session.exec(select(ArRefund).where(ArRefund.id == refund_id,
            *scoped_conditions(ArRefund, user, permission)))).first()

    async def authorized_bill_line(self, session, line_id, user, permission):
        return (await session.exec(select(ArBillLine).join(ArBill, ArBill.id == ArBillLine.bill_id).where(
            ArBillLine.id == line_id, ArBillLine.org_id == ArBill.org_id,
            ArBill.status_code.not_in(("draft", "voided")), *scoped_conditions(ArBill, user, permission)))).first()

    async def refund(self, session, refund_id: UUID, *, lock: bool = False):
        query = select(ArRefund).where(ArRefund.id == refund_id)
        return (await session.exec(query.with_for_update() if lock else query)).first()

    async def refunds(self, session, params, user):
        conditions = list(scoped_conditions(ArRefund, user, PERM_REFUND))
        if params.account_id:
            conditions.append(ArRefund.account_id == params.account_id)
        if params.payment_id:
            conditions.append(ArRefund.payment_id == params.payment_id)
        if params.status_code:
            conditions.append(ArRefund.status_code == params.status_code)
        if params.refunded_at_start:
            conditions.append(ArRefund.refunded_at >= params.refunded_at_start)
        if params.refunded_at_end:
            conditions.append(ArRefund.refunded_at <= params.refunded_at_end)
        if getattr(params, "keyword", None):
            word = f"%{params.keyword.strip()}%"
            conditions.append(or_(ArRefund.refund_no.ilike(word), ArRefund.reason.ilike(word)))
        query = select(ArRefund).where(*conditions)
        total = await self._count(session, query)
        rows = (await session.exec(self._page(query, params, (ArRefund.created_at.desc(),)))).all()
        return list(rows), total

    async def refunds_by_line(self, session, bill_line_id: UUID):
        return list(
            (await session.exec(select(ArRefund).where(ArRefund.bill_line_id == bill_line_id))).all()
        )

    async def completed_refund_sum_by_line(self, session, bill_line_id: UUID) -> Decimal:
        total = (
            await session.exec(
                select(func.coalesce(func.sum(ArRefund.amount), 0)).where(
                    ArRefund.bill_line_id == bill_line_id,
                    ArRefund.status_code == "refunded",
                )
            )
        ).one()
        return Decimal(total or 0)

    async def completed_refund_sum_by_payment(self, session, payment_id: UUID) -> Decimal:
        total = (
            await session.exec(
                select(func.coalesce(func.sum(ArRefund.amount), 0)).where(
                    ArRefund.payment_id == payment_id,
                    ArRefund.status_code == "refunded",
                )
            )
        ).one()
        return Decimal(total or 0)

    async def completed_refund_sum_by_bill(self, session, bill_id: UUID) -> Decimal:
        """整张账单已完成的退费之和（用于推导 refunded 状态）。"""
        total = (
            await session.exec(
                select(func.coalesce(func.sum(ArRefund.amount), 0))
                .select_from(ArRefund)
                .join(ArBillLine, ArBillLine.id == ArRefund.bill_line_id)
                .where(
                    ArBillLine.bill_id == bill_id,
                    ArRefund.status_code == "refunded",
                )
            )
        ).one()
        return Decimal(total or 0)

    async def unallocated_refund_sum_by_payment(self, session, payment_id: UUID) -> Decimal:
        """从预收（未分配）部分退回的退款之和；bill_line_id 为空表示不针对明细。"""
        total = (
            await session.exec(
                select(func.coalesce(func.sum(ArRefund.amount), 0)).where(
                    ArRefund.payment_id == payment_id,
                    ArRefund.status_code == "refunded",
                    ArRefund.bill_line_id.is_(None),
                )
            )
        ).one()
        return Decimal(total or 0)

    # ─────────────────────── L2 统计 ───────────────────────

    async def bill_status_summary(self, session, user, query_params=None) -> dict[str, int]:
        """按账单状态计数；不含行业维度。"""
        conditions = list(scoped_conditions(ArBill, user, PERM_BILL))
        if query_params is not None:
            if query_params.period_start:
                conditions.append(or_(ArBill.period_end.is_(None), ArBill.period_end > query_params.period_start))
            if query_params.period_end:
                conditions.append(or_(ArBill.period_start.is_(None), ArBill.period_start < query_params.period_end))
        rows = (
            await session.exec(
                select(ArBill.status_code, func.count()).where(*conditions).group_by(ArBill.status_code)
            )
        ).all()
        result = {code: 0 for code in ("draft", "unpaid", "partially_paid", "paid", "waived", "refunded", "voided")}
        result["total"] = 0
        for code, count in rows:
            # 字典 ar_bill_status 为全局字典，取值固定；仍用 get 兜住历史脏数据
            result[code] = result.get(code, 0) + int(count)
            result["total"] += int(count)
        return result

    async def receivable_summary(self, session, user, query_params=None) -> dict[str, Decimal | int]:
        """应收/调整/实收/余额汇总（R-FEE-05：按账单计费周期过滤）。"""
        conditions = list(scoped_conditions(ArBill, user, PERM_BILL))
        conditions.append(ArBill.status_code != "draft")
        if query_params is not None:
            if getattr(query_params, "period_start", None):
                conditions.append(or_(ArBill.period_end.is_(None), ArBill.period_end > query_params.period_start))
            if getattr(query_params, "period_end", None):
                conditions.append(or_(ArBill.period_start.is_(None), ArBill.period_start < query_params.period_end))
            if getattr(query_params, "currency_code", None):
                conditions.append(ArBill.currency_code == query_params.currency_code)
        row = (
            await session.exec(
                select(
                    func.count(),
                    func.coalesce(func.sum(ArBill.total_amount), 0),
                    func.coalesce(func.sum(ArBill.adjusted_amount), 0),
                    func.coalesce(func.sum(ArBill.paid_amount), 0),
                    func.coalesce(func.sum(ArBill.balance_amount), 0),
                ).where(*conditions)
            )
        ).one()
        unallocated = (
            await session.exec(
                select(func.coalesce(func.sum(ArPayment.unallocated_amount), 0)).where(
                    *scoped_conditions(ArPayment, user, PERM_PAYMENT)
                )
            )
        ).one()
        return {
            "bill_count": int(row[0] or 0),
            "total_amount": Decimal(row[1] or 0),
            "adjusted_amount": Decimal(row[2] or 0),
            "paid_amount": Decimal(row[3] or 0),
            "balance_amount": Decimal(row[4] or 0),
            "unallocated_amount": Decimal(unallocated or 0),
        }

    async def account_status_summary(self, session, user) -> dict[str, int]:
        rows = (
            await session.exec(
                select(ArAccount.status_code, func.count())
                .where(*scoped_conditions(ArAccount, user, PERM_ACCOUNT))
                .group_by(ArAccount.status_code)
            )
        ).all()
        result = {code: 0 for code in ("active", "suspended", "closed")}
        result["total"] = 0
        for code, count in rows:
            result[code] = result.get(code, 0) + int(count)
            result["total"] += int(count)
        return result


repository = ArRepository()

__all__ = ["ArRepository", "repository"]
