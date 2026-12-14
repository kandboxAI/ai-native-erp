"""应收与计费（``ar``，L2）请求模型：只做字段与格式校验，业务规则在 ``service``。

约定：
1. ``*_code`` 一律用 ``str`` 承载，**不写死枚举**。字典 ``ar_account_type``、``ar_fee_item_type``、
   ``ar_billing_cycle``、``ar_source_type``、``ar_adjustment_type``、``ar_pay_method`` 是**租户级**字典，
   行业（教育、养老、物业…）开通时会追加取值；用 ``Literal`` 会挡住扩展（见 ar-billing-design §7、规范 §8）。
   全局字典的取值（如 ``ar_price_model``、``ar_charge_status``、``ar_bill_status``）已在数据库/字典层约束，
   此处同样不过度校验，避免两处真源。
2. 金额 ``numeric(18,2)``、单价与数量 ``numeric(18,4)``，用 ``Decimal`` 承载，禁止 ``float``。
3. 本模块**不出现行业概念**：没有学生、班级、学期等字段；它们由 L3 扩展表承载。
"""

from datetime import date, datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, model_validator

from app.db.pagination import PageParams

MAX_AMOUNT = Decimal("9999999999999999.99")

# ═══════════════════════════════════════════════════════════════════════════
# 收费账户 ar_account
# ═══════════════════════════════════════════════════════════════════════════


class AccountBase(BaseModel):
    """账户的可写字段。``party_id`` 指向 L1 主体 ``md_party``，学生只是其中一种主体。"""

    account_name: str = Field(min_length=1, max_length=128, description="账户名称")
    account_type_code: str = Field(max_length=64, description="账户类型；字典 ar_account_type")
    party_id: UUID = Field(description="账户主体（服务对象）")
    bill_to_party_id: UUID | None = Field(default=None, description="账单抬头方；空表示与主体相同")
    default_payer_party_id: UUID | None = Field(default=None, description="默认付款人（家长、子女、上级单位）")
    currency_code: str = Field(default="CNY", max_length=64, description="币种；字典 md_currency")
    payment_term_code: str | None = Field(default=None, max_length=64, description="付款条件；字典 ar_payment_term")
    bill_cycle_day: int | None = Field(default=None, ge=1, le=28, description="出账日，1～28")
    credit_limit: Decimal | None = Field(default=None, ge=0, le=MAX_AMOUNT, description="信用额度")
    status_code: str = Field(default="active", max_length=64, description="账户状态；字典 ar_account_status")
    opened_on: date = Field(description="开户日期")
    closed_on: date | None = Field(default=None, description="销户日期")


class AccountCreate(AccountBase):
    # 户号可留空，由服务层按规则生成（教育侧默认取学号）
    account_no: str | None = Field(default=None, min_length=1, max_length=64, description="账户编号/户号；空表示自动生成")


class AccountUpdate(AccountBase):
    pass


class AccountQuery(PageParams):
    status_code: str | None = Field(default=None, max_length=64)
    account_type_code: str | None = Field(default=None, max_length=64)
    party_id: UUID | None = None
    keyword: str | None = Field(default=None, max_length=128, description="匹配户号或账户名称")
    include_closed: bool = Field(default=False, description="是否包含已销户账户")


# ═══════════════════════════════════════════════════════════════════════════
# 收费项目 ar_fee_item
# ═══════════════════════════════════════════════════════════════════════════


class FeeItemBase(BaseModel):
    item_name: str = Field(min_length=1, max_length=128, description="项目名称")
    item_type_code: str = Field(max_length=64, description="项目类型；字典 ar_fee_item_type")
    unit_code: str | None = Field(default=None, max_length=64, description="计量单位；字典 md_unit")
    is_refundable: bool = Field(default=False, description="是否可退")
    is_deposit: bool = Field(default=False, description="是否押金；押金不计入收入")
    default_tax_rate: Decimal | None = Field(default=None, ge=0, le=1, description="默认税率；预留")
    is_active: bool = Field(default=True, description="是否启用")


