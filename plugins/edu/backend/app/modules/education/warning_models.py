"""学业预警：一名学生、一种规则，同时只有一张未解除的预警。"""

from datetime import date, datetime
from typing import Any
from uuid import UUID

from decimal import Decimal

from sqlalchemy import DateTime, Index, Numeric, Text, text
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
)


class EduWarnRule(SQLModel, table=True):
    """学业预警规则开关：一行是一条系统固定规则在本租户是否启用。"""

    __tablename__ = "edu_warn_rule"
    __table_args__ = (
        Index("uk_edu_warn_rule_org_id_rule_code", "org_id", "rule_code", unique=True, postgresql_where=text("deleted_at IS NULL")),
        {"comment": "学业预警规则：一行表示本组织一条固定规则的启停、阈值和处理期限。"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(index=False)
    rule_code: str = Field(max_length=64, nullable=False, sa_column_kwargs={"comment": "规则标识；absence_streak、failing_score、homework_overdue"})
    is_enabled: bool = bool_field("是否启用", default=True)
    threshold_value: Decimal | None = Field(default=None, sa_type=Numeric(8, 2), sa_column_kwargs={"comment": "触发阈值；缺勤和作业为天数，成绩为及格百分比；空值沿用系统默认"})
    recovery_days: int = Field(default=5, sa_column_kwargs={"server_default": text("5"), "comment": "缺勤解除要求的连续正常点名教学日数；单位天"})
    response_hours: int = Field(default=24, sa_column_kwargs={"server_default": text("24"), "comment": "首次响应期限；单位小时"})
    review_days: int = Field(default=14, sa_column_kwargs={"server_default": text("14"), "comment": "默认帮扶复查周期；单位自然日"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人；系统任务创建时为空")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人")
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field("删除人；与删除时间同时出现")
    flex_form: dict[str, Any] = flex_form_field("扩展字段；默认 {}")


class EduWarnTicket(SQLModel, table=True):
    """学业预警单：一行是一名学生因一种规则产生的一次预警。"""

    __tablename__ = "edu_warn_ticket"
    __table_args__ = (
        Index("uk_edu_warn_ticket_org_id_ticket_no", "org_id", "ticket_no", unique=True),
        Index(
            "uk_edu_warn_ticket_open_rule",
            "org_id",
            "student_id",
            "rule_code",
            unique=True,
            postgresql_where=text("status_code <> 'closed' AND deleted_at IS NULL"),
        ),
        {"comment": "学业预警单：一行是一名学生因一种规则产生的一次预警。未解除时不另开；解除后同一规则再次命中另开一张。"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(index=False)
    ticket_no: str = Field(max_length=64, nullable=False, sa_column_kwargs={"comment": "预警单号"})
    student_id: UUID = Field(foreign_key="edu_student.id", index=True, nullable=False, sa_column_kwargs={"comment": "学生"})
    class_id: UUID = Field(foreign_key="edu_class.id", index=True, nullable=False, sa_column_kwargs={"comment": "触发时的班级"})
    rule_code: str = Field(max_length=64, nullable=False, sa_column_kwargs={"comment": "规则标识"})
    category: str = Field(max_length=16, nullable=False, sa_column_kwargs={"comment": "预警类型；出勤、学业、作业"})
    level: str = Field(max_length=8, nullable=False, sa_column_kwargs={"comment": "等级；高、中、低"})
    status_code: str = Field(max_length=64, nullable=False, sa_column_kwargs={"comment": "状态；字典 edu_student_warning_status"})
    trigger_date: date = Field(nullable=False, sa_column_kwargs={"comment": "首次命中日期"})
    summary: str = Field(sa_type=Text, nullable=False, sa_column_kwargs={"comment": "命中说明"})
    evidence: dict[str, Any] = Field(default_factory=dict, sa_type=JSONB, nullable=False, sa_column_kwargs={"comment": "规则证据快照；含日期、课程或作业，以及是否可以解除"})
    owner_name: str = Field(max_length=128, nullable=False, sa_column_kwargs={"comment": "建议责任人；敏感级别：个人"})
    assignee_user_id: UUID | None = Field(default=None, foreign_key="sys_user.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "主责任人；租户用户；为空时待分派"})
    term_id: UUID | None = Field(default=None, foreign_key="edu_term.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "触发学期；旧预警未关联时为空"})
    due_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), sa_column_kwargs={"comment": "首次响应截止时间；旧单可在分派时补齐"})
    last_hit_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), sa_column_kwargs={"comment": "最近一次命中时间"})
    verified_note: str | None = Field(default=None, sa_type=Text, sa_column_kwargs={"comment": "问题核实说明；个人教育信息，不向 AI 发布"})
    conclusion_code: str | None = Field(default=None, max_length=64, sa_column_kwargs={"comment": "结案结论；字典 edu_student_warning_conclusion"})
    rule_snapshot: dict[str, Any] = Field(default_factory=dict, sa_type=JSONB, sa_column_kwargs={"server_default": text("'{}'::jsonb"), "comment": "触发时规则参数快照；threshold_value、recovery_days、response_hours、review_days，不含关联标识"})
    is_notification_pending: bool = bool_field("是否待发送责任通知", default=True)
    reminded_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), sa_column_kwargs={"comment": "本轮超期提醒时间；分派或计划更新时重置"})
    review_invalidated_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), sa_column_kwargs={"comment": "最近一次影响复查有效性的依据或人工处理变更时间；通知投递不影响复查"})
    review_reminded_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), sa_column_kwargs={"comment": "本计划复查前提醒时间；计划调整后重置"})
    is_ready_to_close: bool = bool_field("条件是否已经消失", default=False)
    close_note: str | None = Field(default=None, sa_type=Text, nullable=True, sa_column_kwargs={"comment": "解除说明"})
    closed_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), nullable=True, sa_column_kwargs={"comment": "解除时间"})
    closed_by: UUID | None = audit_user_field("解除人")
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人；系统任务创建时为空")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人")
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field("删除人；与删除时间同时出现")
    flex_form: dict[str, Any] = flex_form_field("扩展字段；默认 {}")


class EduWarnFollowup(SQLModel, table=True):
    """学业预警跟进：一行是预警单上的一条跟进说明。"""

    __tablename__ = "edu_warn_followup"
    __table_args__ = (
        Index("idx_edu_warn_followup_ticket_id_created_at", "ticket_id", "created_at"),
        {"comment": "学业预警跟进：一行是预警单上的一条跟进说明。只追加，不改历史。"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(index=False)
    ticket_id: UUID = Field(foreign_key="edu_warn_ticket.id", index=True, nullable=False, sa_column_kwargs={"comment": "预警单"})
    visitor_name: str = Field(max_length=128, nullable=False, sa_column_kwargs={"comment": "登记人姓名；敏感级别：个人"})
    content: str = Field(sa_type=Text, nullable=False, sa_column_kwargs={"comment": "跟进说明；可写谈话、家长沟通、措施或复查"})
    kind_code: str = Field(default="other", max_length=64, sa_column_kwargs={"server_default": text("'other'"), "comment": "记录类型；字典 edu_student_warning_followup_kind"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人；系统任务创建时为空")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人")
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field("删除人；与删除时间同时出现")
    flex_form: dict[str, Any] = flex_form_field("扩展字段；默认 {}")
