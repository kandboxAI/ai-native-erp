"""按已登记流水分析资金，业务匹配只拆分金额，不新增收支。"""
from collections import defaultdict
from decimal import Decimal

from app.core.exceptions import AppException
from app.framework.db.session import get_session_context

from . import bank_repository, cash_purpose_service as purposes, scoped_service
from .bank_parser import ZONE
from .payroll_calc import book_balance


def split_amount(row, linked):
    parts = linked.get(row.id)
    if not parts:
        if row.source_type_code:
            label = purposes.SOURCES.get(row.source_type_code, "关联业务")
        else:
            label = "已手工指定用途" if purposes.assigned(row.purpose) else "未标注经营用途"
        return {label: row.amount}
    if len(parts) == 1 and None in parts.values():
        return {next(iter(parts)): row.amount}
    if None in parts.values() or sum(parts.values()) > row.amount:
        return {"匹配冲突待核对": row.amount}
    remainder = row.amount - sum(parts.values())
    return {**parts, "部分未分配": remainder} if remainder else parts


def money(value):
    return format(value, ".2f")


def summarize(start, end, accounts, prior, entries, bank, linked):
    balances = {a.id: a.opening_balance for a in accounts if a.opening_on <= end}
    opening = {a.id: a.opening_on for a in accounts}
    totals = defaultdict(Decimal)
    groups = defaultdict(Decimal)
    for identity, direction, amount in prior:
        balances[identity] += amount if direction == "income" else -amount
    for row in entries:
        totals[row.direction_code] += row.amount
        for label, amount in split_amount(row, linked).items():
            groups[row.direction_code, label] += amount
        if row.occurred_on >= opening[row.account_id]:
            balances[row.account_id] += row.amount if row.direction_code == "income" else -row.amount
    evidence = {key: (confirmed.astimezone(ZONE), latest.astimezone(ZONE).date())
                for key, confirmed, latest in bank}
    rows = []
    for account in accounts:
        if account.id not in balances:
            continue
        item = dict(account_id=str(account.id), opening_on=account.opening_on.isoformat(),
                    book_balance=money(balances[account.id]))
        if account.account_type_code == "bank":
            confirmed, latest = evidence.get(account.id, (None, None))
            item.update(last_import_at=confirmed.isoformat() if confirmed else None,
                        latest_bank_transaction_on=latest.isoformat() if latest else None,
                        bank_status="无已确认流水" if not latest else
                        "最新交易早于查询期末" if latest < end else "最新交易已到或超过查询期末")
        rows.append(item)
    return dict(
        start=start.isoformat(), end=end.isoformat(), entry_count=len(entries),
        income=money(totals["income"]), expense=money(totals["expense"]),
        net_inflow=money(book_balance(0, totals["income"], totals["expense"])),
        total_book_balance=money(sum(balances.values())) if balances else None,
        accounts=rows,
        purposes=[dict(direction_code=direction, label=label, amount=money(amount))
                  for (direction, label), amount in sorted(groups.items())],
        note="金额单位为元。收支含期初日前流水，余额从各账户期初日计算。银行日期为当前已确认数据，不能证明期间完整，缺少流水不能推断没有收支。",
    )


async def insights(scope, start, end, account_id=None):
    if start > end:
        raise AppException("开始日期不能晚于结束日期", 422)
    org = await scoped_service.new_org(scope)
    async with get_session_context() as db:
        data = await bank_repository.finance_rows(db, org, start, end, account_id)
        if account_id is not None and not data[0]:
            raise AppException("账户不存在或不可访问", 404)
        linked = await purposes.links(db, org)
        return {"org_id": str(org), **summarize(start, end, *data, linked)}
