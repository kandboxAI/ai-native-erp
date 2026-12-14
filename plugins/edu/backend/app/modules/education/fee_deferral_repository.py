"""缓缴未收投影：以最新核定为准，撤销覆盖出账快照，包含到期但尚未缴清的费用。"""
from sqlalchemy import and_, case, func
from sqlmodel import select
from app.modules.ar.models import ArBillLine, ArFeeItem
from .fee_management_models import EduFeeDeferral, EduFeeOccurrence


def line_deferrals():
    # 批量取最新记录，避免经营汇总逐明细扫描全部期间快照。
    latest = select(EduFeeDeferral.id, EduFeeDeferral.bill_line_id, EduFeeDeferral.org_id,
        EduFeeDeferral.deferred_amount_snapshot, EduFeeDeferral.deferred_until, EduFeeDeferral.reason,
        func.row_number().over(partition_by=(EduFeeDeferral.bill_line_id, EduFeeDeferral.org_id),
            order_by=(EduFeeDeferral.created_at.desc(), EduFeeDeferral.id.desc())).label('rank')
        ).subquery()
    occurrence = select(EduFeeOccurrence.bill_line_id, EduFeeOccurrence.org_id,
        EduFeeOccurrence.deferred_amount_snapshot, EduFeeOccurrence.deferred_until_snapshot,
        func.row_number().over(partition_by=(EduFeeOccurrence.bill_line_id, EduFeeOccurrence.org_id),
            order_by=(EduFeeOccurrence.created_at.desc(), EduFeeOccurrence.id.desc())).label('rank')
        ).where(EduFeeOccurrence.withdrawn_at.is_(None), EduFeeOccurrence.bill_line_id.is_not(None)).subquery()
    amount = func.coalesce(latest.c.deferred_amount_snapshot, occurrence.c.deferred_amount_snapshot, 0)
    balance = ArBillLine.amount_snapshot - ArBillLine.adjusted_amount - ArBillLine.paid_amount
    outstanding = case((balance <= 0, 0), (amount > balance, balance), else_=amount)
    until = case((latest.c.id.is_not(None), latest.c.deferred_until), else_=occurrence.c.deferred_until_snapshot)
    return select(ArBillLine.id.label('bill_line_id'), ArBillLine.bill_id, outstanding.label('deferred_amount'),
        until.label('deferred_until'), latest.c.reason, ArBillLine.fee_item_id).select_from(ArBillLine).outerjoin(
        latest, and_(latest.c.bill_line_id == ArBillLine.id, latest.c.org_id == ArBillLine.org_id, latest.c.rank == 1)
        ).outerjoin(occurrence, and_(occurrence.c.bill_line_id == ArBillLine.id,
            occurrence.c.org_id == ArBillLine.org_id, occurrence.c.rank == 1))


def bill_deferrals():
    rows = line_deferrals().subquery()
    return select(rows.c.bill_id, func.sum(rows.c.deferred_amount).label('deferred_amount')
        ).where(rows.c.deferred_amount > 0).group_by(rows.c.bill_id)


async def bill_deferral_details(session, bill_ids):
    """仅由已完成账单权限/数据范围校验的调用方传入账单ID。"""
    if not bill_ids:return {}
    rows = line_deferrals().subquery()
    result = (await session.exec(select(rows, ArFeeItem.item_name).outerjoin(ArFeeItem,
        ArFeeItem.id == rows.c.fee_item_id).where(rows.c.bill_id.in_(bill_ids), rows.c.deferred_amount > 0)
        .order_by(rows.c.deferred_until, rows.c.bill_line_id))).mappings().all()
    grouped = {}
    for row in result:
        grouped.setdefault(row['bill_id'], []).append(dict(bill_line_id=str(row['bill_line_id']),
            item_name=row['item_name'], amount=row['deferred_amount'], deferred_until=row['deferred_until'], reason=row['reason']))
    return grouped
