"""经营演示数据。

只在显式执行 ``bootstrap --with-demo`` 时加载，且所有记录按业务编号或
稳定组合查找，重复执行不会复制样例数据。
"""

from datetime import date
from decimal import Decimal, ROUND_HALF_UP

from sqlmodel import select

from . import repository
from .models import (
    SampleAccount,
    SampleAccountBalance,
    SampleAttendance,
    SampleCashEntry,
    SampleContract,
    SampleEmployee,
    SampleFixedCost,
    SamplePayroll,
    SamplePayslip,
    SampleProject,
    SampleProjectCost,
    SampleReceipt,
    SampleReceiptPlan,
    SampleReimbursement,
    SampleSalary,
    SampleSocialPlan,
)
from .social_models import PayrollPayment, SocialBasis, SocialBill, SocialBillLine


DEMO_ORDER = 100
DEMO_MONTH = date(2026, 11, 1)
PAYROLL_MONTH = date(2026, 10, 1)
MONEY = Decimal("0.01")


async def _first(session, model, *conditions):
    return (await session.exec(select(model).where(*conditions))).first()


def _money(value: Decimal | str | int) -> Decimal:
    return Decimal(str(value)).quantize(MONEY, rounding=ROUND_HALF_UP)


async def _create(session, model, **values):
    row = model(**values)
    session.add(row)
    await session.flush()
    return row


async def _project(session, org_id, user_id, *, name, customer, amount, remark):
    row = await _first(session, SampleProject, SampleProject.org_id == org_id, SampleProject.project_name == name)
    if row is None:
        row = await _create(
            session,
            SampleProject,
            org_id=org_id,
            project_name=name,
            customer_name=customer,
            status_code="active",
            pipeline_amount=Decimal(amount),
            remark=remark,
            created_by=user_id,
            updated_by=user_id,
        )
    return row


async def _employee(session, org_id, user_id, *, number, name, personnel_type="internal", project_id=None, hire_date=None):
    row = await _first(session, SampleEmployee, SampleEmployee.org_id == org_id, SampleEmployee.employee_no == number)
    if row is None:
        row = await repository.save_employee(
            session, org_id, None,
            {
                "personnel_type_code": personnel_type,
                "project_id": project_id,
                "employee_no": number,
                "full_name": name,
                "employment_status_code": "active",
                "hire_date": hire_date,
                "bank_name": "演示银行",
                "account_no_masked": "**** 1234",
                "flex_form": {},
            },
            user_id,
        )
    return row