class FeeItemCreate(FeeItemBase):
    item_no: str | None = Field(default=None, min_length=1, max_length=64, description="项目编号；空表示自动生成")


class FeeItemUpdate(FeeItemBase):
    pass


class FeeItemQuery(PageParams):
    item_type_code: str | None = Field(default=None, max_length=64)
    is_active: bool | None = None
    keyword: str | None = Field(default=None, max_length=128, description="匹配项目编号或名称")


# ═══════════════════════════════════════════════════════════════════════════
# 收费标准 ar_fee_standard
# ═══════════════════════════════════════════════════════════════════════════


class FeeStandardBase(BaseModel):
    fee_item_id: UUID
    standard_name: str = Field(min_length=1, max_length=128, description="标准名称，如“2026 级计算机专业学费”")
    price_model_code: str = Field(default="flat", max_length=64, description="计价方式；字典 ar_price_model")
    unit_price: Decimal = Field(ge=0, le=MAX_AMOUNT, description="单价；flat 时即为金额")
    currency_code: str = Field(default="CNY", max_length=64, description="币种；字典 md_currency")
    billing_cycle_code: str = Field(max_length=64, description="计费周期；字典 ar_billing_cycle")
    valid_from: date = Field(description="生效日期")
    valid_to: date | None = Field(default=None, description="失效日期")

    @model_validator(mode="after")
    def _check_validity(self):
        if self.valid_to is not None and self.valid_to <= self.valid_from:
            raise ValueError("失效日期必须晚于生效日期")
        return self


class FeeStandardCreate(FeeStandardBase):
    pass


class FeeStandardUpdate(FeeStandardBase):
    pass


class FeeStandardQuery(PageParams):
    fee_item_id: UUID | None = None
    billing_cycle_code: str | None = Field(default=None, max_length=64)
    valid_on: date | None = Field(default=None, description="只看在指定日期生效的标准")
    keyword: str | None = Field(default=None, max_length=128, description="匹配标准名称")


# ═══════════════════════════════════════════════════════════════════════════
# 计费明细 ar_charge
# ═══════════════════════════════════════════════════════════════════════════


class ChargeInput(BaseModel):
    """一条待生成的计费明细。``amount`` 留空时由服务层按 ``quantity × unit_price`` 计算。"""

    account_id: UUID
    fee_item_id: UUID
    fee_standard_id: UUID | None = None
    description: str | None = Field(default=None, max_length=255)
    quantity: Decimal = Field(default=Decimal("1"), gt=0, description="数量")
    unit_price: Decimal = Field(ge=0, le=MAX_AMOUNT, description="单价；快照")
    amount: Decimal | None = Field(default=None, ge=0, le=MAX_AMOUNT, description="金额；空表示按数量×单价计算")
    currency_code: str = Field(default="CNY", max_length=64)
    charge_date: date = Field(description="计费日期；业务发生日")
    service_start: date | None = None
    service_end: date | None = Field(default=None, description="服务结束日；左闭右开")
    source_type_code: str = Field(max_length=64, description="来源类型；字典 ar_source_type")
    source_id: UUID | None = Field(default=None, description="来源单据；多态引用")
    source_line_id: UUID | None = Field(default=None, description="来源明细；多态引用")


class ChargeBatchCreate(BaseModel):
    """批量生成计费明细；按（来源类型、来源单据、来源明细、收费项目）幂等。"""

    charges: list[ChargeInput] = Field(min_length=1, max_length=1000)


class ChargeQuery(PageParams):
    account_id: UUID | None = None
    fee_item_id: UUID | None = None
    status_code: str | None = Field(default=None, max_length=64)
    source_type_code: str | None = Field(default=None, max_length=64)
    source_id: UUID | None = None
    charge_date_start: date | None = None
    charge_date_end: date | None = None


# ═══════════════════════════════════════════════════════════════════════════
# 账单 ar_bill / 账单明细 ar_bill_line
# ═══════════════════════════════════════════════════════════════════════════


