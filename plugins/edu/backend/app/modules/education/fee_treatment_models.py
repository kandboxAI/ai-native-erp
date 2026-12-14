"""特殊待遇名单及学生名单；名单变更保留有效期间，已发布安排继续使用价格快照。"""
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, Index, text
from sqlmodel import Field, SQLModel

from app.framework.db.models import (
    id_field, org_field, created_at_field, updated_at_field, audit_user_field, flex_form_field,
)


class EduFeeTreatmentGroup(SQLModel, table=True):
    __tablename__ = "edu_fee_treatment_group"
    __table_args__ = ({"comment": "特殊待遇名单：一行为一所学校维护的一类收费待遇名单，供收费标准选择适用学生。"},)
    id: UUID = id_field()
    org_id: UUID = org_field(ondelete="RESTRICT")
    group_name: str = Field(max_length=128, sa_column_kwargs={"comment": "特殊待遇名单名称"})
    remark: str | None = Field(default=None, max_length=1000, sa_column_kwargs={"comment":"特殊待遇名单备注；个人信息，不进入AI"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人；引用 sys_user", ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人；引用 sys_user", ondelete="RESTRICT")
    flex_form: dict[str, Any] = flex_form_field()


class EduFeeTreatmentMember(SQLModel, table=True):
    __tablename__ = "edu_fee_treatment_member"
    __table_args__ = (
        CheckConstraint("valid_to IS NULL OR valid_to > valid_from", name="valid_period"),
        Index("uk_edu_fee_treatment_member_current", "group_id", "student_id", unique=True,
              postgresql_where=text("valid_to IS NULL")),
        {"comment": "特殊待遇名单成员：一行为学生在一个待遇名单中的一段有效关系；左闭右开，退出保留历史。"},
    )
    id: UUID = id_field()
    org_id: UUID = org_field(ondelete="RESTRICT")
    group_id: UUID = Field(foreign_key="edu_fee_treatment_group.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "特殊待遇名单；引用 edu_fee_treatment_group"})
    student_id: UUID = Field(foreign_key="edu_student.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "学生；引用 edu_student；敏感：个人"})
    valid_from: datetime = Field(sa_type=DateTime(timezone=True), sa_column_kwargs={"comment": "加入时间；含此时刻"})
    valid_to: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), sa_column_kwargs={"comment": "退出时间；不含此时刻，空表示持续有效"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人；引用 sys_user", ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人；引用 sys_user", ondelete="RESTRICT")
    flex_form: dict[str, Any] = flex_form_field()
