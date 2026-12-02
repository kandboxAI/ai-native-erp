"""Core 通用待办的自动检查配置、运行记录和证据。"""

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
    flex_form_field,
    id_field,
    org_field,
    updated_at_field,
    utc_now,
)


class SysTodoAutomation(SQLModel, table=True):
    __tablename__ = "sys_todo_automation"
    __table_args__ = (
        Index("uk_sys_todo_automation_todo_id", "todo_id", unique=True),
        {"comment": "待办自动检查配置；检查计划只能引用已注册的受控检查器。"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(ondelete="RESTRICT")
    todo_id: UUID = Field(foreign_key="sys_todo.id", ondelete="CASCADE", sa_column_kwargs={"comment": "待办；一项待办一份检查配置"})
    todo_type_key: str = Field(max_length=128, sa_column_kwargs={"comment": "待办类型快照"})
    checker_key: str = Field(max_length=128, sa_column_kwargs={"comment": "已注册的受控检查器"})
    policy_code: str = Field(max_length=32, sa_column_kwargs={"comment": "advisory / auto_complete / human_required"})
    trigger_code: str = Field(default="event_or_schedule", max_length=32, sa_column_kwargs={"comment": "触发方式"})
    plan_version: int = Field(default=1, sa_column_kwargs={"server_default": text("1"), "comment": "检查计划版本"})
    plan_json: dict[str, Any] = Field(default_factory=dict, sa_type=JSONB, sa_column_kwargs={"server_default": text("'{}'::jsonb"), "comment": "结构化检查计划；禁止任意代码"})
    is_enabled: bool = bool_field("是否启用", default=True)
    last_run_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), sa_column_kwargs={"comment": "最近一次检查时间"})
    next_run_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), sa_column_kwargs={"comment": "下一次计划检查时间"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人", ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人", ondelete="RESTRICT")
    flex_form: dict[str, Any] = flex_form_field()


class SysTodoAutomationRun(SQLModel, table=True):
    __tablename__ = "sys_todo_automation_run"
    __table_args__ = (
        Index("idx_sys_todo_automation_run_automation_id_created_at", "automation_id", "created_at"),
        {"comment": "待办自动检查执行记录；保留模型、提示词版本和结构化判定。"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(ondelete="RESTRICT")
    automation_id: UUID = Field(foreign_key="sys_todo_automation.id", ondelete="CASCADE", sa_column_kwargs={"comment": "检查配置"})
    trigger_code: str = Field(max_length=32, sa_column_kwargs={"comment": "本次触发方式"})
    status_code: str = Field(max_length=32, sa_column_kwargs={"comment": "queued / running / passed / failed / inconclusive / error"})
    decision_code: str | None = Field(default=None, max_length=32, sa_column_kwargs={"comment": "complete / not_complete / needs_human"})
    confidence: float | None = Field(default=None, sa_column_kwargs={"comment": "模型置信度；仅作为审计信息，不能替代策略"})
    model_key: str | None = Field(default=None, max_length=128, sa_column_kwargs={"comment": "执行模型标识"})
    prompt_version: str | None = Field(default=None, max_length=64, sa_column_kwargs={"comment": "提示词版本"})
    started_at: datetime = Field(default_factory=utc_now, sa_type=DateTime(timezone=True), sa_column_kwargs={"server_default": text("now()"), "comment": "开始时间"})
    finished_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), sa_column_kwargs={"comment": "结束时间"})
    result_summary: str | None = Field(default=None, sa_type=Text, sa_column_kwargs={"comment": "结构化结果摘要；不保存不必要的敏感原文"})
    error_code: str | None = Field(default=None, max_length=128, sa_column_kwargs={"comment": "失败编码"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("发起人", ondelete="RESTRICT")


class SysTodoAutomationEvidence(SQLModel, table=True):
    __tablename__ = "sys_todo_automation_evidence"
    __table_args__ = (
        Index("idx_sys_todo_automation_evidence_run_id", "run_id"),
        {"comment": "自动检查使用的业务证据快照；多态来源不声明跨插件外键。"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(ondelete="RESTRICT")
    run_id: UUID = Field(foreign_key="sys_todo_automation_run.id", ondelete="CASCADE", sa_column_kwargs={"comment": "检查运行"})
    evidence_type_code: str = Field(max_length=64, sa_column_kwargs={"comment": "证据类型"})
    source_plugin_key: str | None = Field(default=None, max_length=64, sa_column_kwargs={"comment": "来源插件"})
    source_type_code: str | None = Field(default=None, max_length=128, sa_column_kwargs={"comment": "来源对象类型"})
    source_id: UUID | None = Field(default=None, index=True, sa_column_kwargs={"comment": "多态来源对象 ID；不声明统一外键"})
    content_snapshot: str | None = Field(default=None, sa_type=Text, sa_column_kwargs={"comment": "脱敏后的证据摘要"})
    evidence_hash: str | None = Field(default=None, max_length=128, sa_column_kwargs={"comment": "证据摘要哈希"})
    is_sufficient: bool = bool_field("证据是否充分", default=False)
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("记录人", ondelete="RESTRICT")