class BillGenerate(BaseModel):
    """出账：把待出账的计费明细合并成账单。

    ``charge_ids`` 与 ``account_ids`` 至少给一个；给 ``account_ids`` 时由 L2 取其名下全部待出账明细。
    """

    charge_ids: list[UUID] | None = Field(default=None, max_length=2000)
    account_ids: list[UUID] | None = Field(default=None, max_length=2000)
    bill_date: date = Field(description="出账日期")
    due_date: date | None = Field(default=None, description="应缴日期；空表示按付款条件计算或不定")
    period_start: date | None = None
    period_end: date | None = Field(default=None, description="左闭右开")
    period_label: str | None = Field(default=None, max_length=64, description="如“2026-2027 学年第一学期”")
    apply_prepaid: bool = Field(
        default=False,
        description="出账时是否用账户下的预收款自动抵扣（ar-billing-design §5.4，行业可配置）",
    )

    @model_validator(mode="after")
    def _require_scope(self):
        if not self.charge_ids and not self.account_ids:
            raise ValueError("charge_ids 与 account_ids 至少提供一个")
        return self


class BillVoid(BaseModel):
    reason: str = Field(min_length=1, max_length=500, description="作废原因")


class PaymentVoid(BaseModel):
    reason: str | None = Field(default=None, max_length=500, description="作废原因")


class BillQuery(PageParams):
    account_id: UUID | None = None
    party_id: UUID | None = None
    status_code: str | None = Field(default=None, max_length=64)
    period_start: date | None = Field(default=None, description="只看计费周期与给定区间有交集的账单")
    period_end: date | None = None
    bill_date_start: date | None = None
    bill_date_end: date | None = None
    only_arrears: bool = Field(default=False, description="只看未结清（余额 > 0）")
    keyword: str | None = Field(default=None, max_length=128, description="匹配账单号")


# ═══════════════════════════════════════════════════════════════════════════
# 账单调整 ar_adjustment
# ═══════════════════════════════════════════════════════════════════════════


class AdjustmentCreate(BaseModel):
    bill_line_id: UUID
    adjustment_type_code: str = Field(max_length=64, description="调整类型；字典 ar_adjustment_type")
    amount: Decimal = Field(gt=0, le=MAX_AMOUNT, description="调整金额，正数表示减少应收")
    reason: str | None = Field(default=None, max_length=2000, description="原因；敏感：个人")


class ApprovalDecision(BaseModel):
    """调整/退费的审批结论（审批实例由 workflow 维护）。"""

    approve: bool = Field(description="通过为 true，驳回为 false")
    note: str | None = Field(default=None, max_length=500, description="审批意见")


class AdjustmentQuery(PageParams):
    bill_line_id: UUID | None = None
    status_code: str | None = Field(default=None, max_length=64)
    adjustment_type_code: str | None = Field(default=None, max_length=64)


# ═══════════════════════════════════════════════════════════════════════════
# 收款 ar_payment / 收款分配 ar_payment_allocation
# ═══════════════════════════════════════════════════════════════════════════


class AllocationInput(BaseModel):
    """手工指定分配；不给时由服务层按 §5.4 顺序自动分配。"""

    bill_line_id: UUID
    amount: Decimal = Field(gt=0, le=MAX_AMOUNT)


class PaymentCreate(BaseModel):
    account_id: UUID
    amount: Decimal = Field(gt=0, le=MAX_AMOUNT, description="收款金额")
    pay_method_code: str = Field(max_length=64, description="缴费方式；字典 ar_pay_method")
    currency_code: str = Field(default="CNY", max_length=64)
    paid_at: datetime | None = Field(default=None, description="到账时间；空表示当前时间")
    payer_party_id: UUID | None = Field(default=None, description="实际付款人（家长代付）")
    payer_name: str | None = Field(default=None, max_length=128, description="付款人名称；敏感：个人")
    channel_trade_no: str | None = Field(default=None, max_length=128, description="第三方交易号，防重复入账")
    allocations: list[AllocationInput] | None = Field(default=None, max_length=500, description="手工分配明细")
    auto_allocate: bool = Field(default=True, description="未给 allocations 时是否自动分配到未结清明细")


