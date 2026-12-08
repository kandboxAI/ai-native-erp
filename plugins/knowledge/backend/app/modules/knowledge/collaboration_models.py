"""按共享知识库归属的协作会话和只追加消息。"""

from datetime import datetime
from uuid import UUID

from sqlalchemy import Column, Index, Text, UniqueConstraint
from sqlmodel import Field, SQLModel

from app.framework.db.models import audit_user_field, created_at_field, flex_form_field, id_field, org_field, updated_at_field


class KbBaseChatSession(SQLModel, table=True):
    __tablename__ = "kb_base_chat_session"
    __table_args__ = (
        UniqueConstraint("knowledge_base_id", "created_by", "command_no", name="uk_kb_base_chat_session_command"),
        Index("idx_kb_base_chat_session_base_id", "knowledge_base_id", "id"),
        {"comment": "共享知识库协作会话；归属一个知识库，访问权限继承该共享知识库清单"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(index=False, ondelete="RESTRICT")
    knowledge_base_id: UUID = Field(foreign_key="kb_knowledge_base.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "归属共享知识库"})
    title: str = Field(max_length=128, sa_column_kwargs={"comment": "会话标题"})
    command_no: UUID = Field(sa_column_kwargs={"comment": "创建会话的客户端幂等编号"})
    last_event_no: int = Field(default=0, sa_column_kwargs={"comment": "本会话已提交的最后消息序号"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("会话创建人", ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("最后更新人", ondelete="RESTRICT")
    flex_form: dict = flex_form_field()


class KbBaseChatMessageLog(SQLModel, table=True):
    __tablename__ = "kb_base_chat_message_log"
    __table_args__ = (
        UniqueConstraint("session_id", "event_no", name="uk_kb_base_chat_message_log_session_event"),
        UniqueConstraint("session_id", "created_by", "command_no", name="uk_kb_base_chat_message_log_command"),
        {"comment": "共享知识库只追加聊天记录；每行代表一条已发送的成员消息"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(index=False, ondelete="RESTRICT")
    session_id: UUID = Field(foreign_key="kb_base_chat_session.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "归属协作会话"})
    event_no: int = Field(sa_column_kwargs={"comment": "会话内单调递增的消息序号"})
    command_no: UUID = Field(sa_column_kwargs={"comment": "发送消息的客户端幂等编号"})
    content: str = Field(sa_column=Column(Text, nullable=False, comment="成员可见的消息正文；可能包含内部信息"))
    author_snapshot: str = Field(max_length=128, sa_column_kwargs={"comment": "发送时的成员显示名称"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("消息发送者", ondelete="RESTRICT")
