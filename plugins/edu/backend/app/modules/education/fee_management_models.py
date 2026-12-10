"""教育收费计划、个人安排与期间记录；AR 仍拥有应收和资金生命周期。"""
from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, Index, Numeric, text
from sqlmodel import Field, SQLModel

from . import fee_year_models  # 注册学年收费引用模型
from app.framework.db.models import (
    id_field, org_field, created_at_field, updated_at_field, audit_user_field, flex_form_field, bool_field, deleted_at_field,
)


class EduFeeStandardTarget(SQLModel, table=True):
    id: UUID = id_field()
    org_id: UUID = org_field(ondelete="RESTRICT")
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人；引用 sys_user", ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人；引用 sys_user", ondelete="RESTRICT")
    flex_form: dict[str, Any] = flex_form_field()

    __tablename__ = "edu_fee_standard_target"
    __table_args__ = (
        CheckConstraint("num_nonnulls(major_id, class_id, student_id) = 1", name="one_entity"),
        Index("uk_edu_fee_standard_target_major", "fee_standard_id", "major_id", unique=True),
        Index("uk_edu_fee_standard_target_class", "fee_standard_id", "class_id", unique=True),
        Index("uk_edu_fee_standard_target_student", "fee_standard_id", "student_id", unique=True),
        {"comment": "收费标准对象：一行为标准适用的一个专业、班级或学生；同维度取并集，不同维度取交集。"},
    )
    fee_standard_id: UUID = Field(foreign_key="ar_fee_standard.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "收费标准；引用 ar_fee_standard"})
    major_id: UUID | None = Field(default=None, foreign_key="edu_major.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "适用专业；引用 edu_major"})
    class_id: UUID | None = Field(default=None, foreign_key="edu_class.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "适用班级；引用 edu_class"})
    student_id: UUID | None = Field(default=None, foreign_key="edu_student.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "适用学生；引用 edu_student；敏感：个人"})


class EduFeePlan(SQLModel, table=True):
    id: UUID = id_field()
    org_id: UUID = org_field(ondelete="RESTRICT")
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人；引用 sys_user", ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人；引用 sys_user", ondelete="RESTRICT")
    flex_form: dict[str, Any] = flex_form_field()

    __tablename__ = "edu_fee_plan"
    __table_args__ = (CheckConstraint("valid_to > valid_from", name="dates"),
        {"comment": "教育收费计划：一行为一次发布的学生收费安排集合，停用不改变已出账费用。"})
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field("删除人；与删除时间同时出现；引用sys_user", ondelete="RESTRICT")
    year_scheme_id: UUID | None = Field(default=None, foreign_key="edu_fee_year_scheme.id", ondelete="RESTRICT", sa_column_kwargs={"comment":"学年收费安排；历史手工计划为空"})
    plan_name: str = Field(max_length=128, sa_column_kwargs={"comment": "计划名称"})
    valid_from: date = Field(sa_column_kwargs={"comment": "执行开始日；含当日"})
    valid_to: date = Field(sa_column_kwargs={"comment": "执行结束日；不含当日，可取预计毕业日"})
    is_active: bool = bool_field("是否启用；停用后停止新增出账和预测", default=True)
    pricing_grade_level: int | None = Field(default=None, sa_column_kwargs={"comment": "本段计划计价年级；空则使用发布时学生当前年级，用于分学段安排未来费用"})


class EduFeeArrangement(SQLModel, table=True):
    id: UUID = id_field()
    org_id: UUID = org_field(ondelete="RESTRICT")
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人；引用 sys_user", ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人；引用 sys_user", ondelete="RESTRICT")
    flex_form: dict[str, Any] = flex_form_field()

    __tablename__ = "edu_fee_arrangement"
    __table_args__ = (
        Index("idx_edu_fee_arrangement_student_period", "student_id", "valid_from", "valid_to"),
        Index("idx_edu_fee_arrangement_plan_id", "plan_id"),
        CheckConstraint("valid_to > valid_from", name="dates"),
        CheckConstraint("amount_snapshot >= 0 AND waiver_amount >= 0 AND waiver_amount <= amount_snapshot AND deferred_amount >= 0 AND deferred_amount <= amount_snapshot - waiver_amount", name="amounts"),
        {"comment": "个人收费安排：一行为学生某收费项目在有效期间的锁定价格及经授权核定的每期减免、缓缴；历史出账不随安排改变。"},
    )
    year_project_id: UUID | None = Field(default=None, foreign_key="edu_fee_year_project.id", ondelete="RESTRICT", sa_column_kwargs={"comment":"学年收费项目；历史个人安排为空"})
    scheduled_term_id: UUID | None = Field(default=None, foreign_key="edu_term.id", ondelete="RESTRICT", sa_column_kwargs={"comment":"学年一次性费用安排收取的学期；费用归属仍为全年"})
    is_active: bool = bool_field("是否仍参与后续出账和预测；被修订替换的未出账安排为否", default=True)
    plan_id: UUID = Field(foreign_key="edu_fee_plan.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "所属收费计划；引用 edu_fee_plan"})
    student_id: UUID = Field(foreign_key="edu_student.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "学生；引用 edu_student；敏感：个人"})
    fee_item_id: UUID = Field(foreign_key="ar_fee_item.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "收费项目；引用 ar_fee_item"})
    fee_standard_id: UUID = Field(foreign_key="ar_fee_standard.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "采用的收费标准；引用 ar_fee_standard"})
    standard_name_snapshot: str = Field(max_length=128, sa_column_kwargs={"comment": "发布时标准名称快照"})
    billing_cycle_code: str = Field(max_length=64, sa_column_kwargs={"comment": "计费周期；字典 ar_billing_cycle"})
    amount_snapshot: Decimal = Field(sa_type=Numeric(18, 2), sa_column_kwargs={"comment": "每期原价快照；元"})
    currency_code: str = Field(default="CNY", max_length=64, sa_column_kwargs={"comment": "币种；字典 md_currency"})
    valid_from: date = Field(sa_column_kwargs={"comment": "安排生效日期；含当日"})
    valid_to: date = Field(sa_column_kwargs={"comment": "安排失效日期；不含当日"})
    waiver_amount: Decimal = Field(default=Decimal("0"), sa_type=Numeric(18, 2), sa_column_kwargs={"comment": "每期核定减免额；元；走读免住宿费可全额减免"})
    deferred_amount: Decimal = Field(default=Decimal("0"), sa_type=Numeric(18, 2), sa_column_kwargs={"comment": "每期缓缴额；元；仍计入未收"})
    deferred_until: date | None = Field(default=None, sa_column_kwargs={"comment": "缓缴截止日；含当日，之后恢复正常催缴"})
    is_work_study: bool = bool_field("本安排缓缴是否因勤工俭学；独立于学生当前身份标记")
    reason: str | None = Field(default=None, max_length=1000, sa_column_kwargs={"comment": "个人价格、减免、走读或缓缴核定原因；敏感：个人，不进入 AI"})
    closure_reason: str | None = Field(default=None, max_length=1000, sa_column_kwargs={"comment": "截止后续收费的原因；保留原核定原因；敏感：个人，不进入 AI"})
    is_applicable: bool = bool_field("本项目是否适用；走读不适用住宿费时为否，不计入减免", default=True)


class EduFeeIssueBatch(SQLModel, table=True):
    """一行为一次正式出账操作；撤回保留全部历史。"""
    __tablename__ = "edu_fee_issue_batch"
    __table_args__ = (Index("idx_edu_fee_issue_batch_plan_id", "plan_id"),
        {"comment": "收费出账批次：一行为一次正式出账操作，撤回后保留原期间与操作者。"})
    id: UUID = id_field()
    org_id: UUID = org_field(ondelete="RESTRICT")
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("出账人；引用sys_user", ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人；引用sys_user", ondelete="RESTRICT")
    flex_form: dict[str, Any] = flex_form_field()
    plan_id: UUID = Field(foreign_key="edu_fee_plan.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "收费计划；引用edu_fee_plan"})
    on_date: date = Field(sa_column_kwargs={"comment": "出账时选择的计费期间内日期"})
    bill_date: date = Field(sa_column_kwargs={"comment": "本批账单日期"})
    due_date: date = Field(sa_column_kwargs={"comment": "本批缴费截止日"})
    withdrawn_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), sa_column_kwargs={"comment": "整批撤回时间；空表示未撤回"})
    withdrawn_by: UUID | None = audit_user_field("撤回人；引用sys_user", ondelete="RESTRICT")
    withdrawal_reason: str | None = Field(default=None, max_length=1000, sa_column_kwargs={"comment": "撤回原因；敏感：个人，不进入AI"})


class EduFeeOccurrence(SQLModel, table=True):
    id: UUID = id_field()
    org_id: UUID = org_field(ondelete="RESTRICT")
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人；引用 sys_user", ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人；引用 sys_user", ondelete="RESTRICT")
    flex_form: dict[str, Any] = flex_form_field()

    __tablename__ = "edu_fee_occurrence"
    __table_args__ = (
        Index("idx_edu_fee_occurrence_issue_batch_id", "issue_batch_id"),
        Index("uk_edu_fee_occurrence_active_arrangement_period", "arrangement_id", "period_start", unique=True, postgresql_where=text("withdrawn_at is null")),
        {"comment": "个人期间收费：一行为安排在一个计费期间的正式出账，保存计算依据，不覆盖历史。"},
    )
    withdrawn_by: UUID | None = audit_user_field("撤回人；引用sys_user", ondelete="RESTRICT")
    withdrawal_reason: str | None = Field(default=None, max_length=1000, sa_column_kwargs={"comment": "撤回原因；历史未分批记录亦保留；敏感：个人，不进入AI"})
    issue_batch_id: UUID | None = Field(default=None, foreign_key="edu_fee_issue_batch.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "出账批次；引用edu_fee_issue_batch；历史未分批数据为空"})
    withdrawn_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), sa_column_kwargs={"comment": "整批撤回时间；空为有效期间，撤回后可重新出账，历史金额保持不变"})
    arrangement_id: UUID = Field(foreign_key="edu_fee_arrangement.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "个人收费安排；引用 edu_fee_arrangement"})
    period_start: date = Field(sa_column_kwargs={"comment": "计费期间开始；含当日"})
    period_end: date = Field(sa_column_kwargs={"comment": "计费期间结束；不含当日"})
    bill_line_id: UUID | None = Field(default=None, foreign_key="ar_bill_line.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "已生成账单明细；引用 ar_bill_line"})
    charge_id: UUID | None = Field(default=None, foreign_key="ar_charge.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "计费来源；引用 ar_charge"})
    gross_amount_snapshot: Decimal = Field(sa_type=Numeric(18, 2), sa_column_kwargs={"comment": "本期原价快照；元"})
    waiver_amount_snapshot: Decimal = Field(sa_type=Numeric(18, 2), sa_column_kwargs={"comment": "本期已核定减免快照；元"})
    deferred_amount_snapshot: Decimal = Field(sa_type=Numeric(18, 2), sa_column_kwargs={"comment": "本期缓缴快照；元"})
    deferred_until_snapshot: date | None = Field(default=None, sa_column_kwargs={"comment": "出账时缓缴截止日快照；含当日"})
    is_work_study_snapshot: bool = bool_field("出账时是否勤工俭学缓缴快照")
    is_applicable_snapshot: bool = bool_field("出账时本项目是否适用快照；不适用只记录零额结果，不生成 AR 应收", default=True)


class EduFeeCheckout(SQLModel, table=True):
    id: UUID = id_field()
    org_id: UUID = org_field(ondelete="RESTRICT")
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人；引用 sys_user", ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人；引用 sys_user", ondelete="RESTRICT")
    flex_form: dict[str, Any] = flex_form_field()

    __tablename__ = "edu_fee_checkout"
    __table_args__ = (Index("uk_edu_fee_checkout_request_key", "request_key", unique=True),
        {"comment": "缴费动作：一行为一次已完成的缴费或预收抵扣；动作键防重复，请求摘要防止重用动作键变更内容。"})
    request_key: str = Field(max_length=64, sa_column_kwargs={"comment": "客户端动作稳定键；非实体关系"})
    request_hash: str = Field(max_length=64, sa_column_kwargs={"comment": "请求 SHA256 摘要，不含明文凭据"})
    student_id: UUID = Field(foreign_key="edu_student.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "学生；引用 edu_student；敏感：个人"})
    payment_id: UUID | None = Field(default=None, foreign_key="ar_payment.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "本次新收款；引用 ar_payment；纯预收抵扣时为空"})
    new_amount: Decimal = Field(sa_type=Numeric(18, 2), sa_column_kwargs={"comment": "本次新收金额；元"})
    prepaid_amount: Decimal = Field(sa_type=Numeric(18, 2), sa_column_kwargs={"comment": "本次使用已有预收金额；元"})


class EduFeeDeferral(SQLModel, table=True):
    id: UUID = id_field()
    org_id: UUID = org_field(ondelete="RESTRICT")
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人；引用 sys_user", ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人；引用 sys_user", ondelete="RESTRICT")
    flex_form: dict[str, Any] = flex_form_field()

    __tablename__ = "edu_fee_deferral"
    __table_args__ = (Index("idx_edu_fee_deferral_line_created", "bill_line_id", "created_at"),
        CheckConstraint("deferred_amount_snapshot >= 0", name="amount"),
        {"comment": "账单缓缴核定：一行为对一项已出账费用的缓缴核定或撤回；追加历史，以最新核定为准，不减少应收。"})
    bill_line_id: UUID = Field(foreign_key="ar_bill_line.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "被核定费用；引用 ar_bill_line"})
    deferred_amount_snapshot: Decimal = Field(sa_type=Numeric(18, 2), sa_column_kwargs={"comment": "核定缓缴金额；元；零表示撤回缓缴"})
    deferred_until: date | None = Field(default=None, sa_column_kwargs={"comment": "缓缴截止日期；含当日"})
    is_work_study: bool = bool_field("是否勤工俭学缓缴")
    reason: str = Field(max_length=1000, sa_column_kwargs={"comment": "核定或撤回原因；敏感：个人，不进入 AI"})

from . import fee_refund_models  # 批量退费关联模型注册