async def seed_demo(session, ctx):
    """为一个租户准备可浏览工资、项目、资金和社保页面的完整样例。"""

    org_id = ctx.root_org_id
    user_id = ctx.admin_user_id
    await repository.ensure_defaults(session, org_id, user_id)

    plan = await _first(
        session,
        SampleSocialPlan,
        SampleSocialPlan.org_id == org_id,
        SampleSocialPlan.plan_name == "默认口径",
        SampleSocialPlan.deleted_at.is_(None),
    )
    if plan is None:
        raise RuntimeError("mini 默认社保方案未创建")

    delivery = await _project(
        session,
        org_id,
        user_id,
        name="星河数据平台升级",
        customer="星河科技（演示）",
        amount="480000",
        remark="演示项目：包含数据治理、报表和上线支持。",
    )
    support = await _project(
        session,
        org_id,
        user_id,
        name="北辰运营支持",
        customer="北辰零售（演示）",
        amount="260000",
        remark="演示项目：按月提供运营与技术支持。",
    )

    employees = [
        await _employee(session, org_id, user_id, number="KH-0001", name="林晓", hire_date=date(2024, 3, 18)),
        await _employee(session, org_id, user_id, number="KH-0002", name="周然", hire_date=date(2024, 7, 1)),
        await _employee(session, org_id, user_id, number="KH-0003", name="陈默", hire_date=date(2025, 1, 6)),
        await _employee(
            session,
            org_id,
            user_id,
            number="KH-OUT-001",
            name="赵宁",
            personnel_type="outsourced",
            project_id=support.id,
            hire_date=date(2026, 2, 1),
        ),
    ]
    internal = employees[:3]

    salary_rows = (
        (Decimal("12000"), Decimal("2500"), Decimal("10000"), delivery.id),
        (Decimal("15000"), Decimal("3500"), Decimal("12000"), delivery.id),
        (Decimal("10500"), Decimal("1800"), Decimal("9000"), support.id),
    )
    bases = [social_base for _base, _performance, social_base, _project_id in salary_rows]
    for employee, (base, performance, social_base, _project_id) in zip(internal, salary_rows, strict=True):
        salary = await _first(
            session,
            SampleSalary,
            SampleSalary.org_id == org_id,
            SampleSalary.employee_id == employee.id,
            SampleSalary.valid_from == date(2026, 1, 1),
            SampleSalary.deleted_at.is_(None),
        )
        if salary is None:
            await _create(
                session,
                SampleSalary,
                org_id=org_id,
                employee_id=employee.id,
                social_plan_id=plan.id,
                social_base=social_base,
                base_amount=Decimal(base),
                performance_amount=Decimal(performance),
                valid_from=date(2026, 1, 1),
                created_by=user_id,
                updated_by=user_id,
            )
        basis_row = await _first(
            session,
            SocialBasis,
            SocialBasis.org_id == org_id,
            SocialBasis.employee_id == employee.id,
            SocialBasis.valid_from == date(2026, 1, 1),
            SocialBasis.deleted_at.is_(None),
        )
        if basis_row is None:
            await _create(
                session,
                SocialBasis,
                org_id=org_id,
                employee_id=employee.id,
                social_plan_id=plan.id,
                social_base=social_base,
                housing_base=social_base,
                valid_from=date(2026, 1, 1),
                created_by=user_id,
                updated_by=user_id,
            )

    for employee, actual, overtime in ((internal[0], "21.5", "1"), (internal[1], "22", "2"), (internal[2], "20", "0.5")):
        attendance = await _first(
            session,
            SampleAttendance,
            SampleAttendance.org_id == org_id,
            SampleAttendance.employee_id == employee.id,
            SampleAttendance.period_month == DEMO_MONTH,
            SampleAttendance.deleted_at.is_(None),
        )
        if attendance is None:
            await _create(
                session,
                SampleAttendance,
                org_id=org_id,
                employee_id=employee.id,
                period_month=DEMO_MONTH,
                expected_days=Decimal("21.75"),
                actual_days=Decimal(actual),
                overtime_days=Decimal(overtime),
                created_by=user_id,
                updated_by=user_id,
            )

    payroll = await _first(
        session,
        SamplePayroll,
        SamplePayroll.org_id == org_id,
        SamplePayroll.period_month == PAYROLL_MONTH,
        SamplePayroll.deleted_at.is_(None),
    )
    if payroll is None:
        payroll = await _create(
            session,
            SamplePayroll,
            org_id=org_id,
            period_month=PAYROLL_MONTH,
            status_code="closed",
            created_by=user_id,
            updated_by=user_id,
        )

    for employee, (base, performance, social_base, project_id) in zip(internal, salary_rows, strict=True):
        gross = base + performance
        pension_employee = _money(social_base * Decimal("0.08"))
        unemployment_employee = _money(social_base * Decimal("0.003"))
        medical_employee = _money(social_base * Decimal("0.02"))
        housing_employee = _money(social_base * Decimal("0.05"))
        pension_employer = _money(social_base * Decimal("0.16"))
        unemployment_employer = _money(social_base * Decimal("0.007"))
        injury_employer = _money(social_base * Decimal("0.0016"))
        medical_employer = _money(social_base * Decimal("0.08"))
        housing_employer = _money(social_base * Decimal("0.05"))
        deductions = pension_employee + unemployment_employee + medical_employee + housing_employee
        employer_cost = gross + pension_employer + unemployment_employer + injury_employer + medical_employer + housing_employer
        payslip = await _first(
            session,
            SamplePayslip,
            SamplePayslip.org_id == org_id,
            SamplePayslip.payroll_id == payroll.id,
            SamplePayslip.employee_id == employee.id,
        )
        if payslip is None:
            await _create(
                session,
                SamplePayslip,
                org_id=org_id,
                payroll_id=payroll.id,
                employee_id=employee.id,
                project_id=project_id,
                task_name="项目交付与客户支持",
                base_amount=base,
                performance_amount=performance,
                gross_amount=gross,
                pension_employee_amount=pension_employee,
                unemployment_employee_amount=unemployment_employee,
                medical_employee_amount=medical_employee,
                housing_employee_amount=housing_employee,
                net_amount=gross - deductions,
                pension_employer_amount=pension_employer,
                unemployment_employer_amount=unemployment_employer,
                injury_employer_amount=injury_employer,
                medical_employer_amount=medical_employer,
                housing_employer_amount=housing_employer,
                employer_cost_amount=employer_cost,
                created_by=user_id,
                updated_by=user_id,
            )

    contract = await _first(
        session,
        SampleContract,
        SampleContract.org_id == org_id,
        SampleContract.contract_no == "KH-DEMO-2026-001",
        SampleContract.deleted_at.is_(None),
    )
    if contract is None:
        contract = await _create(
            session,
            SampleContract,
            org_id=org_id,
            project_id=delivery.id,
            contract_no="KH-DEMO-2026-001",
            currency_code="CNY",
            total_amount=Decimal("480000"),
            created_by=user_id,
            updated_by=user_id,
        )
    if await _first(session, SampleReceiptPlan, SampleReceiptPlan.org_id == org_id, SampleReceiptPlan.contract_id == contract.id, SampleReceiptPlan.plan_month == date(2026, 12, 1)) is None:
        await _create(session, SampleReceiptPlan, org_id=org_id, contract_id=contract.id, plan_month=date(2026, 12, 1), amount=Decimal("300000"), created_by=user_id, updated_by=user_id)
    if await _first(session, SampleReceipt, SampleReceipt.org_id == org_id, SampleReceipt.contract_id == contract.id, SampleReceipt.amount == Decimal("180000"), SampleReceipt.deleted_at.is_(None)) is None:
        await _create(session, SampleReceipt, org_id=org_id, contract_id=contract.id, received_on=date(2026, 11, 15), amount=Decimal("180000"), remark="首期回款（演示）", created_by=user_id, updated_by=user_id)
    if await _first(session, SampleProjectCost, SampleProjectCost.org_id == org_id, SampleProjectCost.project_id == delivery.id, SampleProjectCost.cost_name == "云资源服务费", SampleProjectCost.deleted_at.is_(None)) is None:
        await _create(session, SampleProjectCost, org_id=org_id, project_id=delivery.id, cost_name="云资源服务费", amount=Decimal("12000"), occurred_on=date(2026, 11, 5), created_by=user_id, updated_by=user_id)

    account = await _first(session, SampleAccount, SampleAccount.org_id == org_id, SampleAccount.account_name == "演示基本户", SampleAccount.deleted_at.is_(None))
    if account is None:
        account = await _create(session, SampleAccount, org_id=org_id, account_name="演示基本户", account_type_code="bank", opening_balance=Decimal("500000"), opening_on=date(2026, 10, 1), created_by=user_id, updated_by=user_id)
    if await _first(session, SampleAccountBalance, SampleAccountBalance.org_id == org_id, SampleAccountBalance.account_id == account.id, SampleAccountBalance.balance_on == date(2026, 11, 30), SampleAccountBalance.balance_kind_code == "month_end", SampleAccountBalance.deleted_at.is_(None)) is None:
        await _create(session, SampleAccountBalance, org_id=org_id, account_id=account.id, balance_on=date(2026, 11, 30), balance_kind_code="month_end", amount=Decimal("607420.40"), created_by=user_id, updated_by=user_id)

    async def cash(summary, occurred_on, direction, category, amount, *, project_id=None, source_type=None, source_id=None):
        row = await _first(session, SampleCashEntry, SampleCashEntry.org_id == org_id, SampleCashEntry.account_id == account.id, SampleCashEntry.summary == summary, SampleCashEntry.amount == Decimal(amount), SampleCashEntry.deleted_at.is_(None))
        if row is None:
            row = await _create(session, SampleCashEntry, org_id=org_id, account_id=account.id, occurred_on=occurred_on, direction_code=direction, category_code=category, amount=Decimal(amount), summary=summary, project_id=project_id, source_type_code=source_type, source_id=source_id, created_by=user_id, updated_by=user_id)
        return row

    await cash("星河项目首期回款", date(2026, 11, 15), "income", "project_receipt", "180000", project_id=delivery.id)
    await cash("云资源服务费", date(2026, 11, 5), "expense", "fixed_cost", "12000", project_id=delivery.id)
    reimbursement = await _first(session, SampleReimbursement, SampleReimbursement.org_id == org_id, SampleReimbursement.employee_id == internal[0].id, SampleReimbursement.subject == "客户现场差旅", SampleReimbursement.deleted_at.is_(None))
    if reimbursement is None:
        reimbursement = await _create(session, SampleReimbursement, org_id=org_id, employee_id=internal[0].id, account_id=account.id, amount=Decimal("1280"), subject="客户现场差旅", status_code="posted", occurred_on=date(2026, 11, 12), created_by=user_id, updated_by=user_id)
        await cash("客户现场差旅", date(2026, 11, 12), "expense", "reimbursement", "1280", source_type="reimbursement", source_id=reimbursement.id)

    fixed_cost = await _first(session, SampleFixedCost, SampleFixedCost.org_id == org_id, SampleFixedCost.cost_name == "云资源服务费", SampleFixedCost.deleted_at.is_(None))
    if fixed_cost is None:
        await _create(session, SampleFixedCost, org_id=org_id, account_id=account.id, cost_name="云资源服务费", category_code="cloud", monthly_amount=Decimal("12000"), is_active=True, created_by=user_id, updated_by=user_id)

    social_bill = await _first(session, SocialBill, SocialBill.org_id == org_id, SocialBill.period_month == PAYROLL_MONTH, SocialBill.deleted_at.is_(None))
    if social_bill is None:
        social_bill = await _create(session, SocialBill, org_id=org_id, period_month=PAYROLL_MONTH, status_code="confirmed", created_by=user_id, updated_by=user_id)
        social_cash = await cash("10月社保公积金缴费", date(2026, 11, 10), "expense", "payroll_social", "13999.60", source_type="social_bill", source_id=social_bill.id)
        social_bill.cash_entry_id = social_cash.id
        session.add(social_bill)
        await session.flush()
        for employee, social_base in zip(internal, bases, strict=True):
            basis = await _first(session, SocialBasis, SocialBasis.org_id == org_id, SocialBasis.employee_id == employee.id, SocialBasis.valid_from == date(2026, 1, 1))
            rates = {
                "pension_employer_rate_snapshot": Decimal("16"), "pension_employee_rate_snapshot": Decimal("8"),
                "unemployment_employer_rate_snapshot": Decimal("0.7"), "unemployment_employee_rate_snapshot": Decimal("0.3"),
                "injury_employer_rate_snapshot": Decimal("0.16"), "medical_employer_rate_snapshot": Decimal("8"),
                "medical_employee_rate_snapshot": Decimal("2"), "housing_employer_rate_snapshot": Decimal("5"),
                "housing_employee_rate_snapshot": Decimal("5"),
            }
            amounts = {
                "pension_employer_amount": _money(social_base * Decimal("0.16")), "pension_employee_amount": _money(social_base * Decimal("0.08")),
                "unemployment_employer_amount": _money(social_base * Decimal("0.007")), "unemployment_employee_amount": _money(social_base * Decimal("0.003")),
                "injury_employer_amount": _money(social_base * Decimal("0.0016")), "medical_employer_amount": _money(social_base * Decimal("0.08")),
                "medical_employee_amount": _money(social_base * Decimal("0.02")), "housing_employer_amount": _money(social_base * Decimal("0.05")),
                "housing_employee_amount": _money(social_base * Decimal("0.05")),
            }
            await _create(session, SocialBillLine, org_id=org_id, bill_id=social_bill.id, employee_id=employee.id, basis_id=basis.id if basis else None, social_plan_id=plan.id, social_base_snapshot=social_base, housing_base_snapshot=social_base, **rates, **amounts, created_by=user_id, updated_by=user_id)

    payroll_cash = await cash("10月工资实付", date(2026, 11, 8), "expense", "payroll_social", "45300", source_type="payroll", source_id=payroll.id)
    if await _first(session, PayrollPayment, PayrollPayment.org_id == org_id, PayrollPayment.payroll_id == payroll.id, PayrollPayment.deleted_at.is_(None)) is None:
        await _create(session, PayrollPayment, org_id=org_id, payroll_id=payroll.id, cash_entry_id=payroll_cash.id, created_by=user_id, updated_by=user_id)
