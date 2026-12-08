"""应收与计费（L2）表模型：ar_account、ar_fee_item、ar_fee_standard、ar_charge、ar_bill、ar_bill_line、
ar_adjustment、ar_payment、ar_payment_allocation、ar_refund。

设计见 docs/foundation-platform/ar-billing-design.md。本层不出现任何行业概念；行业维度（如学生、学期）
由 L3 的 1:1 扩展表承载（如 edu_fee_bill）。金额 numeric(18,2)，单价与数量 numeric(18,4)。
"""

from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import Column, DateTime, ForeignKey, Index, Numeric, Text, Uuid, text
from sqlmodel import Field, SQLModel

from app.framework.db.models import (
    audit_user_field,
    bool_field,
    created_at_field,
    deleted_at_field,
    flex_form_field,
    id_field,
    org_field,
    updated_at_field,
)

AMOUNT = Numeric(18, 2)
PRICE = Numeric(18, 4)
QUANTITY = Numeric(18, 4)


def _amount(comment: str, *, default: Decimal | None = None) -> Any:
    kwargs: dict[str, Any] = {"comment": comment}
    if default is not None:
        kwargs["server_default"] = text(str(default))
        return Field(default=default, sa_type=AMOUNT, nullable=False, sa_column_kwargs=kwargs)
    return Field(sa_type=AMOUNT, nullable=False, sa_column_kwargs=kwargs)


class ArAccount(SQLModel, table=True):
    """收费账户：一行为一个收费账户（户号）。"""

    __tablename__ = "ar_account"
    __table_args__ = (
        Index("uk_ar_account_org_id_account_no", "org_id", "account_no", unique=True, postgresql_where=text("deleted_at is null")),
        {'comment': '收费账户：一行为一个收费账户（户号）。账单、收款、预收余额都挂在账户上；一个主体可以有多个账户。'},
    )

    id: UUID = id_field()
    org_id: UUID = org_field()
    account_no: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '账户编号；户号，在所属组织内唯一'})
    account_name: str = Field(max_length=128, nullable=False, sa_column_kwargs={'comment': '账户名称'})
    account_type_code: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '账户类型；字典 ar_account_type'})
    party_id: UUID = Field(foreign_key="md_party.id", index=True, nullable=False, sa_column_kwargs={'comment': '账户主体：服务对象（学生本人、长者、业主、客户企业）'})
    bill_to_party_id: UUID | None = Field(default=None, foreign_key="md_party.id", index=True, nullable=True, sa_column_kwargs={'comment': '账单抬头方；为空表示与账户主体相同'})
    default_payer_party_id: UUID | None = Field(default=None, foreign_key="md_party.id", index=True, nullable=True, sa_column_kwargs={'comment': '默认付款人（家长、子女、上级单位）'})
    currency_code: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '币种；字典 md_currency'})
    payment_term_code: str | None = Field(default=None, max_length=64, nullable=True, sa_column_kwargs={'comment': '付款条件；字典 ar_payment_term'})
    bill_cycle_day: int | None = Field(default=None, nullable=True, sa_column_kwargs={'comment': '出账日；1～28，按账期出账时使用'})
    credit_limit: Decimal | None = Field(default=None, sa_type=AMOUNT, nullable=True, sa_column_kwargs={'comment': '信用额度'})
    status_code: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '账户状态；字典 ar_account_status'})
    opened_on: date = Field(nullable=False, sa_column_kwargs={'comment': '开户日期'})
    closed_on: date | None = Field(default=None, nullable=True, sa_column_kwargs={'comment': '销户日期'})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field('创建人；系统任务创建时为空')
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field('修改人')
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field('删除人；与删除时间同时出现')
    flex_form: dict[str, Any] = flex_form_field()


