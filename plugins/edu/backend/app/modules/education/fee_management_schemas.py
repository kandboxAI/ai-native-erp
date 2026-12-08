"""第一阶段收费契约：固定期间金额，不包含按请假或校历自动折算。"""
from app.framework.datetime_local import local_now
from datetime import date, datetime
from decimal import Decimal
from uuid import UUID
from typing import Literal

from pydantic import BaseModel, Field, model_validator, field_validator
from app.db.pagination import PageParams

Amount = Decimal


class StudentFeeQuery(PageParams):
    grade_level: int | None = Field(default=None, ge=1, le=3)
    keyword: str | None = Field(default=None, max_length=128)
    class_id: UUID | None = None
    year_month: str | None = Field(default=None, pattern=r"^\d{4}-(0[1-9]|1[0-2])$")
    only_arrears: bool = False


class PlanWaiverRule(BaseModel):
    fee_item_id: UUID
    audience_key: Literal['treatment', 'work_study', 'day', 'boarding'] = 'treatment'
    treatment_group_id: UUID | None = None
    method_key: Literal['amount', 'percent', 'full']
    value: Decimal = Field(default=Decimal('0'), ge=0, max_digits=18, decimal_places=2)
    reason: str = Field(min_length=1, max_length=500)

    @model_validator(mode='after')
    def validate_rule(self):
        if (self.audience_key == 'treatment') != (self.treatment_group_id is not None):
            raise ValueError('待遇名单范围须选择待遇名单；档案范围无需选择待遇名单')
        if not self.reason.strip():
            raise ValueError('请填写减免原因')
        if self.method_key != 'full' and self.value <= 0:
            raise ValueError('减免金额或比例须大于零')
        if self.method_key == 'percent' and self.value > 100:
            raise ValueError('减免比例不能超过100%')
        if self.method_key == 'full' and self.value != 0:
            raise ValueError('全免无需填写金额或比例')
        return self


class PlanRename(BaseModel):
    plan_name: str = Field(min_length=1, max_length=128)

    @field_validator('plan_name')
    @classmethod
    def clean_name(cls, value):
        if not value.strip():
            raise ValueError('计划名称不能为空')
        return value.strip()


class PlanCreate(BaseModel):
    org_id: UUID
    plan_name: str = Field(min_length=1, max_length=128)
    valid_from: date
    valid_to: date
    standard_ids: list[UUID] = Field(min_length=1, max_length=200)
    student_ids: list[UUID] = Field(default_factory=list, max_length=5000)
    class_ids: list[UUID] = Field(default_factory=list, max_length=200)
    grade_level: int | None = Field(default=None, ge=1, le=20)
    cohort: int | None = Field(default=None, ge=1900, le=2200)
    pricing_grade_level: int | None = Field(default=None, ge=1, le=20)
    is_preview: bool = True
    is_scope_derived: bool = False
    waiver_rules: list[PlanWaiverRule] = Field(default_factory=list, max_length=100)

    @model_validator(mode="after")
    def dates(self):
        if self.valid_to <= self.valid_from or self.valid_to.year - self.valid_from.year > 10:
            raise ValueError("计划结束日须晚于开始日，且跨度不超过十年")
        if len(set(self.standard_ids)) != len(self.standard_ids):
            raise ValueError("收费标准不能重复")
        keys = [(r.fee_item_id, r.audience_key, r.treatment_group_id) for r in self.waiver_rules]
        if len(set(keys)) != len(keys):
            raise ValueError('同一收费项目和待遇名单不能重复设置减免规则')
        return self


class ArrangementUpdate(BaseModel):
    amount: Amount = Field(ge=0, max_digits=18, decimal_places=2)
    waiver_amount: Amount = Field(default=Decimal("0"), ge=0, max_digits=18, decimal_places=2)
    deferred_amount: Amount = Field(default=Decimal("0"), ge=0, max_digits=18, decimal_places=2)
    deferred_until: date | None = None
    is_work_study: bool = False
    reason: str = Field(min_length=1, max_length=1000)
    is_applicable: bool = True

    @model_validator(mode="after")
    def amounts(self):
        if self.waiver_amount > self.amount or self.deferred_amount > self.amount - self.waiver_amount:
            raise ValueError("减免不能超过原价，缓缴不能超过减免后金额")
        if self.deferred_amount and not self.deferred_until:
            raise ValueError("缓缴须填写截止日期")
        if not self.is_applicable and (self.waiver_amount or self.deferred_amount):
            raise ValueError("不适用收费项目无需填写减免或缓缴")
        return self


class IssueDeferralRule(BaseModel):
    audience_key: Literal['work_study','treatment']
    treatment_group_id: UUID | None = None
    deferred_until: date
    reason: str = Field(min_length=1,max_length=1000)

    @model_validator(mode='after')
    def validate_rule(self):
        if (self.audience_key=='treatment') != (self.treatment_group_id is not None):raise ValueError('缓缴对象为特殊待遇名单时请选择名单')
        self.reason=self.reason.strip()
        if not self.reason:raise ValueError('请填写缓缴核定原因')
        return self


