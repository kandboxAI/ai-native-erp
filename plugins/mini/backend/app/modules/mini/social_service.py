"""月度缴费与工资实付。现金按付款日，成本按所属月份；个人缴费不重复计成本。"""
from datetime import date
from decimal import Decimal, InvalidOperation
from uuid import UUID
from app.core.exceptions import AppException
from app.framework.db.models import utc_now
from app.framework.db.session import get_session_context
from . import repository as common
from . import social_repository as repo
from . import payroll_calc as calc
from .social_models import SocialBasis

KINDS = ("pension_employer", "pension_employee", "unemployment_employer", "unemployment_employee", "injury_employer", "medical_employer", "medical_employee", "housing_employer", "housing_employee")
AMOUNTS = tuple(f"{key}_amount" for key in KINDS)
EMPLOYEE = tuple(key for key in AMOUNTS if "_employee_" in key)
EMPLOYER = tuple(key for key in AMOUNTS if "_employer_" in key)

def month(value):
    try:
        parsed = date.fromisoformat(str(value) + "-01")
    except (ValueError, TypeError):
        raise AppException(message="月份格式应为 YYYY-MM", status_code=422)
    return parsed

def amount(value):
    try:
        value = Decimal(str(value))
        if not value.is_finite() or value < 0 or value >= Decimal("10000000000000000") or value != value.quantize(Decimal(".01")):
            raise ValueError()
        return value.quantize(Decimal(".01"))
    except (ValueError, TypeError, InvalidOperation):
        raise AppException(message="金额和基数应为非负数，最多两位小数", status_code=422)

def total(rows, keys):
    return sum((Decimal(str(getattr(row, key))) for row in rows for key in keys), Decimal("0"))

def estimate(social_base, housing_base, plan):
    if any(not Decimal(str(plan.get(f"{key}_rate", 0))).is_finite() or not 0 <= Decimal(str(plan.get(f"{key}_rate", 0))) <= 100 for key in KINDS):
        raise AppException(message="缴费比例必须在0到100之间，请检查方案", status_code=422)
    values = calc.social_amounts(social_base, plan)
    for side in ("employee", "employer"):
        values[f"housing_{side}_amount"] = calc.percent_amount(housing_base, plan.get(f"housing_{side}_rate"))
    return values

async def social_bases(org_id):
    async with get_session_context() as session:
        rows = await repo.bases(session, org_id)
        names = await common.names_by_employee(session, [row.employee_id for row in rows])
        return [{**common.dump_model(row), **names.get(row.employee_id, {})} for row in rows]

async def save_social_basis(org_id, user_id, payload):
    start = month(payload["valid_from"])
    employee_id, plan_id = UUID(str(payload["employee_id"])), UUID(str(payload["social_plan_id"]))
    social_base, housing_base = amount(payload["social_base"]), amount(payload["housing_base"])
    async with get_session_context() as session:
        await repo.lock_org(session, org_id)
        person = await common.get_employee(session, org_id, employee_id)
        if person is None or person.personnel_type_code != "internal":
            raise AppException(message="请选择本公司内部员工", status_code=422)
        if getattr(person, "employment_end_on", None):
            raise AppException("员工已登记调出，请在新组织维护缴费基数", status_code=409)
        if await common.get_social_plan(session, org_id, plan_id) is None:
            raise AppException(message="缴费方案不属于该公司", status_code=422)
        existing = [row for row in await repo.bases(session, org_id) if row.employee_id == employee_id]
        if any(row.valid_from >= start for row in existing):
            raise AppException(message="新基数的生效月份必须晚于已有版本；历史月份不覆盖", status_code=409)
        for row in existing:
            if row.valid_to is None:
                row.valid_to = start
                row.updated_at, row.updated_by = utc_now(), user_id
                await repo.add(session, row)
        row = await repo.add(session, SocialBasis(org_id=org_id, employee_id=employee_id, social_plan_id=plan_id, social_base=social_base, housing_base=housing_base, valid_from=start, created_by=user_id, updated_by=user_id))
        await session.commit()
        return common.dump_model(row)

async def require_bill(session, org_id, identity):
    row = await repo.bill(session, org_id, identity=identity)
    if row is None:
        raise AppException(message="缴费单不存在", status_code=404)
    return row

async def social_bill_detail(org_id, bill_id):
    async with get_session_context() as session:
        bill = await require_bill(session, org_id, bill_id)
        rows = await repo.lines(session, org_id, bill.id)
        names = await common.names_by_employee(session, [row.employee_id for row in rows])
        return {**common.dump_model(bill), "lines": [{**common.dump_model(row), **names.get(row.employee_id, {})} for row in rows]}

async def social_bills(org_id):
    async with get_session_context() as session:
        result = []
        bills = {row.period_month: row for row in await repo.bills(session, org_id)}
        payrolls = {row.period_month: row for row in await repo.payrolls(session, org_id)}
        for period in sorted(bills, reverse=True):
            bill, payroll = bills.get(period), payrolls.get(period)
            lines = await repo.lines(session, org_id, bill.id) if bill else []
            slips = await common.list_payslips(session, payroll.id) if payroll else []
            payment = await repo.payment(session, org_id, payroll.id) if payroll else None
            confirmed = bill is not None and bill.status_code == "confirmed"
            employer = total(lines, EMPLOYER)
            personal = total(lines, EMPLOYEE)
            recovered = Decimal("0")
            if payment and confirmed:
                slip_by_person = {row.employee_id: row for row in slips}
                for line in lines:
                    slip = slip_by_person.get(line.employee_id)
                    if slip:
                        recovered += min(total([line], EMPLOYEE), total([slip], EMPLOYEE))
            paid = bool(bill and bill.cash_entry_id)
            gross = total(slips, ("gross_amount",))
            cost = gross + (employer if confirmed else total(slips, EMPLOYER))
            result.append({"id": str(bill.id) if bill else f"payroll-{payroll.id}", "bill_id": str(bill.id) if bill else None, "period_month": period.isoformat(), "status_code": bill.status_code if bill else "missing", "employer_amount": str(employer), "employee_amount": str(personal), "total_amount": str(employer + personal), "paid_amount": str(employer + personal if paid else 0), "recovered_amount": str(recovered), "pending_recovery_amount": str(max(Decimal("0"), personal - recovered) if paid else 0), "gross_amount": str(gross), "labor_cost_amount": str(cost), "has_payroll": payroll is not None, "payroll_status_code": payroll.status_code if payroll else "", "payroll_paid": payment is not None, "payroll_net_amount": str(total(slips, ("net_amount",))), "is_paid": paid, "cash_entry_id": str(bill.cash_entry_id) if paid else None})
        return result