class ArFeeItem(SQLModel, table=True):
    """收费项目：一行为一个收费项目。"""

    __tablename__ = "ar_fee_item"
    __table_args__ = (
        Index("uk_ar_fee_item_item_no", "item_no", unique=True, postgresql_where=text("deleted_at is null")),
        {'comment': '收费项目：一行为一个收费项目。'},
    )

    id: UUID = id_field()
    org_id: UUID = org_field()
    item_no: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '项目编号'})
    item_name: str = Field(max_length=128, nullable=False, sa_column_kwargs={'comment': '项目名称'})
    item_type_code: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '项目类型；字典 ar_fee_item_type'})
    unit_code: str | None = Field(default=None, max_length=64, nullable=True, sa_column_kwargs={'comment': '计量单位；字典 md_unit'})
    is_refundable: bool = bool_field('是否可退', default=False)
    is_deposit: bool = bool_field('是否押金；押金类项目不计入收入，可退', default=False)
    default_tax_rate: Decimal | None = Field(default=None, sa_type=Numeric(6, 4), nullable=True, sa_column_kwargs={'comment': '默认税率；预留，开具增值税发票时使用'})
    is_active: bool = bool_field('是否启用', default=True)
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field('创建人；系统任务创建时为空')
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field('修改人')
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field('删除人；与删除时间同时出现')
    flex_form: dict[str, Any] = flex_form_field()


class ArFeeStandard(SQLModel, table=True):
    """收费标准：一行为一个收费项目在一段有效期内的价格。"""

    __tablename__ = "ar_fee_standard"
    __table_args__ = (
        {'comment': '收费标准：一行为一个收费项目在一段有效期内的价格。调整标准不影响已生成的计费明细和账单（金额快照）。适用范围由 L3 扩展表登记（如 edu_fee_standard_scope）。'},
    )

    id: UUID = id_field()
    org_id: UUID = org_field()
    fee_item_id: UUID = Field(foreign_key="ar_fee_item.id", index=True, nullable=False, sa_column_kwargs={'comment': '收费项目'})
    standard_name: str = Field(max_length=128, nullable=False, sa_column_kwargs={'comment': '标准名称'})
    price_model_code: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '计价方式；字典 ar_price_model'})
    unit_price: Decimal = Field(sa_type=PRICE, nullable=False, sa_column_kwargs={'comment': '单价；固定金额计价时即为金额'})
    currency_code: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '币种；字典 md_currency'})
    billing_cycle_code: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '计费周期；字典 ar_billing_cycle'})
    valid_from: date = Field(nullable=False, sa_column_kwargs={'comment': '生效日期'})
    valid_to: date | None = Field(default=None, nullable=True, sa_column_kwargs={'comment': '失效日期'})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field('创建人；系统任务创建时为空')
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field('修改人')
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field('删除人；与删除时间同时出现')
    flex_form: dict[str, Any] = flex_form_field()


class ArBill(SQLModel, table=True):
    """账单：一行为一个账户在一个计费周期的一张账单。"""

    __tablename__ = "ar_bill"
    __table_args__ = (
        Index("uk_ar_bill_bill_no", "bill_no", unique=True),
        {'comment': '账单：一行为一个账户在一个计费周期的一张账单。出账后不可修改，变化通过调整、退费、作废体现；应收、实收、欠费按计费周期统计（R-FEE-05）；状态由金额推导。'},
    )

    id: UUID = id_field()
    org_id: UUID = org_field()
    bill_no: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '账单号'})
    account_id: UUID = Field(foreign_key="ar_account.id", index=True, nullable=False, sa_column_kwargs={'comment': '收费账户'})
    party_id: UUID = Field(foreign_key="md_party.id", index=True, nullable=False, sa_column_kwargs={'comment': '账户主体；快照：出账时账户的主体'})
    bill_to_name_snapshot: str | None = Field(default=None, max_length=128, nullable=True, sa_column_kwargs={'comment': '账单抬头；快照'})
    period_start: date | None = Field(default=None, nullable=True, sa_column_kwargs={'comment': '计费周期开始'})
    period_end: date | None = Field(default=None, nullable=True, sa_column_kwargs={'comment': '计费周期结束；左闭右开'})
    period_label: str | None = Field(default=None, max_length=64, nullable=True, sa_column_kwargs={'comment': '计费周期名称，如“2026-2027 学年第一学期”'})
    bill_date: date = Field(nullable=False, sa_column_kwargs={'comment': '出账日期'})
    due_date: date | None = Field(default=None, nullable=True, sa_column_kwargs={'comment': '应缴日期'})
    currency_code: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '币种；字典 md_currency'})
    total_amount: Decimal = _amount('应收金额')
    adjusted_amount: Decimal = _amount('调整金额；审批通过的调整之和', default=Decimal("0"))
    paid_amount: Decimal = _amount('已收金额', default=Decimal("0"))
    balance_amount: Decimal = _amount('未结余额；应收 − 调整 − 已收')
    status_code: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '账单状态；字典 ar_bill_status'})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field('创建人；系统任务创建时为空')
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field('修改人')
    flex_form: dict[str, Any] = flex_form_field()


