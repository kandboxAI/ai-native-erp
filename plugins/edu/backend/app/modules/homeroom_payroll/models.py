"""班主任月度津贴汇总规则与核算模型。"""

from datetime import date as PyDate, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import CheckConstraint, Column, Date as SQLDate, DateTime, ForeignKey, Index, Integer, JSON, Numeric, String, Text, Uuid, text
from sqlmodel import Field

from app.framework.db.models import utc_now
from app.modules.homeroom_salary.models import SalaryAudit


class EduHomeroomPayrollRule(SalaryAudit, table=True):
    __tablename__ = "edu_homeroom_performance_allowance_rule"
    __table_args__ = (
        Index(
            "uk_edu_homeroom_performance_allowance_rule_org_category",
            "org_id",
            "category_code",
            unique=True,
            postgresql_where=text("deleted_at is null"),
        ),
        CheckConstraint("a_amount >= 0 AND b_amount >= 0 AND c_amount >= 0", name="nonnegative"),
        {"comment": "班主任绩效档次津贴规则；一行代表一个组织一个班主任类别当前使用的一套 A/B/C 档规则。"},
    )

    category_code: str = Field(default="unassigned", max_length=32, nullable=False,
        sa_column_kwargs={"server_default": text("'unassigned'"), "comment": "适用班主任类别；字典 edu_homeroom_category；unassigned 保留旧版通用规则作为兼容默认"})

    a_amount: Decimal = Field(default=Decimal("1300"), sa_type=Numeric(18, 2), nullable=False, sa_column_kwargs={"comment": "A 档绩效津贴；单位：元"})
    b_amount: Decimal = Field(default=Decimal("1000"), sa_type=Numeric(18, 2), nullable=False, sa_column_kwargs={"comment": "B 档绩效津贴；单位：元"})
    c_amount: Decimal = Field(default=Decimal("700"), sa_type=Numeric(18, 2), nullable=False, sa_column_kwargs={"comment": "C 档绩效津贴；单位：元"})


class EduHomeroomPayroll(SalaryAudit, table=True):
    __tablename__ = "edu_homeroom_allowance"
    __table_args__ = (
        Index(
            "uk_edu_homeroom_allowance_org_id_month_class_id",
            "org_id",
            "month",
            "class_id",
            unique=True,
            postgresql_where=text("deleted_at is null"),
        ),
        CheckConstraint("extract(day from month)=1", name="month_first_day"),
        CheckConstraint("payable_amount = base_allowance_amount + performance_allowance_amount + other_amount + adjustment_amount", name="amount_sum"),
        {"comment": "班主任月度津贴汇总；不代表正式 HR 薪资、应计津贴工资或支付记录。"},
    )

    month: PyDate = Field(sa_column=Column(SQLDate, nullable=False, comment="核算月份；固定为当月第一天"))
    class_id: UUID = Field(foreign_key="edu_class.id", index=True, nullable=False, sa_column_kwargs={"comment": "核算班级"})
    teacher_id: UUID = Field(foreign_key="edu_teacher.id", index=True, nullable=False, sa_column_kwargs={"comment": "生成时首位有效班主任"})
    class_no: str = Field(sa_column=Column("class_no_snapshot", String(64), nullable=False, comment="生成时班级编号快照"))
    class_name: str = Field(sa_column=Column("class_name_snapshot", String(128), nullable=False, comment="生成时班级名称快照"))
    teacher: str = Field(sa_column=Column("teacher_name_snapshot", String(1024), nullable=False, comment="生成时全部有效班主任姓名快照；敏感级别：个人"))
    category: str = Field(sa_column=Column("category_code", String(32), nullable=False, default="unassigned", comment="班主任类别；字典 edu_homeroom_category"))
    salary_id: UUID = Field(sa_column=Column("base_allowance_id", Uuid, ForeignKey("edu_homeroom_base_allowance.id"), nullable=False, comment="基础管理津贴核算记录"))
    salary_version: int = Field(sa_column=Column("base_allowance_version", Integer, nullable=False, comment="基础管理津贴来源版本快照"))
    performance_id: UUID = Field(foreign_key="edu_homeroom_performance.id", nullable=False, sa_column_kwargs={"comment": "绩效考核记录"})
    performance_version: int = Field(nullable=False, sa_column_kwargs={"comment": "绩效考核来源版本快照"})
    total: Decimal = Field(sa_column=Column("performance_score", Numeric(18, 2), nullable=False, comment="绩效总分"))
    rank: int = Field(sa_column=Column("performance_rank", Integer, nullable=False, comment="组织月度绩效排名"))
    cohort_count: int = Field(nullable=False, sa_column_kwargs={"comment": "组织月度参与排名班级数"})
    grade: str = Field(sa_column=Column("performance_level_code", String(8), nullable=False, comment="绩效档次；字典 edu_homeroom_performance_level"))
    base_salary: Decimal = Field(sa_column=Column("base_allowance_amount", Numeric(18, 2), nullable=False, comment="基础管理津贴；单位：元"))
    allowance: Decimal = Field(sa_column=Column("performance_allowance_amount", Numeric(18, 2), nullable=False, comment="绩效档次津贴；单位：元"))
    rule_snapshot: dict[str, Any] = Field(default_factory=dict, sa_type=JSON, nullable=False, sa_column_kwargs={"comment": "本次核算使用的档次津贴规则快照"})
    other_fee: Decimal = Field(sa_column=Column("other_amount", Numeric(18, 2), nullable=False, default=Decimal("0"), comment="其他津贴金额；可正可负，单位：元"))
    bonus: Decimal = Field(sa_column=Column("adjustment_amount", Numeric(18, 2), nullable=False, default=Decimal("0"), comment="人工奖扣调整金额；可正可负，单位：元"))
    should_pay: Decimal = Field(sa_column=Column("payable_amount", Numeric(18, 2), nullable=False, comment="应计津贴合计；不表示已发放，单位：元"))
    remark: str = Field(default="", sa_type=Text, nullable=False, sa_column_kwargs={"comment": "核算备注；敏感级别：内部"})
    calculated_at: datetime = Field(default_factory=utc_now, sa_type=DateTime(timezone=True), nullable=False, sa_column_kwargs={"comment": "最近核算时间"})
