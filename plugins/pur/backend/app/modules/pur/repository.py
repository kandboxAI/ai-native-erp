from sqlalchemy import select, func
from app.auth.scope_filters import scoped_conditions
from .models import PurchaseOrder, PurchaseLine, Receipt


async def details(session, key, ids, user, permission):
    stmt = (select(PurchaseOrder, PurchaseLine, Receipt)
            .join(PurchaseLine, PurchaseLine.order_id == PurchaseOrder.id)
            .outerjoin(Receipt, (Receipt.line_id == PurchaseLine.id) & (Receipt.org_id == PurchaseLine.org_id))
            .where(PurchaseLine.source_key == key, PurchaseLine.source_id.in_(ids),
                   PurchaseLine.org_id == PurchaseOrder.org_id,
                   *scoped_conditions(PurchaseOrder, user, permission))
            .order_by(PurchaseOrder.created_at, PurchaseOrder.id, Receipt.created_at, Receipt.id))
    return (await session.execute(stmt)).all()


async def count_lines(session, key, source_id, org_id):
    # 来源行已鉴权并锁定。不能因经办人切换或“本人”范围而漏算已有订单。
    stmt = select(func.count()).select_from(PurchaseLine).where(
        PurchaseLine.source_key == key, PurchaseLine.source_id == source_id, PurchaseLine.org_id == org_id)
    return (await session.execute(stmt)).scalar_one()


async def order_items(session, order_id, user):
    stmt = select(PurchaseOrder, PurchaseLine).join(PurchaseLine, PurchaseLine.order_id == PurchaseOrder.id).where(
        PurchaseOrder.id == order_id, PurchaseLine.org_id == PurchaseOrder.org_id,
        *scoped_conditions(PurchaseOrder, user, "pur:order:list"))
    return (await session.execute(stmt)).all()


async def allocations(session, key, org_id, *, source_ids=None, lot_ids=None):
    stmt = select(PurchaseLine.source_id, PurchaseLine.item_id, PurchaseLine.item_name_snapshot,
                  Receipt.warehouse_id, Receipt.lot_id, Receipt.delivery_no, Receipt.accepted_quantity).join(
        Receipt, Receipt.line_id == PurchaseLine.id).where(
        PurchaseLine.source_key == key, PurchaseLine.org_id == org_id,
        Receipt.org_id == org_id, Receipt.lot_id.is_not(None))
    if source_ids is not None:
        stmt = stmt.where(PurchaseLine.source_id.in_(source_ids))
    if lot_ids is not None:
        stmt = stmt.where(Receipt.lot_id.in_(lot_ids))
    return (await session.execute(stmt)).all()


def add(session, record):
    session.add(record)