class ArCharge(SQLModel, table=True):
    """计费明细：一行为业务产生的一笔应收（待出账或已出账）。"""

    __tablename__ = "ar_charge"
    __table_args__ = (
        Index(
            "uk_ar_charge_source",
            "source_type_code", "source_id", "source_line_id", "fee_item_id",
            unique=True, postgresql_where=text("status_code <> 'cancelled'"),
        ),
        {'comment': '计费明细：一行为业务产生的一笔应收（待出账或已出账）。由 L3 通过 L2 Service 生成，按来源幂等；只有待出账的可以取消。'},
    )

    id: UUID = id_field()
    org_id: UUID = org_field()
    account_id: UUID = Field(foreign_key="ar_account.id", index=True, nullable=False, sa_column_kwargs={'comment': '收费账户'})
    fee_item_id: UUID = Field(foreign_key="ar_fee_item.id", index=True, nullable=False, sa_column_kwargs={'comment': '收费项目'})
    fee_standard_id: UUID | None = Field(default=None, foreign_key="ar_fee_standard.id", index=True, nullable=True, sa_column_kwargs={'comment': '收费标准；手工计费时为空'})
    description: str | None = Field(default=None, max_length=255, nullable=True, sa_column_kwargs={'comment': '说明'})
    quantity: Decimal = Field(default=Decimal("1"), sa_type=QUANTITY, nullable=False, sa_column_kwargs={'comment': '数量'})
    unit_price: Decimal = Field(sa_type=PRICE, nullable=False, sa_column_kwargs={'comment': '单价；快照'})
    amount: Decimal = _amount('金额；快照')
    currency_code: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '币种；字典 md_currency'})
    charge_date: date = Field(nullable=False, sa_column_kwargs={'comment': '计费日期；业务发生日'})
    service_start: date | None = Field(default=None, nullable=True, sa_column_kwargs={'comment': '服务开始日'})
    service_end: date | None = Field(default=None, nullable=True, sa_column_kwargs={'comment': '服务结束日；左闭右开'})
    source_type_code: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '来源类型；字典 ar_source_type'})
    source_id: UUID | None = Field(default=None, nullable=True, sa_column_kwargs={'comment': '来源单据；多态引用，由来源类型决定所指的表'})
    source_line_id: UUID | None = Field(default=None, nullable=True, sa_column_kwargs={'comment': '来源明细；多态引用'})
    status_code: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '状态；字典 ar_charge_status'})
    bill_line_id: UUID | None = Field(default=None, foreign_key="ar_bill_line.id", index=True, nullable=True, sa_column_kwargs={'comment': '账单明细；出账后回填'})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field('创建人；系统任务创建时为空')
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field('修改人')
    flex_form: dict[str, Any] = flex_form_field()


