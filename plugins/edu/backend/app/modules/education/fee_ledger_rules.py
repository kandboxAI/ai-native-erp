"""独立台账金额规则；纯计算，不读写原收费系统，不改变初始导入金额。"""
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from uuid import UUID
from app.core.exceptions import AppException
ZERO = Decimal('0.00')

def amount(value):
    try:
        result = Decimal(str(value))
        if not result.is_finite() or result != result.quantize(Decimal('.01')) or abs(result) >= Decimal('10000000000000000'):
            raise ValueError()
        return result.quantize(Decimal('.01'))
    except (ValueError, InvalidOperation, TypeError):
        raise AppException('金额须为有效数字，最多两位小数', 422)

def validate_opening(due, paid, arrears, work_study):
    due, paid, arrears, work_study = map(amount, (due, paid, arrears, work_study))
    if min(due, paid, arrears, work_study) < ZERO:
        raise AppException('初始金额不能为负数', 422)
    if due - paid != arrears:
        raise AppException('初始应缴减初始已缴应等于初始欠费，请核对原表', 422)
    if work_study > arrears:
        raise AppException('勤工俭学缓缴金额不能超过初始欠费', 422)
    return (due, paid, arrears, work_study)

@dataclass(frozen=True)
class Debt:
    bill_id: UUID
    period_start: date
    initial_arrears: Decimal
    initial_work_study: Decimal
    allocated_ordinary: Decimal = ZERO
    allocated_work_study: Decimal = ZERO

    def balances(self):
        ordinary = amount(self.initial_arrears) - amount(self.initial_work_study) - amount(self.allocated_ordinary)
        deferred = amount(self.initial_work_study) - amount(self.allocated_work_study)
        if min(ordinary, deferred) < ZERO:
            raise AppException('账单分配金额异常，请先核对，不继续自动冲抵', 409)
        return (ordinary, deferred)

def allocate_oldest(received, debts):
    """先旧学期，同学期先普通再缓缴；超出欠费部分保留余额。调用方须锁定学生台账。"""
    remaining = amount(received)
    if remaining <= ZERO:
        raise AppException('本次收款金额必须大于零', 422)
    if len({d.bill_id for d in debts}) != len(debts):
        raise AppException('冲抵账单重复', 409)
    result = []
    for debt in sorted(debts, key=lambda d: (d.period_start, str(d.bill_id))):
        ordinary, deferred = debt.balances()
        taken_ordinary = min(remaining, ordinary)
        remaining -= taken_ordinary
        taken_deferred = min(remaining, deferred)
        remaining -= taken_deferred
        if taken_ordinary + taken_deferred:
            result.append(dict(bill_id=debt.bill_id, ordinary_amount=taken_ordinary, work_study_amount=taken_deferred))
    return (result, remaining)
