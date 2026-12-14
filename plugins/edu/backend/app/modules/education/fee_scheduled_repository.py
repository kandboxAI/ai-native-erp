"""定期欠费通知只读契约：本租户同组织教育账单与当日有效监护关系。"""
from sqlalchemy import func, or_
from sqlmodel import select
from app.framework.db.tenant import require_tenant_schema
from app.modules.ar.models import ArBill, ArBillLine, ArFeeItem
from app.modules.masterdata.models import MdPerson
from .fee_models import EduFeeBill
from .models import EduStudent, EduGuardian, EduStudentGuardian
from .scope import _open


async def lock_scan(session):
    return bool((await session.exec(select(func.pg_try_advisory_xact_lock(
        func.hashtext(require_tenant_schema()), func.hashtext('education.fee.scheduled_arrears'))))).one())


def arrears_query(day):
    remaining = ArBillLine.amount_snapshot - ArBillLine.adjusted_amount - ArBillLine.paid_amount
    # 历史生活费项目使用 other 类型，按明确项目名兼容，不将全部 other 都视作生活费。
    return select(EduStudent.org_id, EduStudent.id, MdPerson.full_name,
        ArFeeItem.item_name, func.sum(remaining)).select_from(ArBill).join(
        EduFeeBill, EduFeeBill.bill_id == ArBill.id).join(EduStudent, EduStudent.id == EduFeeBill.student_id).join(
        MdPerson, MdPerson.party_id == EduStudent.party_id).join(ArBillLine, ArBillLine.bill_id == ArBill.id).join(
        ArFeeItem, ArFeeItem.id == ArBillLine.fee_item_id).where(
        EduFeeBill.org_id == ArBill.org_id, EduStudent.org_id == ArBill.org_id,
        ArBillLine.org_id == ArBill.org_id, ArFeeItem.org_id == ArBill.org_id,
        EduStudent.deleted_at.is_(None), EduStudent.is_active.is_(True), MdPerson.deleted_at.is_(None),
        ArFeeItem.deleted_at.is_(None), ArBill.currency_code == 'CNY',
        ArBill.status_code.in_(['unpaid', 'partially_paid']), ArBill.balance_amount > 0, remaining > 0,
        ArBill.bill_date <= day,
        or_(ArBill.period_start.is_(None), ArBill.period_start <= day),
        or_(ArBillLine.service_start.is_(None), ArBillLine.service_start <= day),
        or_(ArFeeItem.item_type_code.in_(['tuition', 'living']), ArFeeItem.item_name.in_(['学费', '生活费'])),
    ).group_by(EduStudent.org_id, EduStudent.id, MdPerson.full_name, ArFeeItem.item_name).order_by(
        EduStudent.org_id, EduStudent.id, ArFeeItem.item_name)


async def arrears(session, day):
    return (await session.exec(arrears_query(day))).all()


def guardians_query(org_id, student_id, day):
    return select(MdPerson.user_id).select_from(EduStudent).join(
        EduStudentGuardian, EduStudentGuardian.student_party_id == EduStudent.party_id).join(
        EduGuardian, EduGuardian.id == EduStudentGuardian.guardian_id).join(
        MdPerson, MdPerson.party_id == EduGuardian.party_id).where(
        EduStudent.id == student_id, EduStudent.org_id == org_id, EduStudentGuardian.org_id == org_id,
        EduGuardian.org_id == org_id, EduStudent.deleted_at.is_(None), EduStudent.is_active.is_(True),
        _open(EduStudentGuardian, day), EduGuardian.deleted_at.is_(None), MdPerson.deleted_at.is_(None),
        MdPerson.user_id.is_not(None)).distinct()


async def guardians(session, org_id, student_id, day):
    return (await session.exec(guardians_query(org_id, student_id, day))).all()
