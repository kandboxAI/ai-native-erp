from sqlalchemy import select
from sqlalchemy.orm import aliased
from app.auth.scope_filters import scoped_conditions
from .models import StatementProfile, SupplierCycle, Statement, StatementLine, PurchaseOrder, Receipt, PurchaseLine


def scope(model, user, manage):
    clauses = scoped_conditions(model, user, "pur:order:list")
    if manage:
        clauses.extend(scoped_conditions(model, user, "pur:order:manage"))
    return clauses


async def receipts(session, user, supplier_id, org_id, start, stop, manage):
    stmt = select(PurchaseOrder, PurchaseLine, Receipt).join(
        PurchaseLine, PurchaseLine.order_id == PurchaseOrder.id
    ).join(Receipt, Receipt.line_id == PurchaseLine.id).where(
        PurchaseOrder.org_id == org_id, PurchaseLine.org_id == org_id, Receipt.org_id == org_id,
        PurchaseOrder.supplier_id == supplier_id, Receipt.accepted_quantity > 0,
        Receipt.stock_order_id.is_not(None), Receipt.created_at >= start, Receipt.created_at < stop,
        *scope(PurchaseOrder, user, manage)).order_by(Receipt.id)
    if manage:
        stmt = stmt.with_for_update(of=Receipt)
    return (await session.execute(stmt)).all()


async def cycles(session, org_id, supplier_id=None, lock=False):
    stmt = select(SupplierCycle).where(SupplierCycle.org_id == org_id)
    if supplier_id:
        stmt = stmt.where(SupplierCycle.supplier_id == supplier_id)
    if lock:
        stmt = stmt.with_for_update()
    return (await session.execute(stmt)).scalars().all()


async def used(session, org_id, ids):
    if not ids:
        return set()
    return set((await session.execute(select(StatementLine.source_key, StatementLine.source_id).where(
        StatementLine.org_id == org_id, StatementLine.source_id.in_(ids), StatementLine.is_active.is_(True)))).all())


async def history(session, user, org_id, supplier_id, start, end):
    stmt = select(Statement).where(*scope(Statement, user, False), Statement.org_id == org_id,
        Statement.supplier_id == supplier_id, Statement.start_on <= end, Statement.end_on >= start)
    return (await session.execute(stmt.order_by(Statement.created_at.desc()))).scalars().all()


async def document(session, user, identifier, manage):
    stmt = select(Statement).where(Statement.id == identifier, *scope(Statement, user, manage))
    if manage:
        stmt = stmt.with_for_update()
    head = (await session.execute(stmt)).scalar_one_or_none()
    if not head:
        return None, []
    lines = (await session.execute(select(StatementLine).where(StatementLine.statement_id == head.id,
        StatementLine.org_id == head.org_id).order_by(StatementLine.id))).scalars().all()
    return head, lines


async def profiles(session, user, org_id, *, ids):
    model = StatementProfile
    stmt = select(model).where(model.org_id == org_id, model.id.in_(ids),
        *scope(model, user, False), *scoped_conditions(model, user, "pur:statement:profile"))
    return (await session.execute(stmt)).scalars().all()


async def seller_profiles(session, user, org_id, supplier_id=None, *, lock=False, manage=True):
    model = StatementProfile
    newer = aliased(model)
    superseded = select(newer.id).where(
        newer.org_id == org_id, newer.supplier_id == model.supplier_id, newer.id > model.id,
    ).exists()
    stmt = select(model).where(
        model.org_id == org_id, model.supplier_id.is_not(None),
        model.is_current.is_(True) | (model.is_current.is_(None) & ~superseded),
        *scope(model, user, manage), *scoped_conditions(model, user, "pur:statement:profile"),
    ).order_by(model.id.desc())
    if supplier_id:
        stmt = stmt.where(model.supplier_id == supplier_id)
    if lock:
        stmt = stmt.with_for_update()
    return (await session.execute(stmt)).scalars().all()


async def buyer_profiles(session, user, org_id, *, lock=False, manage=True, identifier=None):
    """未维护的旧版只取同名最新行，改名、停用后不回退到早期版本。"""
    model = StatementProfile
    newer = aliased(model)
    superseded = select(newer.id).where(
        newer.org_id == org_id, newer.supplier_id.is_(None),
        newer.name == model.name, newer.id > model.id,
    ).exists()
    stmt = select(model).where(
        model.org_id == org_id, model.supplier_id.is_(None),
        model.is_current.is_(True) | (model.is_current.is_(None) & ~superseded),
        *scope(model, user, manage), *scoped_conditions(model, user, "pur:statement:profile")
    ).order_by(model.id.desc())
    if identifier:
        stmt = stmt.where(model.id == identifier, model.is_active.is_(True))
    if lock:
        stmt = stmt.with_for_update()
    return (await session.execute(stmt)).scalars().all()
