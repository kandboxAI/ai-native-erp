"""项目收支核对。每张表在已获授权的同一组织内查询。"""
from sqlmodel import select
from .models import (BankDraft, BankLine, ProjectSettlement, SampleAccount, SampleCashEntry,
                     SampleContract, SampleProject, SampleProjectCost, SampleReceipt)


def live(model, org):
    return model.org_id == org, model.deleted_at.is_(None)


async def bank_entry(db, org, identity, lock):
    E, L, D, A = SampleCashEntry, BankLine, BankDraft, SampleAccount
    query = select(E).join(L, L.entry_id == E.id).join(D, L.draft_id == D.id).join(A, A.id == E.account_id).where(
        *live(E, org), *live(L, org), *live(D, org), *live(A, org), E.id == identity, E.amount > 0,
        E.account_id == D.account_id, E.source_type_code.is_(None), E.source_id.is_(None),
        ((E.direction_code == "income") & (L.amount == E.amount)) |
        ((E.direction_code == "expense") & (L.amount == -E.amount)))
    return (await db.exec(query.with_for_update(of=E) if lock else query)).first()


async def active_links(db, org, *, project_id=None, entry_id=None):
    P = ProjectSettlement
    query = select(P).where(*live(P, org))
    if project_id is not None:
        query = query.where(P.project_id == project_id)
    if entry_id is not None:
        query = query.where(P.cash_entry_id == entry_id)
    return (await db.exec(query)).all()


async def ledger_labels(db, org):
    P, S = SampleProject, ProjectSettlement
    result = await db.exec(select(S.cash_entry_id, P.project_name).join(P, P.id == S.project_id).where(
        *live(P, org), *live(S, org)))
    return {str(key): name for key, name in result.all()}


async def targets(db, org, income):
    P, C = SampleProject, SampleContract
    if income:
        query = select(C.id, P.id, P.project_name, C.contract_no, C.total_amount).join(
            P, P.id == C.project_id).where(*live(C, org), *live(P, org), C.currency_code == "CNY")
        return (await db.exec(query.order_by(P.project_name, C.contract_no))).all()
    rows = await db.exec(select(P.id, P.project_name).where(*live(P, org)).order_by(P.project_name))
    return [(key, key, name, None, None) for key, name in rows.all()]


async def already_settled(db, org, target_id, day, amount, income):
    S = ProjectSettlement
    if income:
        R = SampleReceipt
        query = select(S.id).join(R, R.id == S.receipt_id).where(
            *live(S, org), *live(R, org), R.contract_id == target_id, R.received_on == day, R.amount == amount)
    else:
        C = SampleProjectCost
        query = select(S.id).join(C, C.id == S.cost_id).where(
            *live(S, org), *live(C, org), C.project_id == target_id, C.occurred_on == day, C.amount == amount)
    return (await db.exec(query.limit(1))).first() is not None


async def save(db, link):
    db.add(link)
    await db.flush()


async def choices(db, org, income, amount):
    from sqlalchemy import func
    S, R, C = ProjectSettlement, SampleReceipt, SampleProjectCost
    if income:
        totals = dict((await db.exec(select(R.contract_id, func.sum(R.amount)).where(
            *live(R, org)).group_by(R.contract_id))).all())
        query = select(R.contract_id, R.id, R.received_on, R.remark).where(
            *live(R, org), R.amount == amount, R.received_on.is_not(None),
            ~select(S.id).where(*live(S, org), S.receipt_id == R.id).exists())
    else:
        totals = {}
        query = select(C.project_id, C.id, C.occurred_on, C.cost_name).where(
            *live(C, org), C.amount == amount,
            ~select(S.id).where(*live(S, org), S.cost_id == C.id).exists())
    return totals, (await db.exec(query)).all()


async def linked_record(db, org, link):
    if link.receipt_id:
        R, C = SampleReceipt, SampleContract
        query = select(R).join(C, C.id == R.contract_id).where(
            *live(R, org), *live(C, org), R.id == link.receipt_id, C.project_id == link.project_id)
    else:
        C = SampleProjectCost
        query = select(C).where(*live(C, org), C.id == link.cost_id, C.project_id == link.project_id)
    return (await db.exec(query)).first()
