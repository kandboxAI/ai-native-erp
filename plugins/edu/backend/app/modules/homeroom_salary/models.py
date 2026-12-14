"""班主任基础管理津贴规则与月度核算模型。

保留模块导入名 homeroom_salary 以兼容现有管理端路径；数据库注释和业务文案均按“津贴”表达，
不把该模块视为正式 HR 薪资或发薪系统。
"""

from datetime import date as PyDate, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import CheckConstraint, Column, Date as SQLDate, Index, Integer, JSON, Numeric, String, Text, text
from sqlmodel import Field, SQLModel

from app.framework.db.models import (
    audit_user_field,
    created_at_field,
    deleted_at_field,
    flex_form_field,
    id_field,
    org_field,
    updated_at_field,
)


class SalaryAudit(SQLModel):
    id: UUID = id_field()
    org_id: UUID = org_field(index=False)
    version: int = Field(default=1, nullable=False, sa_column_kwargs={"comment": "乐观锁版本号"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人")
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field("删除人")
    flex_form: dict[str, Any] = flex_form_field()


class EduHomeroomSalaryRule(SalaryAudit, table=True):
    __tablename__ = "edu_homeroom_base_allowance_rule"
    __table_args__ = (
        Index(
            "uk_edu_homeroom_base_allowance_rule_org_category",
            "org_id",
            "category_code",
            unique=True,
            postgresql_where=text("deleted_at is null"),
        ),
        CheckConstraint(
            "base_student_count >= 0 AND minimum_allowance_amount >= 0 "
            "AND excess_student_amount >= 0 AND work_study_student_amount >= 0",
            name="nonnegative",
        ),
        {"comment": "班主任基础管理津贴规则；一行代表一个组织一个班主任类别当前使用的一套规则。"},
    )

    category_code: str = Field(default="unassigned", max_length=32, nullable=False,
        sa_column_kwargs={"server_default": text("'unassigned'"), "comment": "适用班主任类别；字典 edu_homeroom_category；unassigned 保留旧版通用规则作为兼容默认"})

    threshold: int = Field(sa_column=Column("base_student_count", Integer, nullable=False, default=40, comment="基础在校人数"))
    minimum_fee: Decimal = Field(sa_column=Column("minimum_allowance_amount", Numeric(18, 2), nullable=False, default=Decimal("3600"), comment="最低班级管理津贴金额；单位：元"))
    extra_rate: Decimal = Field(sa_column=Column("excess_student_amount", Numeric(18, 2), nullable=False, default=Decimal("60"), comment="超过基础人数后每名在校学生津贴；单位：元/人"))
    student_rate: Decimal = Field(sa_column=Column("work_study_student_amount", Numeric(18, 2), nullable=False, default=Decimal("20"), comment="每名勤工学生管理津贴；单位：元/人"))


class EduHomeroomSalary(SalaryAudit, table=True):
    __tablename__ = "edu_homeroom_base_allowance"
    __table_args__ = (
        Index(
            "uk_edu_homeroom_base_allowance_org_id_month_class_id",
            "org_id",
            "month",
            "class_id",
            unique=True,
            postgresql_where=text("deleted_at is null"),
        ),
        CheckConstraint("extract(day from month)=1", name="month_first_day"),
        CheckConstraint(
            "enrolled_count >= work_study_count AND class_size >= enrolled_count "
            "AND enrolled_count >= 0 AND work_study_count >= 0",
            name="counts",
        ),
        CheckConstraint("base_allowance_amount = class_allowance_amount + student_allowance_amount", name="amount_sum"),
        {"comment": "班主任月度基础管理津贴；一行代表一个班级一个月份的核算快照。"},
    )

    month: PyDate = Field(sa_column=Column(SQLDate, nullable=False, comment="核算月份；固定为当月第一天"))
    count_date: PyDate = Field(sa_column=Column(SQLDate, nullable=False, comment="学生人数统计日期"))
    class_id: UUID = Field(foreign_key="edu_class.id", index=True, nullable=False, sa_column_kwargs={"comment": "核算班级"})
    teacher_id: UUID = Field(foreign_key="edu_teacher.id", index=True, nullable=False, sa_column_kwargs={"comment": "生成时首位有效班主任"})
    class_no: str = Field(sa_column=Column("class_no_snapshot", String(64), nullable=False, comment="生成时班级编号快照"))
    class_name: str = Field(sa_column=Column("class_name_snapshot", String(128), nullable=False, comment="生成时班级名称快照"))
    teacher: str = Field(sa_column=Column("teacher_name_snapshot", String(1024), nullable=False, comment="生成时全部有效班主任姓名快照；敏感级别：个人"))
    category: str = Field(sa_column=Column("category_code", String(32), nullable=False, default="unassigned", comment="班主任类别；字典 edu_homeroom_category"))
    class_size: int = Field(default=0, nullable=False, sa_column_kwargs={"comment": "班级总人数"})
    enrolled: int = Field(sa_column=Column("enrolled_count", Integer, nullable=False, default=0, comment="在校人数；含勤工俭学的在籍学生"))
    work_study: int = Field(sa_column=Column("work_study_count", Integer, nullable=False, default=0, comment="勤工俭学人数；在校人数中已标记勤工俭学的学生"))
    rule_snapshot: dict[str, Any] = Field(default_factory=dict, sa_type=JSON, nullable=False, sa_column_kwargs={"comment": "本次核算使用的规则快照；不保存实体 ID 数组"})
    class_manage_fee: Decimal = Field(sa_column=Column("class_allowance_amount", Numeric(18, 2), nullable=False, default=Decimal("0"), comment="班级管理津贴金额；单位：元"))
    student_manage_fee: Decimal = Field(sa_column=Column("student_allowance_amount", Numeric(18, 2), nullable=False, default=Decimal("0"), comment="勤工学生管理津贴金额；单位：元"))
    base_salary: Decimal = Field(sa_column=Column("base_allowance_amount", Numeric(18, 2), nullable=False, default=Decimal("0"), comment="基础管理津贴合计；单位：元"))
    remark: str = Field(default="", sa_type=Text, nullable=False, sa_column_kwargs={"comment": "核算备注；敏感级别：内部"})
