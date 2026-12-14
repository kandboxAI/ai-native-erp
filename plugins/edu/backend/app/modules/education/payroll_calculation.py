"""教师工资核算计算引擎（需求 84 后半段 / B-1）。

纯函数为主（便于测试与回归），取数与落库在 service 层。

口径（用户 2026-10-16 给定 + 按现有数据补全）
--------------------------------------------
1. **课时单价** = 月薪基数 ÷ **核算期内实际排课课次**。
   「实际」很重要：不能除以「每周固定条数」—— 那样会随学期长度、周末、调休漂移。
   实现：取已发布课表条目 → ``occurrence_dates`` 展开成实际日期（含单双周）→ 落在工作日的求和。
2. **应发** = 月薪 + 岗位津贴 + 绩效基数 + 手工调整。
3. **扣款**按规则逐条算，每条规则含**免扣次数**（如「忘打卡 3 次内不扣」）：
   - ``none``：不扣；
   - ``fixed``：``(命中次数 − 免扣次数) × 规则金额``；
   - ``per_day``：``(命中次数 − 免扣次数) × 日薪``，日薪 = 月薪 ÷ 核算期工作日数；
   - ``per_period``：``(命中次数 − 免扣次数) × 课时单价``。
4. **请假扣款**：不扣薪类型（年假/婚假/丧假/产假/公假）**不扣**；
   病假 / 事假走「按天扣」或「按课时扣」规则（``personal_leave`` / ``sick_leave``）。
5. **实发** = 应发 − 扣款（不为负：扣款封顶在应发，避免出现负工资让财务无法解释）。

每一项都产出**可读说明**（``detail``），让财务能逐条核对，也让老师申诉时有依据。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID

from app.core.exceptions import AppException

ZERO = Decimal("0")
CENT = Decimal("0.01")

# 考勤异常类型 → 字典 `hr_deduct_exception`
EXCEPTION_ABSENT = "absent"
EXCEPTION_FORGET_PUNCH = "forget_punch"
EXCEPTION_LATE = "late"
EXCEPTION_EARLY_LEAVE = "early_leave"
EXCEPTION_PERSONAL_LEAVE = "personal_leave"
EXCEPTION_SICK_LEAVE = "sick_leave"

EXCEPTION_LABELS = {
    EXCEPTION_ABSENT: "缺勤",
    EXCEPTION_FORGET_PUNCH: "忘打卡",
    EXCEPTION_LATE: "迟到",
    EXCEPTION_EARLY_LEAVE: "早退",
    EXCEPTION_PERSONAL_LEAVE: "事假",
    EXCEPTION_SICK_LEAVE: "病假",
}

DEDUCT_MODE_NONE = "none"
DEDUCT_MODE_FIXED = "fixed"
DEDUCT_MODE_PER_DAY = "per_day"
DEDUCT_MODE_PER_PERIOD = "per_period"

DEDUCT_MODE_LABELS = {
    DEDUCT_MODE_NONE: "不扣款",
    DEDUCT_MODE_FIXED: "固定金额",
    DEDUCT_MODE_PER_DAY: "按天扣",
    DEDUCT_MODE_PER_PERIOD: "按课时扣",
}

# 坐班日汇总 `edu_att_duty_daily.status_code` → 考勤异常类型
DUTY_STATUS_TO_EXCEPTION = {
    "absent": EXCEPTION_ABSENT,
    "forget_punch": EXCEPTION_FORGET_PUNCH,
    "late": EXCEPTION_LATE,
    "early_leave": EXCEPTION_EARLY_LEAVE,
}

# 需与 `teacher_leave_service.PAID_LEAVE_TYPES` 保持一致（不扣薪的请假类型）
PAID_LEAVE_TYPE_CODES = frozenset({"annual", "marriage", "bereavement", "maternity", "official"})
# 需要扣薪的请假类型 → 异常类型
DEDUCTED_LEAVE_TYPE_TO_EXCEPTION = {
    "personal": EXCEPTION_PERSONAL_LEAVE,
    "sick": EXCEPTION_SICK_LEAVE,
}


def money(value: Decimal | None) -> Decimal:
    return Decimal(str(value if value is not None else 0))


def quantize_money(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding="ROUND_HALF_UP")


def working_days(start: date, end: date) -> int:
    """区间内的工作日数（周一~周五）。学校不上课也不发薪的周末不计。

    ⚠️ **一期只排除周末，未接法定节假日日历**（国庆、春节等调休）。
    学校作息安排（``edu_att_duty_rule`` 之类）目前也没有节假日表可依赖。
    影响：核算期含长假时，应出勤天数偏多 ⇒ 日薪偏高 ⇒ 按天扣款偏少；
    且未到岗的长假会被记成缺勤。这是**已知缺口**，
    二期接入学校校历/节假日表后此处改为按校历判定。
    规避方式：财务在核算后用「手工调整额」修正，或把核算区间拆到不含长假的月份。
    """
    if end < start:
        return 0
    total = 0
    current = start
    while current <= end:
        if current.isoweekday() < 6:
            total += 1
        current += timedelta(days=1)
    return total


@dataclass(slots=True)
class DeductionInput:
    """一条扣款规则的计算输入（规则本体 + 本期命中次数）。"""

    rule_id: UUID
    rule_no: str
    rule_name: str
    exception_type_code: str
    deduct_mode: str
    deduct_amount: Decimal
    free_times: int
    occurrence_count: Decimal
    # 可读的命中说明，如「缺勤 2 天、忘打卡 5 次」
    occurrence_note: str = ""


@dataclass(slots=True)
class DeductionResult:
    """一条扣款规则的计算结果。"""

    rule_id: UUID
    rule_no: str
    rule_name: str
    exception_type_code: str
    occurrence_count: Decimal
    free_count: Decimal
    deduct_mode: str
    unit_amount: Decimal
    amount: Decimal
    detail: str

    def as_dict(self) -> dict[str, Any]:
        return {
            "rule_id": str(self.rule_id),
            "rule_no": self.rule_no,
            "rule_name": self.rule_name,
            "exception_type_code": self.exception_type_code,
            "exception_label": EXCEPTION_LABELS.get(self.exception_type_code, self.exception_type_code),
            "occurrence_count": float(self.occurrence_count),
            "free_count": float(self.free_count),
            "deduct_mode": self.deduct_mode,
            "deduct_mode_label": DEDUCT_MODE_LABELS.get(self.deduct_mode, self.deduct_mode),
            "unit_amount": float(self.unit_amount),
            "amount": float(self.amount),
            "detail": self.detail,
        }


@dataclass(slots=True)
class PayrollCalculation:
    """一名教师一个核算期间的完整计算结果。"""

    period_start: date
    period_end: date
    period_label: str
    base_salary: Decimal = ZERO
    position_allowance: Decimal = ZERO
    performance_base: Decimal = ZERO
    manual_adjust_amount: Decimal = ZERO
    period_count: Decimal = ZERO
    period_price: Decimal = ZERO
    duty_days: Decimal = ZERO
    absent_days: Decimal = ZERO
    leave_days: Decimal = ZERO
    unpaid_leave_days: Decimal = ZERO
    forget_punch_times: int = 0
    deductions: list[DeductionResult] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def gross_amount(self) -> Decimal:
        return quantize_money(
            money(self.base_salary) + money(self.position_allowance)
            + money(self.performance_base) + money(self.manual_adjust_amount)
        )

    @property
    def deduct_amount(self) -> Decimal:
        return quantize_money(sum((item.amount for item in self.deductions), ZERO))

    @property
    def net_amount(self) -> Decimal:
        # 扣款封顶在应发：出现负工资财务无法解释、老师也无法申诉
        return max(ZERO, quantize_money(self.gross_amount - self.deduct_amount))

    def as_dict(self) -> dict[str, Any]:
        return {
            "period_start": self.period_start.isoformat(),
            "period_end": self.period_end.isoformat(),
            "period_label": self.period_label,
            "base_salary": float(self.base_salary),
            "position_allowance": float(self.position_allowance),
            "performance_base": float(self.performance_base),
            "manual_adjust_amount": float(self.manual_adjust_amount),
            "period_count": float(self.period_count),
            "period_price": float(self.period_price),
            "duty_days": float(self.duty_days),
            "absent_days": float(self.absent_days),
            "leave_days": float(self.leave_days),
            "unpaid_leave_days": float(self.unpaid_leave_days),
            "forget_punch_times": self.forget_punch_times,
            "gross_amount": float(self.gross_amount),
            "deduct_amount": float(self.deduct_amount),
            "net_amount": float(self.net_amount),
            "deductions": [item.as_dict() for item in self.deductions],
            "warnings": self.warnings,
        }


def period_label_of(start: date, end: date) -> str:
    """核算期间标签：同月 → ``2026-10``；跨月 → ``2026-10-01~2026-10-15``。"""
    if start.year == end.year and start.month == end.month:
        return f"{start.year}-{start.month:02d}"
    return f"{start.isoformat()}~{end.isoformat()}"


def calculate_period_price(base_salary: Decimal, period_count: Decimal) -> Decimal:
    """课时单价 = 月薪 ÷ 实际排课课次；课次为 0 时返回 0 并由调用方给出警告。"""
    salary = money(base_salary)
    count = money(period_count)
    if count <= ZERO:
        return Decimal("0.0000")
    return (salary / count).quantize(Decimal("0.0001"), rounding="ROUND_HALF_UP")


def calculate_daily_wage(base_salary: Decimal, duty_days: int) -> Decimal:
    """日薪 = 月薪 ÷ 核算期工作日数。"""
    if duty_days <= 0:
        return Decimal("0.0000")
    return (money(base_salary) / Decimal(duty_days)).quantize(Decimal("0.0001"), rounding="ROUND_HALF_UP")


def apply_deduction(
    data: DeductionInput,
    *,
    period_price: Decimal,
    daily_wage: Decimal,
) -> DeductionResult:
    """按一条规则计算扣款（纯函数）。

    **免扣次数**先从命中次数里扣掉，剩下的才计金额 —— 这是「忘打卡 3 次内不扣，
    之后每次 50 元」这条需求的核心。
    """
    label = EXCEPTION_LABELS.get(data.exception_type_code, data.exception_type_code)
    hits = money(data.occurrence_count)
    free = min(hits, Decimal(max(0, data.free_times)))
    chargeable = max(ZERO, hits - free)

    if data.deduct_mode == DEDUCT_MODE_NONE or chargeable <= ZERO:
        note = f"{label} {data.occurrence_note or (_fmt_count(hits) + ' 次')}"
        if free > ZERO:
            note += f"，免扣 {data.free_times} 次"
        return DeductionResult(
            rule_id=data.rule_id,
            rule_no=data.rule_no,
            rule_name=data.rule_name,
            exception_type_code=data.exception_type_code,
            occurrence_count=hits,
            free_count=free,
            deduct_mode=data.deduct_mode,
            unit_amount=money(data.deduct_amount),
            amount=ZERO,
            detail=f"{note}，本项不扣款",
        )

    if data.deduct_mode == DEDUCT_MODE_PER_PERIOD:
        unit = money(period_price)
        amount = quantize_money(chargeable * unit)
        unit_text = f"课时单价 {_fmt(unit)} 元"
    elif data.deduct_mode == DEDUCT_MODE_PER_DAY:
        unit = money(daily_wage)
        amount = quantize_money(chargeable * unit)
        unit_text = f"日薪 {_fmt(unit)} 元"
    else:  # fixed
        unit = money(data.deduct_amount)
        amount = quantize_money(chargeable * unit)
        unit_text = f"每次 {_fmt(unit)} 元"

    detail = f"{label} {data.occurrence_note or (_fmt_count(hits) + ' 次')}"
    if free > ZERO:
        detail += f"，免扣 {data.free_times} 次"
    detail += f"，实际扣 {_fmt_count(chargeable)} 次 × {unit_text} = {_fmt(amount)} 元"
    return DeductionResult(
        rule_id=data.rule_id,
        rule_no=data.rule_no,
        rule_name=data.rule_name,
        exception_type_code=data.exception_type_code,
        occurrence_count=hits,
        free_count=free,
        deduct_mode=data.deduct_mode,
        unit_amount=unit,
        amount=amount,
        detail=detail,
    )


def build_period_price_or_warn(calculation: PayrollCalculation) -> PayrollCalculation:
    """课时单价为 0（当期无排课）时给警告，避免「算出 0 元工资」却无人察觉。"""
    if calculation.period_count <= ZERO:
        calculation.warnings.append(
            "核算期内没有排课记录，课时单价按 0 计；"
            "若该教师本期实际有课，请先发布课表或手工调整应发金额"
        )
        calculation.period_price = Decimal("0.0000")
    else:
        calculation.period_price = calculate_period_price(
            calculation.base_salary, calculation.period_count
        )
    return calculation


def split_leave_days(leave_rows, period_start: date, period_end: date) -> tuple[Decimal, Decimal, list[date]]:
    """把已批准请假拆成「应扣薪天数」与「不扣薪天数」。

    ``leave_rows`` 每项需有 ``leave_type_code`` / ``from_at`` / ``to_at``。
    按「请假区间 ∩ **核算区间**」逐日展开并**按天去重**：两段请假重叠时不重复扣款。

    ⚠️ 核算区间必须显式传入：``teacher_leave_service.approved_leave_rows`` 只返回
    请假本身的 ``from_at`` / ``to_at``，**不含核算期间**，
    从行里取 ``period_start`` 会 KeyError（这条链路一旦有请假就必崩）。
    """
    charged_days: set[date] = set()
    unpaid_days: set[date] = set()
    for row in leave_rows:
        # from_at / to_at 是 datetime（库里就是），但允许传 date（纯计算场景/单测）
        from_at = row["from_at"]
        to_at = row["to_at"]
        first = max(from_at.date() if isinstance(from_at, datetime) else from_at, period_start)
        last = min(to_at.date() if isinstance(to_at, datetime) else to_at, period_end)
        current = first
        while current <= last:
            if current.isoweekday() < 6:
                if row["leave_type_code"] in PAID_LEAVE_TYPE_CODES:
                    unpaid_days.add(current)
                else:
                    charged_days.add(current)
            current = current + timedelta(days=1)
    # 同一天既是扣薪又是不扣薪（不该出现，但数据脏时以不扣薪为准，避免多扣）
    charged_days -= unpaid_days
    return Decimal(len(charged_days)), Decimal(len(unpaid_days)), sorted(charged_days)


def validate_standard(payload) -> None:
    """薪酬标准的业务校验（schema 层之外的兜底）。"""
    if money(payload.base_salary) <= ZERO:
        raise AppException("月薪基数必须大于 0")
    if payload.valid_to is not None and payload.valid_to < payload.valid_from:
        raise AppException("失效日期不能早于生效日期")


def validate_rule(payload) -> None:
    """扣款规则的业务校验。"""
    if payload.deduct_mode not in DEDUCT_MODE_LABELS:
        raise AppException(f"不支持的扣款方式：{payload.deduct_mode}")
    if payload.deduct_mode == DEDUCT_MODE_FIXED and money(payload.deduct_amount) <= ZERO:
        raise AppException("固定金额扣款必须填写大于 0 的扣款额度")
    if payload.free_times < 0:
        raise AppException("免扣次数不能为负数")


def _fmt(value: Decimal | float | int) -> str:
    return f"{money(Decimal(str(value))):.2f}".rstrip("0").rstrip(".")


def _fmt_count(value: Decimal | float | int) -> str:
    """数量文案，如「5 次」「2 天」。调用方负责补具体单位。"""
    return f"{money(value):g}"


__all__ = [
    "DEDUCT_MODE_FIXED",
    "DEDUCT_MODE_LABELS",
    "DEDUCT_MODE_NONE",
    "DEDUCT_MODE_PER_DAY",
    "DEDUCT_MODE_PER_PERIOD",
    "DEDUCTED_LEAVE_TYPE_TO_EXCEPTION",
    "DEDUCT_MODE_PER_DAY",
    "DUTY_STATUS_TO_EXCEPTION",
    "DeductionInput",
    "DeductionResult",
    "EXCEPTION_ABSENT",
    "EXCEPTION_EARLY_LEAVE",
    "EXCEPTION_FORGET_PUNCH",
    "EXCEPTION_LABELS",
    "EXCEPTION_LATE",
    "EXCEPTION_PERSONAL_LEAVE",
    "EXCEPTION_SICK_LEAVE",
    "PAID_LEAVE_TYPE_CODES",
    "PayrollCalculation",
    "apply_deduction",
    "build_period_price_or_warn",
    "calculate_daily_wage",
    "calculate_period_price",
    "money",
    "period_label_of",
    "quantize_money",
    "split_leave_days",
    "validate_rule",
    "validate_standard",
    "working_days",
]