class PaymentAllocate(BaseModel):
    """登记后手工核销：把收款的预收余额分配到指定账单明细。"""

    items: list[AllocationInput] = Field(min_length=1, max_length=500, description="核销明细")


class PaymentQuery(PageParams):
    account_id: UUID | None = None
    payer_party_id: UUID | None = None
    status_code: str | None = Field(default=None, max_length=64)
    pay_method_code: str | None = Field(default=None, max_length=64)
    paid_at_start: datetime | None = None
    paid_at_end: datetime | None = None
    only_unallocated: bool = Field(default=False, description="只看还有预收余额的收款")
    keyword: str | None = Field(default=None, max_length=128, description="匹配收款编号或第三方交易号")


# ═══════════════════════════════════════════════════════════════════════════
# 退费 ar_refund
# ═══════════════════════════════════════════════════════════════════════════


class RefundCreate(BaseModel):
    account_id: UUID
    payment_id: UUID = Field(description="原收款")
    bill_line_id: UUID | None = Field(default=None, description="账单明细；退回预收款或押金时留空")
    amount: Decimal = Field(gt=0, le=MAX_AMOUNT, description="退费金额")
    refund_method_code: str | None = Field(default=None, max_length=64, description="退款方式；字典 ar_pay_method")
    reason: str | None = Field(default=None, max_length=2000, description="原因；敏感：个人")
    is_receivable_reduced: bool = False


class RefundQuery(PageParams):
    account_id: UUID | None = None
    payment_id: UUID | None = None
    status_code: str | None = Field(default=None, max_length=64)
    refunded_at_start: datetime | None = None
    refunded_at_end: datetime | None = None
    # 需求 86 收尾：退费记录页的关键字框（通用列表页恒有一个关键字输入，
    # 没有它会出现「框能填但不生效」），模糊匹配退费编号与退费原因。
    keyword: str | None = Field(default=None, max_length=128, description="退费编号或原因")


# ═══════════════════════════════════════════════════════════════════════════
# L2 统计（不含行业维度；教育维度的报表由 L3 教育模块提供）
# ═══════════════════════════════════════════════════════════════════════════


class ReceivableQuery(BaseModel):
    """应收/实收/欠费统计，按账单计费周期过滤（R-FEE-05）。"""

    period_start: date | None = None
    period_end: date | None = None
    currency_code: str | None = Field(default=None, max_length=64)


class BillStatusSummary(BaseModel):
    total: int = 0
    draft: int = 0
    unpaid: int = 0
    partially_paid: int = 0
    paid: int = 0
    waived: int = 0
    refunded: int = 0
    voided: int = 0


class ReceivableSummary(BaseModel):
    """金额汇总口径见 ar-billing-design §5.1。"""

    bill_count: int = 0
    total_amount: Decimal = Field(default=Decimal("0"))
    adjusted_amount: Decimal = Field(default=Decimal("0"))
    paid_amount: Decimal = Field(default=Decimal("0"))
    balance_amount: Decimal = Field(default=Decimal("0"))
    unallocated_amount: Decimal = Field(default=Decimal("0"), description="预收余额（收款未分配部分）")


__all__ = [
    "AccountBase", "AccountCreate", "AccountUpdate", "AccountQuery",
    "FeeItemBase", "FeeItemCreate", "FeeItemUpdate", "FeeItemQuery",
    "FeeStandardBase", "FeeStandardCreate", "FeeStandardUpdate", "FeeStandardQuery",
    "ChargeInput", "ChargeBatchCreate", "ChargeQuery",
    "BillGenerate", "BillVoid", "PaymentVoid", "BillQuery",
    "AdjustmentCreate", "AdjustmentQuery", "ApprovalDecision",
    "AllocationInput", "PaymentCreate", "PaymentQuery",
    "RefundCreate", "RefundQuery",
    "ReceivableQuery", "BillStatusSummary", "ReceivableSummary",
]
