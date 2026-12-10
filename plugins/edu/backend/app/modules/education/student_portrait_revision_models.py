"""画像来源关联：原始访谈与录音的版本指纹，不用 JSON 保存关联 ID。"""
from datetime import datetime
from uuid import UUID
from sqlalchemy import Index, text
from sqlmodel import SQLModel, Field
from app.framework.db.models import (id_field, org_field, created_at_field, updated_at_field,
    audit_user_field, deleted_at_field, flex_form_field)


class EduStuPortraitSource(SQLModel, table=True):
    __tablename__ = "edu_stu_portrait_source"
    __table_args__ = (
        Index("idx_edu_stu_portrait_source_portrait_id", "portrait_id"),
        {"comment": "学生画像来源：一行关联一次画像与一条访谈及可选的已校对录音，冻结当时来源指纹"},
    )
    id: UUID = id_field()
    org_id: UUID = org_field(ondelete="RESTRICT")
    portrait_id: UUID = Field(foreign_key="edu_stu_portrait.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "画像版本；引用 edu_stu_portrait.id"})
    log_id: UUID = Field(foreign_key="edu_stu_class_log.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "个别学生访谈；引用 edu_stu_class_log.id"})
    recording_id: UUID | None = Field(default=None, foreign_key="edu_stu_class_log_recording.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "已校对录音；引用 edu_stu_class_log_recording.id；纯文字访谈为空"})
    source_hash_snapshot: str = Field(max_length=64, sa_column_kwargs={"comment": "取数时访谈及录音版本、人工摘要的 SHA-256；用于变更追踪，不保存原始语音或转写"})
    created_at: datetime = created_at_field()
    updated_at: datetime = updated_at_field()
    created_by: UUID | None = audit_user_field("生成人", ondelete="SET NULL")
    updated_by: UUID | None = audit_user_field("修改人", ondelete="SET NULL")
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field("删除人", ondelete="SET NULL")
    flex_form: dict = flex_form_field()
