"""班主任督察加扣分记录模型。"""

from datetime import date as PyDate, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import CheckConstraint, Column, Date as SQLDate, Index, Numeric, String, Text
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


class EduHomeroomLedger(SQLModel, table=True):
    """一行代表某班级在某日的一笔班主任考核加扣分。"""

    __tablename__ = "edu_homeroom_ledger"
    __table_args__ = (
        Index("uk_edu_homeroom_ledger_created_by_request_id", "created_by", "request_id", unique=True),
        Index("idx_edu_homeroom_ledger_org_id_class_id_record_date", "org_id", "class_id", "record_date"),
        CheckConstraint("score <> 0 AND score BETWEEN -1000 AND 1000", name="score_range"),
        {"comment": "班主任督察加扣分记录；一行代表某班级某日的一笔考核分值。"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(index=False)
    class_id: UUID = Field(foreign_key="edu_class.id", index=True, nullable=False, sa_column_kwargs={"comment": "被考核班级"})
    teacher_id: UUID = Field(foreign_key="edu_teacher.id", index=True, nullable=False, sa_column_kwargs={"comment": "登记时首位有效班主任；全部姓名保存在教师姓名快照"})
    class_name: str = Field(sa_column=Column("class_name_snapshot", String(128), nullable=False, comment="登记时班级名称快照"))
    teacher: str = Field(sa_column=Column("teacher_name_snapshot", String(1024), nullable=False, comment="登记时全部有效班主任姓名快照；敏感级别：个人"))
    date: PyDate = Field(sa_column=Column("record_date", SQLDate, nullable=False, comment="督察登记日期"))
    bucket: str = Field(sa_column=Column("ledger_type_code", String(32), nullable=False, comment="账本类型；字典 edu_homeroom_ledger_type"))
    item_key: str = Field(default="", max_length=64, nullable=False, sa_column_kwargs={"comment": "固定考核项目稳定标识；空表示未分项"})
    item_label: str = Field(sa_column=Column("item_name_snapshot", String(128), nullable=False, comment="登记时考核项目名称快照"))
    score: Decimal = Field(sa_type=Numeric(18, 2), nullable=False, sa_column_kwargs={"comment": "加扣分值；正数加分、负数扣分"})
    note: str = Field(default="", sa_type=Text, nullable=False, sa_column_kwargs={"comment": "登记说明；敏感级别：内部"})
    source: str = Field(sa_column=Column("source_code", String(16), nullable=False, comment="登记来源；字典 edu_homeroom_record_source"))
    recorder: str = Field(sa_column=Column("recorder_name_snapshot", String(128), nullable=False, comment="登记人姓名快照；敏感级别：个人"))
    request_id: UUID = Field(nullable=False, sa_column_kwargs={"comment": "客户端幂等请求标识"})
    version: int = Field(default=1, nullable=False, sa_column_kwargs={"comment": "乐观锁版本号"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("登记账号")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改账号")
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field("删除账号")
    flex_form: dict[str, Any] = flex_form_field()
