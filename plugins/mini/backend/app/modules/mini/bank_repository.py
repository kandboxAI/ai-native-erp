"""限当前组织的导入与对账查询。"""
from sqlalchemy import delete, func
from sqlmodel import select

from .models import BankArchive, BankBinding, BankDraft, BankLine, SampleAccount, SampleCashEntry


def active(model, org):
    return select(model).where(model.org_id == org, model.deleted_at.is_(None))


async def save(db, *rows):
    for row in rows:
        db.add(row)
    await db.flush()


async def drafts(db, org, user):
    stmt = active(BankDraft, org).where(BankDraft.created_by == user, BankDraft.account_id.is_(None))
    return (await db.exec(stmt.order_by(BankDraft.created_at.desc()).limit(50))).all()


async def load(db, org, user, identity, lock=False):
    stmt = active(BankDraft, org).where(BankDraft.created_by == user, BankDraft.id == identity)
    draft = (await db.exec(stmt.with_for_update() if lock else stmt)).first()
    if not draft:
        return None, []
    rows = active(BankLine, org).where(BankLine.draft_id == draft.id).order_by(BankLine.row_no)
    lines = list((await db.exec(rows)).all())
    if lines and lines[0].occurred_at > lines[-1].occurred_at:
        lines.reverse()
    return draft, lines


async def context(db, org, account_hash, start, end, lock):
    accounts = active(SampleAccount, org).where(SampleAccount.account_type_code == "bank").order_by(SampleAccount.id)
    banks = (await db.exec(accounts.with_for_update() if lock else accounts)).all()
    links = (await db.exec(active(BankBinding, org))).all()
    entries = (await db.exec(active(SampleCashEntry, org).where(
        SampleCashEntry.occurred_on >= start, SampleCashEntry.occurred_on <= end))).all()
    posted = active(BankLine, org).join(BankDraft, BankDraft.id == BankLine.draft_id).where(
        BankDraft.org_id == org, BankDraft.account_hash == account_hash,
        BankDraft.deleted_at.is_(None), BankLine.entry_id.is_not(None)).order_by(BankLine.occurred_at)
    return banks, links, entries, (await db.exec(posted)).all()


async def by_request(db, user, request_no):
    stmt = select(BankDraft).where(BankDraft.created_by == user, BankDraft.request_no == str(request_no),
                                   BankDraft.deleted_at.is_(None))
    return (await db.exec(stmt)).first()


async def purpose_history(db, org, keys):
    if not keys:
        return []
    E, L = SampleCashEntry, BankLine
    return (await db.exec(select(L.purpose_match_hash, E.id, E.purpose).join(E, E.id == L.entry_id).where(
        L.org_id == org, E.org_id == org, E.deleted_at.is_(None), L.deleted_at.is_(None),
        L.purpose_match_hash.in_(keys), E.purpose.is_not(None), E.source_type_code.is_(None)))).all()


async def purpose_entries(db, org, ids):
    return (await db.exec(active(SampleCashEntry, org).where(
        SampleCashEntry.id.in_(ids)).with_for_update())).all()


async def linked_purposes(db, org):
    from .models import SampleReimbursement as R, PayrollAllocation as A
    pay = (await db.exec(select(A.cash_entry_id, A.kind_key, A.amount).where(
        A.org_id == org, A.deleted_at.is_(None)))).all()
    claims = (await db.exec(select(R.cash_entry_id).where(
        R.org_id == org, R.deleted_at.is_(None), R.cash_entry_id.is_not(None)))).all()
    from .models import ProjectSettlement as P
    projects = (await db.exec(select(P.cash_entry_id, P.receipt_id).where(
        P.org_id == org, P.deleted_at.is_(None)))).all()
    return pay, claims, projects


async def posted_hashes(db, org, lines):
    query = select(BankLine.transaction_hash).where(
        BankLine.org_id == org, BankLine.deleted_at.is_(None), BankLine.entry_id.is_not(None),
        BankLine.transaction_hash.in_([r.transaction_hash for r in lines]))
    return set((await db.exec(query)).all())


async def finance_rows(db, org, start, end, account_id):
    """账面期初只汇总开户日起至查询期前的收支，期间按笔拆分用途。"""
    A, E, D, L = SampleAccount, SampleCashEntry, BankDraft, BankLine
    accounts = select(A.id, A.opening_on, A.opening_balance, A.account_type_code).where(
        A.org_id == org, A.deleted_at.is_(None))
    if account_id is not None:
        accounts = accounts.where(A.id == account_id)
    accounts = (await db.exec(accounts.order_by(A.id))).all()
    ids = [a.id for a in accounts]
    if not ids:
        return [], [], [], []
    live = (E.org_id == org, E.deleted_at.is_(None), E.account_id.in_(ids))
    prior = select(E.account_id, E.direction_code, func.sum(E.amount)).join(A, A.id == E.account_id).where(
        *live, A.org_id == org, A.deleted_at.is_(None), E.occurred_on >= A.opening_on,
        E.occurred_on < start).group_by(E.account_id, E.direction_code)
    period = select(E.id, E.account_id, E.direction_code, E.amount, E.occurred_on,
                    E.source_type_code, E.purpose).where(*live, E.occurred_on.between(start, end))
    # 跳过行、未确认草案和已删除流水都不构成银行数据更新证据。
    bank = select(D.account_id, func.max(D.updated_at), func.max(L.occurred_at)).select_from(D).join(
        L, L.draft_id == D.id).join(E, E.id == L.entry_id).where(
        *live, D.org_id == org, D.deleted_at.is_(None), D.account_id == E.account_id,
        L.org_id == org, L.deleted_at.is_(None)).group_by(D.account_id)
    return accounts, (await db.exec(prior)).all(), (await db.exec(period)).all(), (await db.exec(bank)).all()


async def ledger_lines(db, org, start, end):
    """只返回本组织已确认并关联有效流水的银行凭据。"""
    L, D, E = BankLine, BankDraft, SampleCashEntry
    query = active(L, org).join(D, D.id == L.draft_id).join(E, E.id == L.entry_id).where(
        D.org_id == org, D.deleted_at.is_(None), D.account_id == E.account_id,
        E.org_id == org, E.deleted_at.is_(None))
    if start is not None:
        query = query.where(E.occurred_on.between(start, end))
    return {line.entry_id: line for line in (await db.exec(query)).all()}


async def draft_archive(db, draft):
    return (await db.exec(select(BankArchive).where(
        BankArchive.org_id == draft.org_id, BankArchive.draft_id == draft.id))).first()


async def remove_temporary_archive(db, draft):
    await db.exec(delete(BankArchive).where(
        BankArchive.org_id == draft.org_id, BankArchive.draft_id == draft.id))


async def archive_for_entry(db, org, entry_id):
    A, L, E, D = BankArchive, BankLine, SampleCashEntry, BankDraft
    stmt = select(A, L.archive_row_no, L.transaction_hash).select_from(L).join(
        E, E.id == L.entry_id).join(A, A.id == L.archive_id).join(D, D.id == A.draft_id).where(
        E.id == entry_id, E.org_id == org, E.deleted_at.is_(None),
        L.org_id == org, L.deleted_at.is_(None), A.org_id == org,
        D.org_id == org, D.deleted_at.is_(None), D.account_id == E.account_id)
    return (await db.exec(stmt)).first()
