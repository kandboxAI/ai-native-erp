"""班主任收款预录；正式应收、收款仍归 AR 模块管理。"""
from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, Index, Numeric
from sqlmodel import Field, SQLModel
from app.framework.db.models import (id_field, org_field, created_at_field, updated_at_field,
    audit_user_field, deleted_at_field, flex_form_field)


class EduFeePeriod(SQLModel, table=True):
    __tablename__ = "edu_fee_period"
    __table_args__ = (
        Index("uk_edu_fee_period_org_id_fee_item_id_period_key", "org_id", "fee_item_id", "period_key", unique=True),
        CheckConstraint("(period_start IS NULL AND period_end IS NULL) OR (period_start IS NOT NULL AND period_end IS NOT NULL AND period_end > period_start)", name="date_range"),
        {"comment": "历史教育收费期间元数据；保留现有财务账单关联，班级收款登记不再创建或修改期间"},
    )
    id: UUID = id_field()
    org_id: UUID = org_field(ondelete="RESTRICT")
    fee_item_id: UUID = Field(foreign_key="ar_fee_item.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "财务收费项目"})
    billing_cycle_code: str = Field(max_length=64, sa_column_kwargs={"comment": "收费周期；字典 ar_billing_cycle"})
    period_key: str = Field(max_length=128, sa_column_kwargs={"comment": "不可变程序标识；按月份、学期ID或一次性批次名称摘要生成"})
    period_label: str = Field(max_length=128, sa_column_kwargs={"comment": "期间显示名称；如2026年11月或2026秋季军训服装费"})
    period_start: date | None = Field(default=None, sa_column_kwargs={"comment": "期间开始日；包含；命名一次性批次可为空"})
    period_end: date | None = Field(default=None, sa_column_kwargs={"comment": "期间结束日；不包含；命名一次性批次可为空"})
    term_id: UUID | None = Field(default=None, foreign_key="edu_term.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "学期收费引用的学期；其他周期为空"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人", ondelete="SET NULL")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人", ondelete="SET NULL")
    flex_form: dict[str, Any] = flex_form_field()


class EduFeeCollection(SQLModel, table=True):
    __tablename__ = "edu_fee_collection"
    __table_args__ = (
        Index("idx_edu_fee_collection_class_id_created_at", "class_id", "created_at"),
        {"comment": "班主任收款预录批次；一行代表一个班级一个收费期间一个收费项目的交款名单，财务确认后生效"},
    )
    id: UUID = id_field()
    org_id: UUID = org_field(ondelete="RESTRICT")
    class_id: UUID = Field(foreign_key="edu_class.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "登记班级"})
    term_id: UUID | None = Field(default=None, foreign_key="edu_term.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "学期收费所属学期；月度或一次性收费可为空"})
    billing_period_id: UUID | None = Field(default=None, foreign_key="edu_fee_period.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "原财务账单共有的历史期间关联；仅从原账单读取，可为空"})
    period_key_snapshot: str | None = Field(default=None, max_length=64, sa_column_kwargs={"comment": "选定财务账单期间身份摘要快照；由原账单元数据计算，历史名单可为空"})
    period_label_snapshot: str | None = Field(default=None, max_length=128, sa_column_kwargs={"comment": "选定财务账单收费期间名称快照"})
    period_start_snapshot: date | None = Field(default=None, sa_column_kwargs={"comment": "原账单收费期间开始日快照；可为空"})
    period_end_snapshot: date | None = Field(default=None, sa_column_kwargs={"comment": "原账单收费期间结束日快照；左闭右开，可为空"})
    fee_item_id: UUID = Field(foreign_key="ar_fee_item.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "财务维护的收费项目"})
    status_code: str = Field(max_length=64, sa_column_kwargs={"comment": "状态；字典 edu_fee_collection_status"})
    revision: int = Field(default=1, sa_column_kwargs={"comment": "并发修订号；每次修改递增"})
    remark: str = Field(default="", max_length=500, sa_column_kwargs={"comment": "班主任交款说明；个人信息"})
    return_reason: str = Field(default="", max_length=500, sa_column_kwargs={"comment": "财务退回原因；个人信息"})
    submitted_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), sa_column_kwargs={"comment": "最近提交财务时间"})
    posted_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), sa_column_kwargs={"comment": "财务正式入账时间"})
    reviewed_by: UUID | None = audit_user_field("最近财务核对人", ondelete="SET NULL")
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("登记班主任", ondelete="SET NULL")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人", ondelete="SET NULL")
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field("历史软删除操作人", ondelete="SET NULL")
    flex_form: dict[str, Any] = flex_form_field()


class EduFeeCollectionAllocation(SQLModel, table=True):
    __tablename__ = "edu_fee_collection_allocation"
    __table_args__ = (
        Index("uk_edu_fee_collection_allocation_line_id_bill_line_id", "line_id", "bill_line_id", unique=True),
        CheckConstraint("amount >= 0 AND balance_amount_snapshot >= 0 AND amount <= balance_amount_snapshot", name="amount_range"),
        {"comment": "班级收款与财务原账单明细关联；一行保存登记分配金额及登记时账单金额快照，财务确认前只写本表"},
    )
    id: UUID = id_field()
    org_id: UUID = org_field(ondelete="RESTRICT")
    line_id: UUID = Field(foreign_key="edu_fee_collection_line.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "班主任学生收款登记明细"})
    bill_line_id: UUID = Field(foreign_key="ar_bill_line.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "财务原账单明细；明确内部关联，不通过姓名或学号匹配"})
    amount: Decimal = Field(sa_type=Numeric(18, 2), sa_column_kwargs={"comment": "本次拟核销金额；人民币元；0表示仅保留该原账单的核对快照"})
    receivable_amount_snapshot: Decimal = Field(sa_type=Numeric(18, 2), sa_column_kwargs={"comment": "登记时应收净额快照；扣除已批准调整，人民币元"})
    paid_amount_snapshot: Decimal = Field(sa_type=Numeric(18, 2), sa_column_kwargs={"comment": "登记时账单明细已缴金额快照；人民币元"})
    balance_amount_snapshot: Decimal = Field(sa_type=Numeric(18, 2), sa_column_kwargs={"comment": "登记时账单明细未缴金额快照；财务确认时必须重新核对，人民币元"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人", ondelete="SET NULL")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人", ondelete="SET NULL")
    flex_form: dict[str, Any] = flex_form_field()


class EduFeeCollectionLine(SQLModel, table=True):
    __tablename__ = "edu_fee_collection_line"
    __table_args__ = (
        Index("uk_edu_fee_collection_line_collection_id_student_id", "collection_id", "student_id", unique=True),
        CheckConstraint("amount > 0", name="positive_amount"),
        {"comment": "班主任预录交费明细；一行为批次内一个学生的实收款及财务入账关联；退回后重新提交可更新名单"},
    )
    id: UUID = id_field()
    org_id: UUID = org_field(ondelete="RESTRICT")
    collection_id: UUID = Field(foreign_key="edu_fee_collection.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "预录批次"})
    student_id: UUID = Field(foreign_key="edu_student.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "交费学生；个人信息"})
    amount: Decimal = Field(sa_type=Numeric(18, 2), sa_column_kwargs={"comment": "班主任登记实收金额；人民币元，不代表应收总额"})
    collected_on: date = Field(sa_column_kwargs={"comment": "班主任实际收到学生款项的日期"})
    remark: str = Field(default="", max_length=255, sa_column_kwargs={"comment": "本次交费备注；个人信息"})
    bill_line_id: UUID | None = Field(default=None, foreign_key="ar_bill_line.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "财务确认核销的正式账单明细；入账前为空"})
    payment_id: UUID | None = Field(default=None, foreign_key="ar_payment.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "财务确认生成的正式收款记录；入账前为空"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人", ondelete="SET NULL")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人", ondelete="SET NULL")
    flex_form: dict[str, Any] = flex_form_field()
