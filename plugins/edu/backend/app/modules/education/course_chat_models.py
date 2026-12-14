"""课程协作的服务端会话、成员、消息和执行记录。"""

from datetime import datetime
from uuid import UUID

from sqlalchemy import Column, DateTime, ForeignKey, Index, Text, UniqueConstraint, Uuid, text
from sqlmodel import Field, SQLModel

from app.framework.db.models import (
    audit_user_field, created_at_field, flex_form_field, id_field, org_field, updated_at_field,
)


class CourseChatRow(SQLModel):
    id: UUID = id_field()
    org_id: UUID = org_field(index=False, ondelete="RESTRICT")
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人", ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人", ondelete="RESTRICT")
    flex_form: dict = flex_form_field()


class CourseChatSpace(CourseChatRow, table=True):
    __tablename__ = "edu_res_chat_space"
    __table_args__ = (
        UniqueConstraint("course_id", name="uk_edu_res_chat_space_course_id"),
        {"comment": "试点课程协作空间；每门课程对应一个教研组聊天空间"},
    )

    course_id: UUID = Field(foreign_key="edu_course.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "课程"})
    name: str = Field(max_length=128, sa_column_kwargs={"comment": "教研组名称"})
    runner_user_id: UUID = Field(foreign_key="sys_user.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "专用执行账号"})


class CourseChatMember(CourseChatRow, table=True):
    __tablename__ = "edu_res_chat_member"
    __table_args__ = (
        UniqueConstraint("space_id", "user_id", name="uk_edu_res_chat_member_space_user"),
        {"comment": "课程协作空间成员；每行授予一个账号访问空间内共享会话的权利"},
    )

    space_id: UUID = Field(foreign_key="edu_res_chat_space.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "课程协作空间"})
    user_id: UUID = Field(foreign_key="sys_user.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "成员账号"})


class CourseChatSession(CourseChatRow, table=True):
    __tablename__ = "edu_res_chat_session"
    __table_args__ = {"comment": "课程协作共享会话；每行是一个可持续讨论的主题"}

    space_id: UUID = Field(foreign_key="edu_res_chat_space.id", ondelete="RESTRICT", index=True, sa_column_kwargs={"comment": "课程协作空间"})
    title: str = Field(max_length=128, sa_column_kwargs={"comment": "共享会话主题"})
    last_event_no: int = Field(default=0, sa_column_kwargs={"comment": "本会话已提交的最后事件序号"})


class CourseChatEvent(SQLModel, table=True):
    __tablename__ = "edu_res_chat_event_log"
    __table_args__ = (
        UniqueConstraint("session_id", "event_no", name="uk_edu_res_chat_event_log_session_event"),
        UniqueConstraint("session_id", "created_by", "command_no", name="uk_edu_res_chat_event_log_command"),
        {"comment": "课程会话只追加事件；每行是一条对成员可见的消息或状态更新"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(index=False, ondelete="RESTRICT")
    session_id: UUID = Field(foreign_key="edu_res_chat_session.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "共享会话"})
    event_no: int = Field(sa_column_kwargs={"comment": "共享会话内单调递增的事件序号"})
    event_key: str = Field(max_length=32, sa_column_kwargs={"comment": "事件类型程序标识"})
    command_no: UUID | None = Field(default=None, sa_column_kwargs={"comment": "发送者提供的幂等命令编号"})
    root_message_id: UUID | None = Field(default=None, foreign_key="edu_res_chat_event_log.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "讨论串起始消息；主会话为空"})
    turn_id: UUID | None = Field(default=None, sa_column=Column(Uuid, ForeignKey(
        "edu_res_chat_turn.id", name="fk_edu_res_chat_event_log_turn_id", ondelete="RESTRICT", use_alter=True,
    ), comment="AI执行轮次；普通人类消息为空"))
    file_id: UUID | None = Field(default=None, foreign_key="file_attachment.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "确认发布的交付件文件"})
    content: str = Field(default="", sa_column=Column(Text, nullable=False, comment="成员可见的消息正文或状态说明"))
    author_snapshot: str = Field(max_length=128, sa_column_kwargs={"comment": "发送当时的显示名称"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("事件操作者", ondelete="RESTRICT")


class CourseChatTurn(CourseChatRow, table=True):
    __tablename__ = "edu_res_chat_turn"
    __table_args__ = (
        UniqueConstraint("source_message_id", name="uk_edu_res_chat_turn_source_message_id"),
        Index("idx_edu_res_chat_turn_session_queue", "session_id", "created_at", "id",
              postgresql_where=text("status_code = 'queued'")),
        Index("uk_edu_res_chat_turn_active_session", "session_id", unique=True,
              postgresql_where=text("status_code in ('running', 'stopping')")),
        {"comment": "课程共享会话的 AI 执行轮次；每个会话最多一个执行中或停止中的轮次"},
    )

    session_id: UUID = Field(foreign_key="edu_res_chat_session.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "共享会话"})
    source_message_id: UUID = Field(foreign_key="edu_res_chat_event_log.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "触发 AI 的教师消息"})
    wants_document: bool = Field(default=False, sa_column_kwargs={"comment": "是否由教师明确请求生成 Word 交付件"})
    status_code: str = Field(max_length=32, sa_column_kwargs={"comment": "执行状态；字典 edu_res_chat_turn_status"})
    lease_no: UUID | None = Field(default=None, sa_column_kwargs={"comment": "本轮租约编号；客户端需持有才可续租与提交"})
    lease_expires_at: datetime | None = Field(default=None, sa_column=Column(DateTime(timezone=True), comment="租约过期时刻"))
    runner_user_id: UUID | None = Field(default=None, foreign_key="sys_user.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "领取轮次时的专用执行账号"})
    candidate_file_id: UUID | None = Field(default=None, foreign_key="file_attachment.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "等待教师确认的候选交付件"})