class ArBillLine(SQLModel, table=True):
    """账单明细：一行为账单中的一个收费项目。"""

    __tablename__ = "ar_bill_line"
    __table_args__ = (
        Index("uk_ar_bill_line_bill_id_line_no", "bill_id", "line_no", unique=True),
        Index("uk_ar_bill_line_charge_id", "charge_id", unique=True, postgresql_where=text("charge_id is not null")),
        {'comment': '账单明细：一行为账单中的一个收费项目。已收金额 = 未冲回的分配之和 − 退费（R-FEE-01）。'},
    )

    id: UUID = id_field()
    org_id: UUID = org_field()
    bill_id: UUID = Field(foreign_key="ar_bill.id", nullable=False, sa_column_kwargs={'comment': '账单'})
    line_no: int = Field(nullable=False, sa_column_kwargs={'comment': '行号'})
    charge_id: UUID | None = Field(
        default=None,
        sa_column=Column(Uuid, ForeignKey("ar_charge.id", use_alter=True, name="fk_ar_bill_line_charge_id"), nullable=True, comment="计费明细；来源链"),
    )
    fee_item_id: UUID = Field(foreign_key="ar_fee_item.id", index=True, nullable=False, sa_column_kwargs={'comment': '收费项目'})
    fee_standard_id: UUID | None = Field(default=None, foreign_key="ar_fee_standard.id", index=True, nullable=True, sa_column_kwargs={'comment': '收费标准'})
    description: str | None = Field(default=None, max_length=255, nullable=True, sa_column_kwargs={'comment': '说明'})
    quantity: Decimal = Field(default=Decimal("1"), sa_type=QUANTITY, nullable=False, sa_column_kwargs={'comment': '数量'})
    unit_price_snapshot: Decimal = Field(sa_type=PRICE, nullable=False, sa_column_kwargs={'comment': '单价；快照'})
    amount_snapshot: Decimal = _amount('应收金额；快照')
    tax_rate: Decimal | None = Field(default=None, sa_type=Numeric(6, 4), nullable=True, sa_column_kwargs={'comment': '税率；预留'})
    service_start: date | None = Field(default=None, nullable=True, sa_column_kwargs={'comment': '服务开始日'})
    service_end: date | None = Field(default=None, nullable=True, sa_column_kwargs={'comment': '服务结束日；左闭右开'})
    adjusted_amount: Decimal = _amount('调整金额', default=Decimal("0"))
    paid_amount: Decimal = _amount('已收金额；分配之和减退费', default=Decimal("0"))
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field('创建人；系统任务创建时为空')
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field('修改人')
    flex_form: dict[str, Any] = flex_form_field()


class ArAdjustment(SQLModel, table=True):
    """账单调整：一行为对一条账单明细的一次冲减。"""

    __tablename__ = "ar_adjustment"
    __table_args__ = (
        Index("uk_ar_adjustment_adjustment_no", "adjustment_no", unique=True),
        {'comment': '账单调整：一行为对一条账单明细的一次冲减（减免、折扣、更正、坏账核销）。只能减少应收；审批通过后计入账单（R-FEE-06）。'},
    )

    id: UUID = id_field()
    org_id: UUID = org_field()
    adjustment_no: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '调整编号'})
    bill_line_id: UUID = Field(foreign_key="ar_bill_line.id", index=True, nullable=False, sa_column_kwargs={'comment': '账单明细'})
    adjustment_type_code: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '调整类型；字典 ar_adjustment_type'})
    amount: Decimal = _amount('调整金额；正数，表示减少应收')
    reason: str | None = Field(default=None, sa_type=Text, nullable=True, sa_column_kwargs={'comment': '原因；敏感：个人'})
    wf_instance_id: UUID | None = Field(default=None, foreign_key="wf_instance.id", index=True, nullable=True, sa_column_kwargs={'comment': '审批实例'})
    status_code: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '审批状态；字典 ar_approval_status'})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field('创建人；系统任务创建时为空')
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field('修改人')
    flex_form: dict[str, Any] = flex_form_field()


