"""使用内存账本验证财务分析。"""
import asyncio
from datetime import date, datetime, timezone
from decimal import Decimal
from types import SimpleNamespace
from uuid import uuid4

import pytest
from sqlalchemy import Column, MetaData, Table, create_engine
from sqlmodel import Session

from app.core.exceptions import AppException
from app.modules.mini import bank_repository, finance_service as finance, models

START, END = date(2026, 3, 1), date(2026, 3, 31)


def test_finance_route():
    from app.main import app
    from app.integrations.harness_api_policy import http_registry
    op = http_registry(app.routes).operations["GET", "/api/mini/finance-insights"]
    assert op.mode == "read" and op.permissions == (("all", ("mini:access",)),)
    assert set(op.parameters) == {"query.start", "query.end", "query.org_id", "query.account_id"}
    with pytest.raises(AppException):
        asyncio.run(finance.insights(None, END, START))


def test_purposes_and_bank_dates():
    a = SimpleNamespace(id=uuid4(), opening_on=date(2026, 3, 2), opening_balance=Decimal("200"),
                        account_type_code="bank")

    def entry(key, direction="expense", day=END, source=None, purpose=None):
        return SimpleNamespace(id=key, account_id=a.id, occurred_on=day, direction_code=direction,
                               amount=Decimal("10.01"), source_type_code=source, purpose=purpose)
    rows = [entry(1), entry(2), entry(3), entry(4, purpose="私人用途"), entry(5, source="loan_repayment"),
            entry(6, "income", START), entry(7)]
    links = {1: {"社保": Decimal("5.10"), "公积金": 2}, 2: {"员工报销": None}, 3: {"工资": 11}}
    result = finance.summarize(START, END, [a], [], rows, [], links)
    assert result["total_book_balance"] == "139.94"
    assert result["net_inflow"] == "-50.05"
    assert result["accounts"][0]["bank_status"] == "无已确认流水"
    assert "私人用途" not in str(result)
    expense = {r["label"]: r["amount"] for r in result["purposes"] if r["direction_code"] == "expense"}
    assert expense == {"社保": "5.10", "公积金": "2.00", "部分未分配": "2.91", "员工报销": "10.01",
                       "匹配冲突待核对": "10.01", "已手工指定用途": "10.01", "还款": "10.01", "未标注经营用途": "10.01"}
    assert sum(map(Decimal, expense.values())) == Decimal(result["expense"])
    bank = [(a.id, datetime(2026, 5, 1, tzinfo=timezone.utc), datetime(2026, 3, 30, 17, tzinfo=timezone.utc))]
    row = finance.summarize(START, END, [a], [], [], bank, {})["accounts"][0]
    assert row["latest_bank_transaction_on"] == "2026-03-31"
    assert row["last_import_at"].startswith("2026-05-01T08")
    assert row["bank_status"] == "最新交易已到或超过查询期末"


def test_scope_opening_and_bank_evidence():
    meta = MetaData()

    def table(model, names):
        columns = model.__table__.c
        return Table(model.__tablename__, meta, *(Column(k, columns[k].type)
                     for k in ["id", "org_id", "deleted_at", *names.split()]))
    accounts = table(models.SampleAccount, "opening_on opening_balance account_type_code")
    entries = table(models.SampleCashEntry, "account_id direction_code occurred_on amount purpose source_type_code")
    drafts = table(models.BankDraft, "account_id updated_at")
    lines = table(models.BankLine, "draft_id entry_id occurred_at")
    engine = create_engine("sqlite://")
    meta.create_all(engine)
    org, account, other = uuid4(), uuid4(), uuid4()
    with Session(engine) as db:
        async def execute(stmt):
            return db.exec(stmt)
        for identity, owner in [(account, org), (other, uuid4())]:
            db.execute(accounts.insert().values(id=identity, org_id=owner, opening_on=date(2026, 2, 1),
                                                opening_balance=100, account_type_code="bank"))
        for day in [date(2026, 1, 31), date(2026, 2, 1), date(2026, 4, 1), START]:
            entry = uuid4()
            db.execute(entries.insert().values(id=entry, org_id=org, account_id=account, occurred_on=day,
                                               direction_code="income", amount=5))
        for i in range(6):
            draft = uuid4()
            when = datetime(2026, 3, 2 + i)
            db.execute(drafts.insert().values(id=draft, org_id=org, account_id=None if i == 1 else account,
                                              updated_at=datetime(2026, 4, 10 - i), deleted_at=when if i == 2 else None))
            db.execute(lines.insert().values(id=uuid4(), org_id=org if i != 3 else uuid4(), draft_id=draft,
                                             occurred_at=when, entry_id=None if i == 4 else entry))
        async_db = SimpleNamespace(exec=execute)
        data = asyncio.run(bank_repository.finance_rows(async_db, org, START, END, None))
        assert len(data[0]) == len(data[1]) == len(data[2]) == 1
        assert data[3] == [(account, datetime(2026, 4, 10), datetime(2026, 3, 7))]
        assert finance.summarize(START, END, *data, {})["total_book_balance"] == "110.00"
        assert not asyncio.run(bank_repository.finance_rows(async_db, org, START, END, other))[0]
