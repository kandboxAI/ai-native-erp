"""教师薪酬与工资核算请求模型（需求 84 后半段 / B-1）。

金额一律 ``Decimal``（pydantic 对 float 会丢精度）；`*_code`` 一律 ``str``（租户级字典）。
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator, model_validator

from app.db.pagination import PageParams

MAX_MONEY = Decimal("99999999.99")


def _strip(value):
    return value.strip() if isinstance(value, str) else value


# ═══════════════════════════════════════════════════════════════════════════
# 薪酬标准
# ═══════════════════════════════════════════════════════════════════════════


class SalaryStandardWrite(BaseModel):
    """教师薪酬标准。调薪语义 = 新增一条并自动关闭上一条的有效期。"""

    teacher_id: UUID
    base_salary: Decimal = Field(..., gt=0, le=MAX_MONEY, decimal_places=2, description="月薪基数；课时单价 = 本列 ÷ 当期排课课次")
    position_allowance: Decimal = Field(default=Decimal("0"), ge=0, le=MAX_MONEY, decimal_places=2, description="岗位津贴")
    performance_base: Decimal = Field(default=Decimal("0"), ge=0, le=MAX_MONEY, decimal_places=2, description="绩效基数")
    pay_cycle_code: str = Field(default="monthly", max_length=64, description="发放周期；字典 hr_pay_cycle")
    valid_from: date
    valid_to: date | None = Field(default=None, description="失效日期；留空表示持续有效")
    is_active: bool = True
    remark: str | None = Field(default=None, max_length=500)

    _strip_remark = field_validator("remark", mode="before")(_strip)

    @model_validator(mode="after")
    def _check_range(self) -> "SalaryStandardWrite":
        if self.valid_to is not None and self.valid_to < self.valid_from:
            raise ValueError("失效日期不能早于生效日期")
        return self


# ═══════════════════════════════════════════════════════════════════════════
# 考勤扣款规则
# ═══════════════════════════════════════════════════════════════════════════


class DeductRuleWrite(BaseModel):
    """考勤扣款规则。需求原文「忘打卡 3 次内不扣款，之后每次 50 元」= ``free_times`` + ``deduct_mode`` + ``deduct_amount``。"""

    rule_no: str = Field(..., min_length=1, max_length=64, description="规则编号；组织内唯一")
    rule_name: str = Field(..., min_length=1, max_length=128)
    exception_type_code: str = Field(
        ..., max_length=64,
        description="考勤异常类型；字典 hr_deduct_exception（absent/forget_punch/late/early_leave/personal_leave/sick_leave）",
    )
    deduct_mode: str = Field(
        ..., max_length=64,
        description="扣款方式；字典 hr_deduct_mode（none/fixed/per_day/per_period）",
    )
    deduct_amount: Decimal = Field(
        default=Decimal("0"), ge=0, le=MAX_MONEY, decimal_places=2,
        description="扣款额度；fixed=每次金额，per_day=每天金额，per_period 忽略此列",
    )
    free_times: int = Field(default=0, ge=0, le=999, description="免扣次数；核算周期内前 N 次不扣")
    is_active: bool = True
    remark: str | None = Field(default=None, max_length=500)

    _strip_name = field_validator("rule_name", mode="before")(_strip)
    _strip_remark = field_validator("remark", mode="before")(_strip)

    @model_validator(mode="after")
    def _check_mode(self) -> "DeductRuleWrite":
        if self.deduct_mode not in ("none", "fixed", "per_day", "per_period"):
            raise ValueError(f"不支持的扣款方式：{self.deduct_mode}")
        if self.deduct_mode == "fixed" and self.deduct_amount <= 0:
            raise ValueError("固定金额扣款必须填写大于 0 的扣款额度")
        return self


# ═══════════════════════════════════════════════════════════════════════════
# 核算
# ═══════════════════════════════════════════════════════════════════════════


class PayrollCalculateRequest(BaseModel):
    """批量核算某期间的工资。不传 ``teacher_id`` 表示核算范围内全部已配标准的教师。"""

    period_start: date
    period_end: date
    teacher_id: UUID | None = Field(default=None, description="只核算某位教师；空表示全部")
    manual_adjust_amount: Decimal = Field(
        default=Decimal("0"), ge=-MAX_MONEY, le=MAX_MONEY, decimal_places=2,
        description="手工调整额；绩效、加班等不在自动口径内的部分",
    )
    recalculate: bool = Field(
        default=False,
        description="是否覆盖重算；已有单据为「已提交 / 已通过」时一律拒绝",
    )

    @model_validator(mode="after")
    def _check_range(self) -> "PayrollCalculateRequest":
        if self.period_end < self.period_start:
            raise ValueError("核算期间结束日期不能早于开始日期")
        if (self.period_end - self.period_start).days > 62:
            raise ValueError("单次核算区间不能超过 62 天（一期按月度核算设计）")
        return self


class PayrollSheetQuery(PageParams):
    status_code: str | None = Field(default=None, max_length=64, description="字典 hr_payroll_sheet_status")
    teacher_id: UUID | None = None
    period_start: date | None = Field(default=None, description="区间起（含）")
    period_end: date | None = Field(default=None, description="区间止（含）")
    period_label: str | None = Field(default=None, max_length=64, description="如 2026-10")
    keyword: str | None = Field(default=None, max_length=128, description="工资单号或教师姓名")


class PayrollReview(BaseModel):
    approved: bool
    review_note: str | None = Field(default=None, max_length=500)

    _strip_note = field_validator("review_note", mode="before")(_strip)

    @model_validator(mode="after")
    def _need_note(self) -> "PayrollReview":
        if not self.approved and not (self.review_note or "").strip():
            raise ValueError("驳回时必须填写原因")
        return self


class SalaryStandardQuery(PageParams):
    teacher_id: UUID | None = None
    is_active: bool | None = None


__all__ = [
    "DeductRuleWrite",
    "MAX_MONEY",
    "PayrollCalculateRequest",
    "PayrollReview",
    "PayrollSheetQuery",
    "SalaryStandardQuery",
    "SalaryStandardWrite",
]