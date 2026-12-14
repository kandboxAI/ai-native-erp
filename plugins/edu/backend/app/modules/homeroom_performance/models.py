"""班主任月度绩效名单模型。"""

from datetime import date as PyDate, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import CheckConstraint, Column, Date as SQLDate, Index, Integer, String, Text, text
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


class EduHomeroomPerformance(SQLModel, table=True):
    """一行代表一个班级在一个月份的班主任绩效考核名单快照。"""

    __tablename__ = "edu_homeroom_performance"
    __table_args__ = (
        Index(
            "uk_edu_homeroom_performance_org_id_month_class_id",
            "org_id",
            "month",
            "class_id",
            unique=True,
            postgresql_where=text("deleted_at is null"),
        ),
        CheckConstraint("extract(day from month)=1", name="month_first_day"),
        {"comment": "班主任月度绩效名单；分数、排名和档次根据督察记录实时计算。"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(index=False)
    month: PyDate = Field(sa_column=Column(SQLDate, nullable=False, comment="考核月份；固定为当月第一天"))
    class_id: UUID = Field(foreign_key="edu_class.id", index=True, nullable=False, sa_column_kwargs={"comment": "考核班级"})
    teacher_id: UUID = Field(foreign_key="edu_teacher.id", index=True, nullable=False, sa_column_kwargs={"comment": "生成时首位有效班主任"})
    class_no: str = Field(sa_column=Column("class_no_snapshot", String(64), nullable=False, comment="生成时班级编号快照"))
    class_name: str = Field(sa_column=Column("class_name_snapshot", String(128), nullable=False, comment="生成时班级名称快照"))
    teacher: str = Field(sa_column=Column("teacher_name_snapshot", String(1024), nullable=False, comment="生成时全部有效班主任姓名快照；敏感级别：个人"))
    category: str = Field(sa_column=Column("category_code", String(32), nullable=False, default="unassigned", comment="班主任类别；字典 edu_homeroom_category"))
    remark: str = Field(default="", sa_type=Text, nullable=False, sa_column_kwargs={"comment": "考核备注；敏感级别：内部"})
    version: int = Field(default=1, nullable=False, sa_column_kwargs={"comment": "乐观锁版本号"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("月度生成人")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人；含考核备注维护")
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field("删除人")
    flex_form: dict[str, Any] = flex_form_field()


class EduHomeroomPerformanceGradeRule(SQLModel, table=True):
    """一行代表一个组织一个班主任类别当前使用的绩效考核档次名额。"""

    __tablename__ = "edu_homeroom_performance_grade_rule"
    __table_args__ = (
        Index(
            "uk_edu_homeroom_performance_grade_rule_org_category",
            "org_id",
            "category_code",
            unique=True,
            postgresql_where=text("deleted_at is null"),
        ),
        CheckConstraint("a_count >= 0 AND c_count >= 0", name="nonnegative"),
        {"comment": "班主任绩效考核准则；一行代表一个组织一个班主任类别当前的 A、C 档名额，其余名次为 B。"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(index=False)
    category_code: str = Field(default="unassigned", max_length=32, nullable=False,
        sa_column_kwargs={"server_default": text("'unassigned'"), "comment": "适用班主任类别；字典 edu_homeroom_category；unassigned 保留旧版通用规则作为兼容默认"})

    a_count: int = Field(default=2, sa_column=Column(Integer, nullable=False, server_default=text("2"), comment="A 档名额；按排名从高到低占用，默认 2"))
    c_count: int = Field(default=2, sa_column=Column(Integer, nullable=False, server_default=text("2"), comment="C 档名额；A 档占用后从排名末尾占用，默认 2。其余名次为 B"))
    version: int = Field(default=1, nullable=False, sa_column_kwargs={"comment": "乐观锁版本号"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人")
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field("删除人")
    flex_form: dict[str, Any] = flex_form_field()
