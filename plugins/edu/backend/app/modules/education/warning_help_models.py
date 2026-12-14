"""预警帮扶的计划、措施、复查和来源依据；个人教育信息默认不向 AI 发布。"""

from datetime import date, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, Index, Text
from sqlmodel import Field, SQLModel

from app.framework.db.models import (
    audit_user_field, bool_field, created_at_field, flex_form_field,
    id_field, org_field, updated_at_field,
)


class EduWarningHelpPlan(SQLModel, table=True):
    __tablename__ = "edu_stu_help_plan"
    __table_args__ = (
        Index("uk_edu_stu_help_plan_ticket_id", "ticket_id", unique=True),
        {"comment": "学生帮扶计划：一行表示一张预警的目标和计划周期；调整过程保留在跟进记录中。"},
    )
    id: UUID = id_field()
    org_id: UUID = org_field(ondelete="RESTRICT")
    ticket_id: UUID = Field(foreign_key="edu_warn_ticket.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "所属预警单；一单一计划"})
    goal: str = Field(sa_type=Text, sa_column_kwargs={"comment": "帮扶目标；个人教育信息，不向 AI 发布"})
    criteria: str = Field(sa_type=Text, sa_column_kwargs={"comment": "可验证的达标条件；个人教育信息，不向 AI 发布"})
    start_date: date = Field(sa_column_kwargs={"comment": "计划开始日期"})
    review_date: date = Field(sa_column_kwargs={"comment": "计划复查日期"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人", ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人", ondelete="RESTRICT")
    flex_form: dict[str, Any] = flex_form_field()


class EduWarningHelpMeasure(SQLModel, table=True):
    __tablename__ = "edu_stu_help_measure"
    __table_args__ = ({"comment": "学生帮扶措施：一行表示计划下的一项措施、执行人、期限和完成结果。"},)
    id: UUID = id_field()
    org_id: UUID = org_field(ondelete="RESTRICT")
    plan_id: UUID = Field(foreign_key="edu_stu_help_plan.id", ondelete="RESTRICT", index=True, sa_column_kwargs={"comment": "所属帮扶计划"})
    executor_user_id: UUID = Field(foreign_key="sys_user.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "执行人；本组织有帮扶处理权限的租户用户"})
    content: str = Field(sa_type=Text, sa_column_kwargs={"comment": "措施内容；个人教育信息，不向 AI 发布"})
    due_date: date = Field(sa_column_kwargs={"comment": "计划完成日期"})
    is_required: bool = bool_field("是否为计划必需措施；达标结案可保留未完成，特殊结案仍须完成", default=True)
    completed_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), sa_column_kwargs={"comment": "完成时间；空值为未完成"})
    result_note: str | None = Field(default=None, sa_type=Text, sa_column_kwargs={"comment": "执行结果；个人教育信息，不向 AI 发布"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人", ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人", ondelete="RESTRICT")
    flex_form: dict[str, Any] = flex_form_field()


class EduWarningHelpReview(SQLModel, table=True):
    __tablename__ = "edu_stu_help_review"
    __table_args__ = (
        Index("idx_edu_stu_help_review_ticket_id_created_at", "ticket_id", "created_at"),
        {"comment": "学生帮扶复查：一行表示一次复查的目标达成情况、最新事实和结论，只追加。"},
    )
    id: UUID = id_field()
    org_id: UUID = org_field(ondelete="RESTRICT")
    ticket_id: UUID = Field(foreign_key="edu_warn_ticket.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "所属预警单"})
    is_goal_met: bool = bool_field("人工确认帮扶目标是否达成")
    is_source_resolved: bool = bool_field("复查时系统核验风险条件是否消失")
    note: str = Field(sa_type=Text, sa_column_kwargs={"comment": "复查结论和后续措施；个人教育信息，不向 AI 发布"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("复查人", ondelete="RESTRICT")


class EduWarningBasis(SQLModel, table=True):
    __tablename__ = "edu_stu_warning_basis"
    __table_args__ = (
        Index("uk_edu_stu_warning_basis_ticket_id_basis_key", "ticket_id", "basis_key", unique=True),
        CheckConstraint("num_nonnulls(attendance_record_id, score_id, homework_recipient_id) = 1", name="one_source"),
        {"comment": "学生预警依据：一行表示预警关联的一条考勤、成绩或学生作业任务，保留首次事实快照。"},
    )
    id: UUID = id_field()
    org_id: UUID = org_field(ondelete="RESTRICT")
    ticket_id: UUID = Field(foreign_key="edu_warn_ticket.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "所属预警单"})
    basis_key: str = Field(max_length=100, sa_column_kwargs={"comment": "来源稳定标识；由来源类型和内部主键组成，关联仍由外键表达"})
    attendance_record_id: UUID | None = Field(default=None, foreign_key="edu_att_record.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "来源考勤；与成绩、作业来源三选一"})
    score_id: UUID | None = Field(default=None, foreign_key="edu_exam_mark.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "来源统考成绩；与考勤、作业来源三选一"})
    resolution_score_id: UUID | None = Field(default=None, foreign_key="edu_exam_mark.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "教师在复查时明确关联的后续已发布及格成绩；须为同一学生、考试科目且晚于原考核，允许跨学期"})
    homework_recipient_id: UUID | None = Field(default=None, foreign_key="edu_homework_recipient.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "来源学生作业任务；与考勤、成绩来源三选一"})
    description_snapshot: str = Field(sa_type=Text, sa_column_kwargs={"comment": "首次命中事实描述快照；个人教育信息，不向 AI 发布"})
    occurred_date_snapshot: date | None = Field(default=None, sa_column_kwargs={"comment": "首次命中时的业务日期快照；考勤日期等，不由文本反解析"})
    is_resolved: bool = bool_field("最近核验时该依据是否已消除")
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人；系统生成为空", ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("最近核验人；系统核验为空", ondelete="RESTRICT")
    flex_form: dict[str, Any] = flex_form_field()