class IssuePeriod(BaseModel):
    deferrals: list[IssueDeferralRule] = Field(default_factory=list,max_length=100)
    period_label: str | None = Field(default=None,max_length=128)
    arrangement_ids: list[UUID] = Field(default_factory=list, max_length=50000)
    service_month: date | None = None
    plan_id: UUID
    on_date: date = Field(description="选择需要出账的计费期间内任一天")
    bill_date: date
    due_date: date
    student_ids: list[UUID] = Field(default_factory=list, max_length=5000)
    class_ids: list[UUID] = Field(default_factory=list, max_length=200)
    is_preview: bool = True

    @model_validator(mode="after")
    def dates(self):
        if self.due_date < self.bill_date:
            raise ValueError("缴费期限不能早于出账日期")
        if any(rule.deferred_until<self.due_date for rule in self.deferrals):raise ValueError('缓缴截止日不能早于本次缴费截止日')
        keys=[(r.audience_key,r.treatment_group_id) for r in self.deferrals]
        if len(keys)!=len(set(keys)):raise ValueError('同一缓缴对象不能重复设置')
        return self


class Allocation(BaseModel):
    bill_line_id: UUID
    amount: Amount = Field(gt=0, max_digits=18, decimal_places=2)


class Checkout(BaseModel):
    student_id: UUID
    request_id: UUID = Field(description="客户端动作标识；重试复用，防止重复登记")
    amount: Amount = Field(ge=0, max_digits=18, decimal_places=2, description="本次新收金额")
    prepaid_amount: Amount = Field(default=Decimal("0"), ge=0, max_digits=18, decimal_places=2)
    items: list[Allocation] = Field(default_factory=list, max_length=500)
    pay_method_code: str = Field(default="wechat", max_length=64)
    channel_trade_no: str | None = Field(default=None, max_length=128)
    payer_name: str | None = Field(default=None, max_length=128)
    paid_at: datetime | None = None
    is_surplus_retained: bool = Field(default=False, description="明确将未分配的新收款留为预收")

    @field_validator("paid_at")
    @classmethod
    def aware_payment_time(cls, value):
        if value is not None and (value.tzinfo is None or value.utcoffset() is None):
            raise ValueError("到账时间须包含时区")
        return value

    @model_validator(mode="after")
    def check(self):
        if self.amount + self.prepaid_amount <= 0:
            raise ValueError("请填写新收或预收抵扣金额")
        if len({x.bill_line_id for x in self.items}) != len(self.items):
            raise ValueError("缴费项目不能重复")
        total = sum((x.amount for x in self.items), Decimal("0"))
        if total > self.amount + self.prepaid_amount or self.prepaid_amount > total:
            raise ValueError("项目分配不得超过可用资金，预收抵扣不得超过本次支付账单金额")
        if total < self.amount + self.prepaid_amount and not self.is_surplus_retained:
            raise ValueError("新收金额超过本次支付账单，请明确选择剩余款项留为预收")
        return self


class RefundCreate(BaseModel):
    student_id: UUID
    payment_id: UUID
    bill_line_id: UUID | None = None
    amount: Amount = Field(gt=0, max_digits=18, decimal_places=2)
    reason: str = Field(min_length=1, max_length=1000)
    refund_method_code: str = Field(default="wechat", max_length=64)
    is_receivable_reduced: bool = Field(default=False, description="完成退款同时减少该项目应收")


class RefundFinish(BaseModel):
    refund_id: UUID


class ArrangementEnd(BaseModel):
    valid_to: date
    reason: str = Field(min_length=1, max_length=1000)


class DeferralCreate(BaseModel):
    student_id: UUID
    bill_line_id: UUID
    amount: Amount = Field(ge=0, max_digits=18, decimal_places=2)
    deferred_until: date | None = None
    is_work_study: bool = False
    reason: str = Field(min_length=1, max_length=1000)

    @model_validator(mode="after")
    def dates(self):
        if self.amount and (not self.deferred_until or self.deferred_until < local_now().date()):
            raise ValueError("缓缴须填写尚未到期的截止日期")
        return self


class LineAdjustment(BaseModel):
    student_id: UUID
    bill_line_id: UUID
    amount: Amount = Field(gt=0, max_digits=18, decimal_places=2)
    reason: str = Field(min_length=1, max_length=1000)


class PlanWithdraw(BaseModel):
    batch_id: UUID | None = Field(default=None, description="空表示本计划全部历史未分批出账，不能推断旧出账批次")
    reason: str = Field(min_length=1, max_length=1000)
    is_preview: bool = True

    @field_validator("reason")
    @classmethod
    def clean_reason(cls, value):
        value = value.strip()
        if not value:
            raise ValueError("请填写撤回原因")
        return value
