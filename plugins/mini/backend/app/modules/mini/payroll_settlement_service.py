"""工资按行核销，缴费只按工资册和费用类别核销。只写分配关系。"""
from collections import defaultdict
from decimal import Decimal

from app.core.exceptions import AppException
from app.framework.db.models import utc_now
from app.framework.db.session import get_session_context
from app.framework.harness_context import is_model_request
from . import repository, scoped_service, social_repository as repo
from .models import SamplePayroll, PayrollAllocation
from .social_service import EMPLOYEE, EMPLOYER, total

ZERO = Decimal("0.00")
LABELS = {"salary": "实发工资", "social": "社保", "housing": "公积金", "tax": "个税"}


def fees(rows, kind):
    if kind == "tax":
        return total(rows, ("tax_amount",)), ZERO
    def part(keys):
        return total(rows, [k for k in keys if k.startswith("housing_") == (kind == "housing")])
    return part(EMPLOYEE), part(EMPLOYER)


def targets(slips, posted, names, masks, legacy_salary, legacy_fees):
    paid = defaultdict(lambda: ZERO)
    for item in posted:
        paid[item.kind_key, item.payslip_id] += item.amount
    people = []
    for slip in slips:
        actual = slip.net_amount if legacy_salary else paid["salary", slip.id]
        people.append(dict(kind_key="salary", payslip_id=slip.id,
            label=names.get(slip.employee_id, {}).get("full_name") or "工资明细",
            account=masks.get(slip.employee_id, {}).get("account_no_masked", ""),
            expected=slip.net_amount, actual=actual, remaining=slip.net_amount - actual,
            legacy=legacy_salary))
    rows = []
    for kind, label in LABELS.items():
        legacy = False
        employee = employer = ZERO
        if kind == "salary":
            expected = total(slips, ("net_amount",))
            actual = sum((p["actual"] for p in people), ZERO)
            legacy = legacy_salary
        else:
            employee, employer = fees(slips, kind)
            expected = employee + employer
            legacy = legacy_fees is not None and kind != "tax"
            actual = sum(fees(legacy_fees, kind), ZERO) if legacy else paid[kind, None]
        rows.append(dict(kind_key=kind, label=label, employee=employee, employer=employer,
                         expected=expected, actual=actual, remaining=expected - actual, legacy=legacy))
    return rows, people


def plan(body, rows, people, entries):
    target = next((r for r in rows + people if r["kind_key"] == body.kind_key
                   and r.get("payslip_id") == body.payslip_id), None)
    entry = entries.get(body.cash_entry_id)
    if not body.confirmed or not target or target["legacy"] or not entry:
        raise AppException("请确认有效的工资或缴费项目及银行支出", 422)
    if entry["available"] != body.available or target["remaining"] != body.remaining:
        raise AppException("对账余额已变化，请刷新后重新确认", 409)
    if not ZERO < body.amount <= min(body.available, body.remaining):
        raise AppException("分配金额超过银行可用金额或本月待核对金额", 422)
    if body.kind_key == "salary" and not body.payslip_id:
        if body.amount != body.remaining or any(p["remaining"] < ZERO for p in people):
            raise AppException("整批工资须覆盖全部剩余工资，分批发放请按员工核对", 422)
        return [(p["payslip_id"], p["remaining"]) for p in people if p["remaining"] > ZERO]
    return [(body.payslip_id, body.amount)]


async def reconcile(scope, payroll_id, *, body=None, undo=None):
    if is_model_request():
        raise AppException("请在工资核算页面对账", 403)
    org = await scoped_service.owner(scope, SamplePayroll, payroll_id)
    async with get_session_context() as db:
        if body or undo:
            await repo.lock_org(db, org)
        payroll = await repository.payroll_by_id(db, org, payroll_id)
        if (body or undo) and payroll.status_code != "closed":
            raise AppException("请先封账再确认对账", 409)
        allocations = await repo.allocations(db, org)
        posted = [a for a in allocations if a.payroll_id == payroll_id]
        if undo:
            item = next((a for a in posted if a.id == undo), None)
            if not item:
                raise AppException("分配记录不存在或已撤销", 404)
            item.deleted_at = item.updated_at = utc_now()
            item.deleted_by = item.updated_by = scope.user_id
            await db.commit()
            return {"removed": True}

        slips = await repository.list_payslips(db, payroll_id)
        employees = [s.employee_id for s in slips]
        payment = await repo.payment(db, org, payroll_id)
        bill = await repo.bill(db, org, period=payroll.period_month)
        legacy = await repo.lines(db, org, bill.id) if bill and bill.cash_entry_id else None
        rows, people = targets(slips, posted, await repository.names_by_employee(db, employees),
            await repository.bank_masks(db, employees), bool(payment), legacy)
        used = defaultdict(lambda: ZERO)
        for item in allocations:
            used[item.cash_entry_id] += item.amount
        entries = {}
        for entry, hint, counterparty, account_name in await repo.bank_expenses(db, org):
            entries[entry.id] = dict(cash_entry_id=entry.id, date=entry.occurred_on,
                account_name=account_name, hint=hint, counterparty=counterparty, amount=entry.amount,
                available=entry.amount - used[entry.id])
        if body:
            parts = plan(body, rows, people, entries)
            for slip_id, amount in parts:
                db.add(PayrollAllocation(org_id=org, payroll_id=payroll_id, payslip_id=slip_id,
                    kind_key=body.kind_key, amount=amount, cash_entry_id=body.cash_entry_id,
                    created_by=scope.user_id, updated_by=scope.user_id))
            await db.commit()
            return {"count": len(parts)}

        labels = {p["payslip_id"]: p["label"] for p in people}
        history = [dict(id=a.id, amount=a.amount, label=labels.get(a.payslip_id, LABELS[a.kind_key]),
                        entry=entries.get(a.cash_entry_id)) for a in posted]
        return dict(rows=rows, people=people, history=history, status=payroll.status_code,
                    gross=total(slips, ("gross_amount",)), cost=total(slips, ("employer_cost_amount",)),
                    entries=[e for e in entries.values() if e["available"] > ZERO])
