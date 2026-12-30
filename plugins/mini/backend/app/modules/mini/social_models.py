"""社保缴费基数、薪酬银行对账分配；与定薪独立。"""
from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID
from sqlalchemy import Index, CheckConstraint, Numeric, text
from sqlmodel import SQLModel, Field
from app.framework.db.models import (id_field, org_field, created_at_field, updated_at_field, audit_user_field, deleted_at_field, flex_form_field)
from .model_fields import _money

class FinanceRow(SQLModel):
    id: UUID = id_field()
    org_id: UUID = org_field(ondelete="RESTRICT")
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人", ondelete="SET NULL")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人", ondelete="SET NULL")
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field("删除人", ondelete="SET NULL")
    flex_form: dict[str, Any] = flex_form_field()

class SocialBasis(FinanceRow, table=True):
    __tablename__ = "mini_social_basis"
    __table_args__ = (
        Index("uk_mini_social_basis_employee_from", "employee_id", "valid_from", unique=True, postgresql_where=text("deleted_at is null")),
        CheckConstraint("social_base >= 0 and housing_base >= 0", name="nonnegative"),
        CheckConstraint("valid_to is null or valid_to > valid_from", name="validity"),
        {"comment": "员工缴费基数：一行为员工在左闭右开有效期间的社保和公积金基数；独立于工资版本。"},
    )
    employee_id: UUID = Field(foreign_key="mini_employee.id", nullable=False, ondelete="RESTRICT", sa_column_kwargs={"comment": "参保员工；敏感：内部"})
    social_plan_id: UUID = Field(foreign_key="mini_social_plan.id", nullable=False, ondelete="RESTRICT", sa_column_kwargs={"comment": "缴费比例方案"})
    social_base: Decimal = _money("自定义社保月缴费基数（元）；调薪不自动变化")
    housing_base: Decimal = _money("自定义公积金月缴费基数（元）；可与社保基数不同")
    valid_from: date = Field(nullable=False, sa_column_kwargs={"comment": "生效月份首日；含该月"})
    valid_to: date | None = Field(default=None, sa_column_kwargs={"comment": "失效月份首日；不含该月，空表示持续有效"})

class PayrollAllocation(FinanceRow, table=True):
    """银行支出分配到工资行或公司月度缴费。"""
    __tablename__ = "mini_payroll_allocation"
    __table_args__ = (
        Index("idx_mini_payroll_allocation_org_id_payroll_id", "org_id", "payroll_id"),
        Index("idx_mini_payroll_allocation_cash_entry_id", "cash_entry_id"),
        CheckConstraint("amount > 0", name="positive_amount"),
        {"comment": "薪酬对账：一行代表一笔已导入支出分配至一条工资或一项公司月度缴费，不生成资金流水"},
    )
    payroll_id: UUID = Field(foreign_key="mini_payroll.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "所属月份工资册"})
    payslip_id: UUID | None = Field(default=None, foreign_key="mini_payslip.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "工资明细，仅实发工资关联个人，缴费与个税为空"})
    cash_entry_id: UUID = Field(foreign_key="mini_cash_entry.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "银行导入或认领的实际支出"})
    kind_key: str = Field(max_length=16, sa_column_kwargs={"comment": "固定核对项：salary 工资、social 社保、housing 公积金、tax 个税"})
    amount: Decimal = _money("本次分配金额（元），敏感：薪酬")
