"""访谈录音及逐句转写；只向具有班务日志内部权限的人员开放。"""
from datetime import datetime
from uuid import UUID

from sqlalchemy import CheckConstraint, Index, Text, text
from sqlmodel import Field, SQLModel

from app.framework.db.models import (
    id_field, org_field, created_at_field, updated_at_field, audit_user_field,
    deleted_at_field, flex_form_field,
)


class RecordingFields(SQLModel):
    id: UUID = id_field()
    org_id: UUID = org_field(ondelete="RESTRICT")
    created_at: datetime = created_at_field()
    updated_at: datetime = updated_at_field()
    created_by: UUID | None = audit_user_field("创建人", ondelete="SET NULL")
    updated_by: UUID | None = audit_user_field("修改人", ondelete="SET NULL")
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field("删除人", ondelete="SET NULL")
    flex_form: dict = flex_form_field()


class EduClassLogRecording(RecordingFields, table=True):
    __tablename__ = "edu_stu_class_log_recording"
    __table_args__ = (
        Index("idx_edu_stu_class_log_recording_log_id", "log_id"),
        Index("uk_edu_stu_class_log_recording_file_id", "file_id", unique=True),
        CheckConstraint("duration_ms > 0 AND duration_ms <= 3600000", name="duration_range"),
        {"comment": "访谈录音：一行表示一份班务日志录音及当前转写任务；不向监护人开放"},
    )
    log_id: UUID = Field(foreign_key="edu_stu_class_log.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "所属班务日志；引用 edu_stu_class_log.id"})
    file_id: UUID = Field(foreign_key="file_attachment.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "原始录音；引用 file_attachment.id；个人信息，仅内部授权访问"})
    duration_ms: int = Field(sa_column_kwargs={"comment": "客户端记录的录音时长，毫秒；仅展示，不作为服务商计费依据"})
    status_code: str = Field(default="ready", max_length=32, sa_column_kwargs={"comment": "转写状态；字典 edu_class_log_transcription_status"})
    provider_task_no: str | None = Field(default=None, max_length=128, sa_column_kwargs={"comment": "百炼转写任务外部编号；非内部 UUID；不向客户端返回"})
    provider_model: str = Field(default="fun-asr", max_length=64, sa_column_kwargs={"comment": "实际转写模型程序名称"})
    error_message: str = Field(default="", max_length=300, sa_column_kwargs={"comment": "可向用户展示的错误说明；不保存服务商原始错误或临时链接"})
    version_no: int = Field(default=1, sa_column_kwargs={"comment": "任务及校对的乐观锁版本号"})
    is_reviewed: bool = Field(default=False, sa_column_kwargs={"comment": "是否已人工校对；系统识别结果默认为否"})


class EduClassLogSegment(RecordingFields, table=True):
    __tablename__ = "edu_stu_class_log_segment"
    __table_args__ = (
        Index("uk_edu_stu_class_log_segment_recording_id_sort_no", "recording_id", "sort_no", unique=True,
              postgresql_where=text("deleted_at IS NULL")),
        CheckConstraint("begin_ms >= 0 AND end_ms >= begin_ms", name="time_range"),
        {"comment": "访谈逐句转写：一行表示一段带时间及说话人的机器转写与人工校对结果"},
    )
    recording_id: UUID = Field(foreign_key="edu_stu_class_log_recording.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "所属录音；引用 edu_stu_class_log_recording.id"})
    sort_no: int = Field(sa_column_kwargs={"comment": "录音内句子顺序，从零开始"})
    begin_ms: int = Field(sa_column_kwargs={"comment": "开始位置，毫秒；服务商返回的原始时间戳"})
    end_ms: int = Field(sa_column_kwargs={"comment": "结束位置，毫秒；服务商返回的原始时间戳"})
    speaker_key_original: str = Field(max_length=64, sa_column_kwargs={"comment": "机器分配的原始说话人标识；不表示真实身份"})
    speaker_key: str = Field(max_length=64, sa_column_kwargs={"comment": "当前说话人标识；允许人工纠正归属"})
    speaker_label: str = Field(max_length=64, sa_column_kwargs={"comment": "人工标注的说话人显示名称；个人信息"})
    speaker_role_key: str = Field(default="", max_length=32, sa_column_kwargs={"server_default": "", "comment": "人工确认的发言人身份程序标识；student、homeroom_teacher、teacher、guardian、counselor、school_staff；空值表示身份未确认"})
    text_original: str = Field(sa_type=Text, sa_column_kwargs={"comment": "原始机器转写；个人信息，自由文本，不向通用 AI 检索发布"})
    text: str = Field(sa_type=Text, sa_column_kwargs={"comment": "人工校对后的文字；个人信息，自由文本，不向通用 AI 检索发布"})