class ArPayment(SQLModel, table=True):
    """收款：一行为一笔收款。"""

    __tablename__ = "ar_payment"
    __table_args__ = (
        Index("uk_ar_payment_payment_no", "payment_no", unique=True),
        Index("uk_ar_payment_channel_trade_no", "channel_trade_no", unique=True),
        {'comment': '收款：一行为一笔收款。未分配到账单的部分记为预收（unallocated_amount）。'},
    )

    id: UUID = id_field()
    org_id: UUID = org_field()
    payment_no: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '收款编号'})
    account_id: UUID = Field(foreign_key="ar_account.id", index=True, nullable=False, sa_column_kwargs={'comment': '收费账户'})
    payer_party_id: UUID | None = Field(default=None, foreign_key="md_party.id", index=True, nullable=True, sa_column_kwargs={'comment': '实际付款人（如家长代付）'})
    payer_name: str | None = Field(default=None, max_length=128, nullable=True, sa_column_kwargs={'comment': '付款人名称；付款人不在主体表中时使用；敏感：个人'})
    amount: Decimal = _amount('收款金额')
    unallocated_amount: Decimal = _amount('未分配金额；预收款或多付款', default=Decimal("0"))
    currency_code: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '币种；字典 md_currency'})
    pay_method_code: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '缴费方式；字典 ar_pay_method'})
    channel_trade_no: str | None = Field(default=None, max_length=128, nullable=True, sa_column_kwargs={'comment': '第三方交易号；防止重复入账'})
    paid_at: datetime = Field(sa_type=DateTime(timezone=True), nullable=False, sa_column_kwargs={'comment': '到账时间'})
    status_code: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '状态；字典 ar_payment_status'})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field('创建人；系统任务创建时为空')
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field('修改人')
    flex_form: dict[str, Any] = flex_form_field()


class ArPaymentAllocation(SQLModel, table=True):
    """收款分配：一行为一笔收款分配到一条账单明细的金额。"""

    __tablename__ = "ar_payment_allocation"
    __table_args__ = (
        {'comment': '收款分配：一行为一笔收款分配到一条账单明细的金额。收款与账单明细必须属于同一账户；冲回时填写冲回时间，不删除记录。'},
    )

    id: UUID = id_field()
    org_id: UUID = org_field()
    payment_id: UUID = Field(foreign_key="ar_payment.id", index=True, nullable=False, sa_column_kwargs={'comment': '收款'})
    bill_line_id: UUID = Field(foreign_key="ar_bill_line.id", index=True, nullable=False, sa_column_kwargs={'comment': '账单明细'})
    amount: Decimal = _amount('分配金额')
    reversed_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), nullable=True, sa_column_kwargs={'comment': '冲回时间'})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field('创建人；系统任务创建时为空')
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field('修改人')
    flex_form: dict[str, Any] = flex_form_field()


class ArRefund(SQLModel, table=True):
    """退费：一行为一笔退费。"""

    __tablename__ = "ar_refund"
    __table_args__ = (
        Index("uk_ar_refund_refund_no", "refund_no", unique=True),
        {'comment': '退费：一行为一笔退费。须经审批（R-FEE-06）；退回预收款、多付款或押金时没有账单明细。'},
    )

    id: UUID = id_field()
    org_id: UUID = org_field()
    refund_no: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '退费编号'})
    account_id: UUID = Field(foreign_key="ar_account.id", index=True, nullable=False, sa_column_kwargs={'comment': '收费账户'})
    payment_id: UUID = Field(foreign_key="ar_payment.id", index=True, nullable=False, sa_column_kwargs={'comment': '原收款'})
    bill_line_id: UUID | None = Field(default=None, foreign_key="ar_bill_line.id", index=True, nullable=True, sa_column_kwargs={'comment': '账单明细；退回预收款或押金时为空'})
    amount: Decimal = _amount('退费金额')
    is_receivable_reduced: bool = bool_field('完成退费时是否同时冲减原收费义务；须具备账单调整权限；只适用于已核销项目')
    refund_method_code: str | None = Field(default=None, max_length=64, nullable=True, sa_column_kwargs={'comment': '退款方式；字典 ar_pay_method'})
    reason: str | None = Field(default=None, sa_type=Text, nullable=True, sa_column_kwargs={'comment': '原因；敏感：个人'})
    wf_instance_id: UUID | None = Field(default=None, foreign_key="wf_instance.id", index=True, nullable=True, sa_column_kwargs={'comment': '审批实例'})
    refunded_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), nullable=True, sa_column_kwargs={'comment': '退款时间'})
    status_code: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '状态；字典 ar_refund_status'})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field('创建人；系统任务创建时为空')
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field('修改人')
    flex_form: dict[str, Any] = flex_form_field()


__all__ = [
    "ArAccount", "ArAdjustment", "ArBill", "ArBillLine", "ArCharge", "ArFeeItem", "ArFeeStandard",
    "ArPayment", "ArPaymentAllocation", "ArRefund",
]
