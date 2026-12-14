"""历史招生AR学费单兼容；新申请不再调用，入学准入改用独立台账核验。

新建申请时按「启用收费项目 + 报名日有效标准 + 教育适用范围」匹配默认缴费包；
前端可勾选子集后出账。押金不进入学账单；走读默认不含住宿费。
学费类明细可扣「申请减免」。意向学期写入账单周期与 flex_form.term_id。

财务核销到该账单后，回写申请的缴费登记和缴费日期。
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from uuid import UUID

from sqlmodel import select, or_

from app.core.exceptions import AppException
from app.framework.datetime_local import local_now, to_local_datetime
from app.framework.db.models import utc_now
from app.modules.ar.models import ArBillLine, ArFeeItem, ArFeeStandard, ArPayment, ArPaymentAllocation
from app.modules.ar.schemas import ChargeInput
from app.modules.ar.service import service as ar_service, watch_bill_status
from app.modules.education.fee_models import EduFeeStandardScope
from app.modules.education.fee_standard_scope import applicable_major_ids, major_in_scope
from app.modules.education.models import EduTerm

from .models import AdmApplication

SOURCE_TYPE = "edu_adm_application"
ACCOUNT_TYPE = "applicant"
_DAY_RESIDENCE = "day"
_ACCOMMODATION_TYPE = "accommodation"
_TUITION_TYPE = "tuition"


def _money(value) -> Decimal:
    return Decimal(str(value or 0)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _scope_specificity(scope: EduFeeStandardScope | None) -> int:
    """指定了专业的标准优先于「全部专业」。"""
    return 1 if applicable_major_ids(scope) is not None else 0


async def _pick_standard(
    session,
    fee_item_id: UUID,
    *,
    org_id: UUID,
    major_id: UUID,
    valid_on: date,
) -> ArFeeStandard | None:
    """按报名日取该项目适用标准：先有效期，再按专业匹配，优先更具体的范围。"""
    standards = list(
        (
            await session.exec(
                select(ArFeeStandard)
                .where(
                    ArFeeStandard.fee_item_id == fee_item_id,
                    ArFeeStandard.org_id == org_id,
                    ArFeeStandard.deleted_at.is_(None),
                    ArFeeStandard.billing_cycle_code != "month",
                    ArFeeStandard.valid_from <= valid_on,
                    or_(ArFeeStandard.valid_to.is_(None), ArFeeStandard.valid_to > valid_on),
                )
                .order_by(ArFeeStandard.valid_from.desc())
            )
        ).all()
    )
    if not standards:
        return None
    ranked: list[tuple[int, date, ArFeeStandard]] = []
    for standard in standards:
        scope = await session.get(EduFeeStandardScope, standard.id)
        if not major_in_scope(scope, major_id):
            continue
        ranked.append((_scope_specificity(scope), standard.valid_from, standard))
    if not ranked:
        return None
    ranked.sort(key=lambda row: (row[0], row[1]), reverse=True)
    return ranked[0][2]


async def match_admission_fee_package(
    session,
    *,
    org_id: UUID,
    major_id: UUID,
    cohort: int,
    residence_type_code: str | None,
    valid_on: date,
    requested_tuition_reduction: Decimal = Decimal("0.00"),
) -> list[dict]:
    """匹配入学默认缴费包（未勾选前的候选明细）。"""
    items = list(
        (
            await session.exec(
                select(ArFeeItem)
                .where(
                    ArFeeItem.org_id == org_id,
                    ArFeeItem.is_active.is_(True),
                    ArFeeItem.is_deposit.is_(False),
                    ArFeeItem.deleted_at.is_(None),
                )
                .order_by(ArFeeItem.item_no)
            )
        ).all()
    )
    reduction = _money(requested_tuition_reduction)
    package: list[dict] = []
    for item in items:
        if item.item_type_code == _ACCOMMODATION_TYPE and residence_type_code == _DAY_RESIDENCE:
            continue
        standard = await _pick_standard(
            session, item.id, org_id=org_id, major_id=major_id, valid_on=valid_on
        )
        if standard is None:
            continue
        standard_price = _money(standard.unit_price)
        unit_price = standard_price
        reduction_applied = _money(0)
        if item.item_type_code == _TUITION_TYPE and reduction > 0:
            if reduction > standard_price:
                raise AppException("申请减免不能超过当前学费标准")
            unit_price = _money(standard_price - reduction)
            reduction_applied = reduction
        package.append(
            {
                "fee_item_id": str(item.id),
                "fee_item_no": item.item_no,
                "fee_item_name": item.item_name,
                "item_type_code": item.item_type_code,
                "fee_standard_id": str(standard.id),
                "standard_name": standard.standard_name,
                "standard_unit_price": standard_price,
                "unit_price": unit_price,
                "reduction_applied": reduction_applied,
                "selected_by_default": True,
            }
        )
    return package


async def _admission_charge_inputs(
    session,
    application: AdmApplication,
    *,
    account_id: UUID,
    bill_date: date,
    selected_fee_item_ids: list[UUID] | None,
):
    """按勾选项目组装入学账单明细；未传勾选时用整包默认。"""
    package = await match_admission_fee_package(
        session,
        org_id=application.org_id,
        major_id=application.major_id,
        cohort=application.cohort,
        residence_type_code=application.residence_type_code,
        valid_on=bill_date,
        requested_tuition_reduction=application.requested_tuition_reduction,
    )
    if not package:
        raise AppException("报名日没有适用的入学收费标准，请先维护收费标准或适用范围")

    by_id = {UUID(row["fee_item_id"]): row for row in package}
    if selected_fee_item_ids is None:
        chosen_ids = list(by_id.keys())
    else:
        if not selected_fee_item_ids:
            raise AppException("请至少选择一个缴费项目")
        unknown = [ident for ident in selected_fee_item_ids if ident not in by_id]
        if unknown:
            raise AppException("所选缴费项目不在当前专业/届的默认缴费包中，请刷新后重选")
        # 保持与缴费包相同的项目顺序
        chosen_ids = [ident for ident in by_id if ident in set(selected_fee_item_ids)]

    return [
        ChargeInput(
            account_id=account_id,
            fee_item_id=item_id,
            fee_standard_id=UUID(row["fee_standard_id"]),
            description=f"招生申请 {application.application_no} {row['fee_item_name']}",
            quantity=Decimal("1"),
            unit_price=_money(row["unit_price"]),
            charge_date=bill_date,
            source_type_code=SOURCE_TYPE,
            source_id=application.id,
            source_line_id=item_id,
        )
        for item_id in chosen_ids
        for row in [by_id[item_id]]
    ]


async def issue_application_tuition(
    session,
    application,
    *,
    applicant_name: str,
    created_by,
    selected_fee_item_ids: list[UUID] | None = None,
):
    """为新申请生成一张入学学费单（可含多项收费），并记下账单。应收为 0 时直接记为已缴费。"""
    if application.term_id is None:
        raise AppException("请先选择意向学期")
    term = await session.get(EduTerm, application.term_id)
    if term is None or term.deleted_at is not None or term.org_id != application.org_id:
        raise AppException("意向学期不存在或不属于所选学校/校区", 404)

    bill_date = to_local_datetime(application.applied_at).date()
    account = await ar_service.ensure_account(
        session,
        org_id=application.org_id,
        party_id=application.party_id,
        account_type_code=ACCOUNT_TYPE,
        account_name=applicant_name,
        created_by=created_by,
    )
    charge_inputs = await _admission_charge_inputs(
        session,
        application,
        account_id=account.id,
        bill_date=bill_date,
        selected_fee_item_ids=selected_fee_item_ids,
    )
    charges = await ar_service.create_charges(
        session, org_id=application.org_id, created_by=created_by, items=charge_inputs
    )
    pending = [row for row in charges if row.status_code == "pending"]
    if not pending:
        return
    bills = await ar_service.issue_bills(
        session,
        org_id=application.org_id,
        bill_date=bill_date,
        charge_ids=[row.id for row in pending],
        period_start=term.start_date,
        period_end=term.end_date,
        period_label=term.term_name,
        created_by=created_by,
    )
    if not bills:
        return
    bill = bills[0]
    bill.flex_form = {
        **(bill.flex_form or {}),
        "term_id": str(term.id),
        "academic_year_id": str(term.academic_year_id),
        "source": SOURCE_TYPE,
    }
    session.add(bill)
    application.tuition_bill_id = bill.id
    session.add(application)
    await session.flush()
    await sync_application_payment(session, bill)


def _settled(bill) -> bool:
    """已收款缴清，或应收为 0。作废、草稿和仅做调整免除的账单不算缴费。"""
    if bill.status_code in ("voided", "draft"):
        return False
    if bill.status_code == "paid":
        return True
    return _money(bill.total_amount) == 0 and _money(bill.balance_amount) <= 0


async def sync_application_payment(session, bill) -> None:
    """账单缴清、冲回或作废后，回写关联招生申请。"""
    application = (
        await session.exec(select(AdmApplication).where(AdmApplication.tuition_bill_id == bill.id))
    ).first()
    if application is None:
        return
    if _settled(bill):
        paid_at = (
            await session.exec(
                select(ArPayment.paid_at)
                .join(ArPaymentAllocation, ArPaymentAllocation.payment_id == ArPayment.id)
                .join(ArBillLine, ArBillLine.id == ArPaymentAllocation.bill_line_id)
                .where(
                    ArBillLine.bill_id == bill.id,
                    ArPaymentAllocation.reversed_at.is_(None),
                    ArPayment.status_code == "succeeded",
                )
                .order_by(ArPayment.paid_at.desc())
            )
        ).first()
        application.is_payment_confirmed = True
        moment = paid_at[0] if isinstance(paid_at, tuple) else paid_at
        application.paid_on = (
            to_local_datetime(moment).date() if moment else bill.bill_date or local_now().date()
        )
    else:
        application.is_payment_confirmed = False
        application.paid_on = None
    application.updated_at = utc_now()
    session.add(application)


watch_bill_status(sync_application_payment)
