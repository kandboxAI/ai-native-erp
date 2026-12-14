"""团课与团组织活动留档，参与学生用关系表维护。"""
from datetime import date, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import Index, Text, UniqueConstraint
from sqlmodel import Field, SQLModel

from app.framework.db.models import (
    audit_user_field, created_at_field, deleted_at_field, flex_form_field,
    id_field, org_field, updated_at_field,
)


class EduStuLeagueRecord(SQLModel, table=True):
    __tablename__ = "edu_stu_league_record"
    __table_args__ = (
        Index("idx_edu_stu_league_record_org_id_record_date", "org_id", "record_date"),
        {"comment": "团委工作记录；一行为一次团课学习或团组织活动的留档"},
    )
    id: UUID = id_field()
    org_id: UUID = org_field(index=False, ondelete="RESTRICT")
    record_type_code: str = Field(max_length=32, nullable=False, sa_column_kwargs={"comment": "记录类型；字典 edu_league_record_type"})
    title: str = Field(max_length=200, nullable=False, sa_column_kwargs={"comment": "记录标题；自由文本，默认不向AI发布"})
    record_date: date = Field(nullable=False, sa_column_kwargs={"comment": "团课或活动发生日期"})
    location: str | None = Field(default=None, max_length=200, sa_column_kwargs={"comment": "活动地点描述；自由文本，默认不向AI发布"})
    content: str = Field(default="", sa_type=Text, nullable=False, sa_column_kwargs={"comment": "学习内容或活动情况；自由文本，默认不向AI发布"})
    recorder_name_snapshot: str = Field(max_length=128, nullable=False, sa_column_kwargs={"comment": "创建时记录人显示名称快照；敏感：个人信息"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("记录创建人；引用sys_user.id", ondelete="SET NULL")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("最后修改人；引用sys_user.id", ondelete="SET NULL")
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field("删除人；引用sys_user.id", ondelete="SET NULL")
    flex_form: dict[str, Any] = flex_form_field()


class EduStuLeagueRecordStudent(SQLModel, table=True):
    __tablename__ = "edu_stu_league_record_student"
    __table_args__ = (
        UniqueConstraint("record_id", "student_id", name="uk_edu_stu_league_record_student_record_id_student_id"),
        Index("idx_edu_stu_league_record_student_student_id", "student_id"),
        {"comment": "团委工作记录参与学生；一行为一名学生参与一次团课或活动，不代表团籍状态变更"},
    )
    id: UUID = id_field()
    org_id: UUID = org_field(index=False, ondelete="RESTRICT")
    record_id: UUID = Field(foreign_key="edu_stu_league_record.id", ondelete="CASCADE", sa_column_kwargs={"comment": "所属团委工作记录"})
    student_id: UUID = Field(foreign_key="edu_student.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "参与学生；敏感：个人信息"})
    student_name_snapshot: str = Field(max_length=128, nullable=False, sa_column_kwargs={"comment": "登记参与时的学生姓名快照；敏感：个人信息"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("登记人；引用sys_user.id", ondelete="SET NULL")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人；引用sys_user.id", ondelete="SET NULL")
    flex_form: dict[str, Any] = flex_form_field()
