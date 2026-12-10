"""缺勤核验及只追加留痕；沿用现有考勤、请假和家校联系实体。"""

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, Index, Text
from sqlmodel import Field, SQLModel

from app.framework.db.models import (
    audit_user_field, bool_field, created_at_field, flex_form_field,
    id_field, org_field, updated_at_field,
)


class EduAttendanceRecordHistory(SQLModel, table=True):
    __tablename__ = "edu_att_record_history"
    __table_args__ = (
        Index("idx_edu_att_record_history_record_id_created_at", "record_id", "created_at"),
        {"comment": "考勤登记历史：一行表示一次已确认人工登记的原始结果，只追加，保留多人登记依据。"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(ondelete="RESTRICT")
    record_id: UUID = Field(foreign_key="edu_att_record.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "对应考勤记录"})
    source_code: str = Field(max_length=64, sa_column_kwargs={"comment": "登记来源；字典 edu_attendance_record_source"})
    attendance_status_code: str = Field(max_length=64, sa_column_kwargs={"comment": "原始登记结果；字典 edu_attendance_status；不会被请假匹配覆盖"})
    remark: str | None = Field(default=None, sa_type=Text, sa_column_kwargs={"comment": "登记备注；个人教育信息，默认不向 AI 发布"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("登记人；引用 sys_user.id", ondelete="RESTRICT")


class EduAttendanceReview(SQLModel, table=True):
    __tablename__ = "edu_att_review"
    __table_args__ = (
        Index("uk_edu_att_review_record_id", "record_id", unique=True),
        Index("idx_edu_att_review_org_id_status_code_due_at", "org_id", "status_code", "due_at"),
        Index("idx_edu_att_review_assignee_user_id_status_code", "assignee_user_id", "status_code"),
        CheckConstraint("version_no > 0", name="version_no_positive"),
        {"comment": "缺勤核验单：一行表示一名学生一次考勤的核验闭环；关闭和重开保留同一单据。"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(index=False, ondelete="RESTRICT")
    record_id: UUID = Field(foreign_key="edu_att_record.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "考勤记录；每条记录至多一张核验单"})
    class_id: UUID = Field(foreign_key="edu_class.id", ondelete="RESTRICT", index=True, sa_column_kwargs={"comment": "异常发生时的班级"})
    assignee_user_id: UUID | None = Field(default=None, foreign_key="sys_user.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "负责核实的租户用户；为空时待分派"})
    status_code: str = Field(default="open", max_length=64, sa_column_kwargs={"comment": "核验状态；字典 edu_attendance_review_status"})
    issue_code: str = Field(max_length=64, sa_column_kwargs={"comment": "异常类型；字典 edu_attendance_review_issue"})
    attendance_status_snapshot: str = Field(max_length=64, sa_column_kwargs={"comment": "最近核对的考勤结果快照；字典 edu_attendance_status"})
    source_history_id: UUID | None = Field(default=None, foreign_key="edu_att_record_history.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "最近核对的登记依据；旧记录没有历史时为空"})
    due_at: datetime = Field(sa_type=DateTime(timezone=True), sa_column_kwargs={"comment": "核验处理截止时间"})
    conclusion_code: str | None = Field(default=None, max_length=64, sa_column_kwargs={"comment": "核验结论；字典 edu_attendance_review_conclusion"})
    student_location: str | None = Field(default=None, sa_type=Text, sa_column_kwargs={"comment": "核实的学生去向；个人教育信息，默认不向 AI 发布"})
    is_location_confirmed: bool = bool_field("是否已经核实学生去向与安全情况")
    needs_parent_contact: bool = bool_field("是否要求联系家长")
    contact_result: str | None = Field(default=None, sa_type=Text, sa_column_kwargs={"comment": "人工联系家长的结果；个人信息，默认不向 AI 发布"})
    is_parent_contact_completed: bool = bool_field("是否已完成本轮家长沟通；未接通和家长回执不算完成")
    close_note: str | None = Field(default=None, sa_type=Text, sa_column_kwargs={"comment": "关闭时的处理说明；个人教育信息，默认不向 AI 发布"})
    closed_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), sa_column_kwargs={"comment": "最近关闭时间"})
    closed_by: UUID | None = audit_user_field("关闭人；系统自动关闭时为空", ondelete="RESTRICT")
    version_no: int = Field(default=1, sa_column_kwargs={"comment": "并发版本号；每次变更递增"})
    is_notification_pending: bool = bool_field("是否有待发送的负责人通知", default=True)
    reminded_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), sa_column_kwargs={"comment": "本轮超期提醒时间；重开或转派后清空"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人；系统生成时为空", ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人；系统处理时为空", ondelete="RESTRICT")
    flex_form: dict[str, Any] = flex_form_field()


class EduAttendanceReviewLog(SQLModel, table=True):
    __tablename__ = "edu_att_review_log"
    __table_args__ = (
        Index("uk_edu_att_review_log_review_id_version_no", "review_id", "version_no", unique=True),
        {"comment": "缺勤核验处理日志：一行表示一次分派、核实、联系、关闭或重开，只追加。"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(ondelete="RESTRICT")
    review_id: UUID = Field(foreign_key="edu_att_review.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "核验单"})
    version_no: int = Field(sa_column_kwargs={"comment": "操作后的核验单版本号"})
    action_code: str = Field(max_length=64, sa_column_kwargs={"comment": "处理动作；字典 edu_attendance_review_action"})
    status_code: str = Field(max_length=64, sa_column_kwargs={"comment": "操作后的状态；字典 edu_attendance_review_status"})
    assignee_user_id: UUID | None = Field(default=None, foreign_key="sys_user.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "操作后的负责人"})
    note: str = Field(sa_type=Text, sa_column_kwargs={"comment": "处理说明及去向、联系结果；个人教育信息，默认不向 AI 发布"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("操作人；系统操作时为空", ondelete="RESTRICT")
