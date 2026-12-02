"""通用工单领域模型；不引用 inv 或其他业务插件的 ORM 表。"""

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import DateTime, Index, Text, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlmodel import Field, SQLModel

from app.framework.db.models import (
    audit_user_field,
    bool_field,
    created_at_field,
    deleted_at_field,
    flex_form_field,
    id_field,
    org_field,
    updated_at_field,
    utc_now,
)


class TktTicket(SQLModel, table=True):
    """通用工单主记录；报修只是 ticket_type_code=repair 的一种类型。"""

    __tablename__ = "tkt_ticket"
    __table_args__ = (
        Index("uk_tkt_ticket_org_id_ticket_no", "org_id", "ticket_no", unique=True, postgresql_where=text("deleted_at is null")),
        Index("idx_tkt_ticket_org_id_status_code", "org_id", "status_code"),
        {"comment": "通用工单；跨插件对象使用受控多态引用，不声明 inv 外键。"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(ondelete="RESTRICT")
    ticket_no: str = Field(max_length=64, nullable=False, sa_column_kwargs={"comment": "组织内工单编号"})
    ticket_type_code: str = Field(max_length=64, nullable=False, sa_column_kwargs={"comment": "工单类型；字典或 tkt_ticket_type.type_code"})
    title: str = Field(max_length=256, nullable=False, sa_column_kwargs={"comment": "工单标题"})
    description: str | None = Field(default=None, sa_type=Text, sa_column_kwargs={"comment": "工单说明"})
    priority_code: str = Field(default="normal", max_length=32, nullable=False, sa_column_kwargs={"server_default": text("'normal'"), "comment": "优先级"})
    category_code: str | None = Field(default=None, max_length=64, sa_column_kwargs={"comment": "租户业务分类"})
    source_code: str = Field(default="manual", max_length=64, nullable=False, sa_column_kwargs={"server_default": text("'manual'"), "comment": "来源渠道"})
    requester_user_id: UUID | None = Field(default=None, foreign_key="sys_user.id", index=True, ondelete="SET NULL", sa_column_kwargs={"comment": "发起人"})
    requester_name_snapshot: str | None = Field(default=None, max_length=128, sa_column_kwargs={"comment": "发起人姓名快照"})
    requester_department_name_snapshot: str | None = Field(default=None, max_length=128, sa_column_kwargs={"comment": "发起人部门快照"})
    source_plugin_key: str | None = Field(default=None, max_length=64, sa_column_kwargs={"comment": "来源插件；不声明统一外键"})
    source_object_type_code: str | None = Field(default=None, max_length=128, sa_column_kwargs={"comment": "来源对象类型"})
    source_object_id: UUID | None = Field(default=None, index=True, sa_column_kwargs={"comment": "来源对象 ID"})
    related_object_type_code: str | None = Field(default=None, max_length=128, sa_column_kwargs={"comment": "关联对象类型，如 asset / room"})
    related_object_id: UUID | None = Field(default=None, index=True, sa_column_kwargs={"comment": "关联对象 ID；不声明跨插件外键"})
    related_object_no_snapshot: str | None = Field(default=None, max_length=128, sa_column_kwargs={"comment": "关联对象编号快照"})
    related_object_name_snapshot: str | None = Field(default=None, max_length=256, sa_column_kwargs={"comment": "关联对象名称快照"})
    location_text: str | None = Field(default=None, max_length=512, sa_column_kwargs={"comment": "位置描述"})
    contact_name: str | None = Field(default=None, max_length=128, sa_column_kwargs={"comment": "联系人"})
    contact_phone: str | None = Field(default=None, max_length=64, sa_column_kwargs={"comment": "联系电话"})
    status_code: str = Field(default="open", max_length=32, nullable=False, sa_column_kwargs={"server_default": text("'open'"), "comment": "当前状态"})
    current_owner_user_id: UUID | None = Field(default=None, foreign_key="sys_user.id", index=True, ondelete="SET NULL", sa_column_kwargs={"comment": "当前主负责人快照；真实分配见 assignment"})
    due_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), sa_column_kwargs={"comment": "处理截止时间"})
    started_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), sa_column_kwargs={"comment": "开始处理时间"})
    completed_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), sa_column_kwargs={"comment": "业务完成时间"})
    closed_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), sa_column_kwargs={"comment": "关闭时间"})
    closed_reason_code: str | None = Field(default=None, max_length=64, sa_column_kwargs={"comment": "关闭原因"})
    closed_note: str | None = Field(default=None, sa_type=Text, sa_column_kwargs={"comment": "关闭说明"})
    cancelled_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), sa_column_kwargs={"comment": "取消时间"})
    cancelled_by: UUID | None = audit_user_field("取消人", ondelete="SET NULL")
    version_no: int = Field(default=1, nullable=False, sa_column_kwargs={"server_default": text("1"), "comment": "乐观锁版本"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人", ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人", ondelete="RESTRICT")
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field("删除人", ondelete="RESTRICT")
    flex_form: dict[str, Any] = flex_form_field()


class TktTicketType(SQLModel, table=True):
    """工单类型配置；保存字段、状态、待办和自动检查策略。"""

    __tablename__ = "tkt_ticket_type"
    __table_args__ = (
        Index("uk_tkt_ticket_type_org_id_type_code", "org_id", "type_code", unique=True, postgresql_where=text("deleted_at is null")),
        {"comment": "通用工单类型配置；类型可以来自代码注册或租户配置。"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(ondelete="RESTRICT")
    type_code: str = Field(max_length=64, nullable=False, sa_column_kwargs={"comment": "类型编码"})
    type_name: str = Field(max_length=128, nullable=False, sa_column_kwargs={"comment": "类型名称"})
    description: str | None = Field(default=None, sa_type=Text, sa_column_kwargs={"comment": "类型说明"})
    status_scheme_code: str = Field(default="standard", max_length=64, nullable=False, sa_column_kwargs={"server_default": text("'standard'"), "comment": "状态方案"})
    field_schema: dict[str, Any] = Field(default_factory=dict, sa_type=JSONB, sa_column_kwargs={"server_default": text("'{}'::jsonb"), "comment": "动态字段方案"})
    workflow_key: str | None = Field(default=None, max_length=128, sa_column_kwargs={"comment": "可选工作流"})
    todo_policy_key: str = Field(default="standard", max_length=64, nullable=False, sa_column_kwargs={"server_default": text("'standard'"), "comment": "待办策略"})
    automation_policy_key: str = Field(default="human_required", max_length=64, nullable=False, sa_column_kwargs={"server_default": text("'human_required'"), "comment": "自动检查策略"})
    is_active: bool = bool_field("是否启用", default=True)
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人", ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人", ondelete="RESTRICT")
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field("删除人", ondelete="RESTRICT")
    flex_form: dict[str, Any] = flex_form_field()


class TktTicketAssignment(SQLModel, table=True):
    """工单人员分配；一个轮次可含负责人、协作人和验收人。"""

    __tablename__ = "tkt_ticket_assignment"
    __table_args__ = (
        Index("uk_tkt_ticket_assignment_ticket_user_role_round", "ticket_id", "user_id", "role_code", "assignment_round", unique=True),
        Index("idx_tkt_ticket_assignment_user_id_released_at", "user_id", "released_at"),
        {"comment": "工单人员分配；当前有效关系以 released_at 为空为准。"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(ondelete="RESTRICT")
    ticket_id: UUID = Field(foreign_key="tkt_ticket.id", index=True, ondelete="CASCADE", sa_column_kwargs={"comment": "工单"})
    user_id: UUID = Field(foreign_key="sys_user.id", index=True, ondelete="RESTRICT", sa_column_kwargs={"comment": "办理人"})
    role_code: str = Field(max_length=32, nullable=False, sa_column_kwargs={"comment": "owner / collaborator / reviewer"})
    is_primary: bool = bool_field("是否主分配", default=False)
    assignment_round: int = Field(default=1, nullable=False, sa_column_kwargs={"server_default": text("1"), "comment": "分配轮次"})
    assigned_at: datetime = Field(default_factory=utc_now, sa_type=DateTime(timezone=True), sa_column_kwargs={"server_default": text("now()"), "comment": "分配时间"})
    released_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), sa_column_kwargs={"comment": "释放时间"})
    user_name_snapshot: str | None = Field(default=None, max_length=128, sa_column_kwargs={"comment": "人员姓名快照"})
    department_name_snapshot: str | None = Field(default=None, max_length=128, sa_column_kwargs={"comment": "部门名称快照"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人", ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人", ondelete="RESTRICT")
    flex_form: dict[str, Any] = flex_form_field()


class TktTicketEvent(SQLModel, table=True):
    """工单不可变事件和进度记录。"""

    __tablename__ = "tkt_ticket_event"
    __table_args__ = (
        Index("idx_tkt_ticket_event_ticket_id_created_at", "ticket_id", "created_at"),
        {"comment": "工单追加式事件；状态变化不能只改主表。"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(ondelete="RESTRICT")
    ticket_id: UUID = Field(foreign_key="tkt_ticket.id", index=True, ondelete="CASCADE", sa_column_kwargs={"comment": "工单"})
    event_type_code: str = Field(max_length=64, nullable=False, sa_column_kwargs={"comment": "事件类型"})
    from_status_code: str | None = Field(default=None, max_length=32, sa_column_kwargs={"comment": "原状态"})
    to_status_code: str | None = Field(default=None, max_length=32, sa_column_kwargs={"comment": "目标状态"})
    actor_user_id: UUID | None = Field(default=None, foreign_key="sys_user.id", index=True, ondelete="SET NULL", sa_column_kwargs={"comment": "操作人"})
    actor_name_snapshot: str | None = Field(default=None, max_length=128, sa_column_kwargs={"comment": "操作人姓名快照"})
    note: str | None = Field(default=None, sa_type=Text, sa_column_kwargs={"comment": "进度说明"})
    payload: dict[str, Any] = Field(default_factory=dict, sa_type=JSONB, sa_column_kwargs={"server_default": text("'{}'::jsonb"), "comment": "结构化事件负载"})
    event_source_code: str = Field(default="user", max_length=32, nullable=False, sa_column_kwargs={"server_default": text("'user'"), "comment": "user / system / ai_check"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("记录人", ondelete="SET NULL")


class TktTicketComment(SQLModel, table=True):
    """工单评论；评论不自动改变工单状态。"""

    __tablename__ = "tkt_ticket_comment"
    __table_args__ = (
        Index("idx_tkt_ticket_comment_ticket_id_created_at", "ticket_id", "created_at"),
        {"comment": "工单评论；与状态事件分离。"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(ondelete="RESTRICT")
    ticket_id: UUID = Field(foreign_key="tkt_ticket.id", index=True, ondelete="CASCADE", sa_column_kwargs={"comment": "工单"})
    author_user_id: UUID = Field(foreign_key="sys_user.id", index=True, ondelete="RESTRICT", sa_column_kwargs={"comment": "评论人"})
    author_name_snapshot: str | None = Field(default=None, max_length=128, sa_column_kwargs={"comment": "评论人姓名快照"})
    visibility_code: str = Field(default="internal", max_length=32, nullable=False, sa_column_kwargs={"server_default": text("'internal'"), "comment": "internal / requester"})
    content: str = Field(sa_type=Text, nullable=False, sa_column_kwargs={"comment": "评论内容"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人", ondelete="RESTRICT")
    flex_form: dict[str, Any] = flex_form_field()
