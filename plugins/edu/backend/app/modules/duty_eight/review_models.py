"""履职核对批次与待办，归属 EDU；不改变原到岗、点名和班务记录。"""

from datetime import date, datetime
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, Index
from sqlmodel import Field, SQLModel

from app.framework.db.models import (
    audit_user_field, created_at_field, flex_form_field, id_field, org_field, updated_at_field,
)


class EduDutyReviewBatch(SQLModel, table=True):
    __tablename__ = "edu_safe_duty_review_batch"
    __table_args__ = (
        Index("uk_edu_safe_duty_review_batch_org_id_check_date", "org_id", "check_date", unique=True),
        {"comment": "班主任履职核对批次；一行代表一个组织对一个业务日已成功执行的凌晨记录核对，与待办在同一事务提交。"},
    )
    id: UUID = id_field()
    org_id: UUID = org_field(ondelete="RESTRICT")
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人；系统检查时为空", ondelete="SET NULL")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人；系统检查时为空", ondelete="SET NULL")
    flex_form: dict = flex_form_field()
    check_date: date = Field(sa_column_kwargs={"comment": "被检查的业务日期；自动任务为北京时间执行日当天"})
    assignment_count: int = Field(default=0, sa_column_kwargs={"comment": "本批次核对的有效班主任与班级任职组合数；单位：组"})
    task_count: int = Field(default=0, sa_column_kwargs={"comment": "本批次新生成的缺记录待办数；单位：条"})


class EduDutyReviewTask(SQLModel, table=True):
    __tablename__ = "edu_safe_duty_review_task"
    __table_args__ = (
        Index("uk_edu_safe_duty_review_task_teacher_class_rule_period", "teacher_id", "class_id", "rule_key", "period_start", unique=True),
        Index("idx_edu_safe_duty_review_task_assignee_status", "assignee_user_id", "status_code"),
        CheckConstraint("period_end >= period_start", name="period_order"),
        {"comment": "班主任履职记录核对待办；一行代表某教师某班级某职责在一个日、周或月周期内缺少记录的核实事项。"},
    )
    id: UUID = id_field()
    org_id: UUID = org_field(ondelete="RESTRICT")
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人；系统检查时为空", ondelete="SET NULL")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人；系统检查时为空", ondelete="SET NULL")
    flex_form: dict = flex_form_field()
    class_id: UUID = Field(foreign_key="edu_class.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "职责班级；引用 edu_class.id"})
    teacher_id: UUID = Field(foreign_key="edu_teacher.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "被核对的班主任；引用 edu_teacher.id"})
    assignee_user_id: UUID = Field(foreign_key="sys_user.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "待办负责人；引用 sys_user.id，仅本人可处理"})
    rule_key: str = Field(max_length=64, sa_column_kwargs={"comment": "手册职责稳定程序标识；定义见 duty_eight.review_rules，不是字典值"})
    period_start: date = Field(sa_column_kwargs={"comment": "职责统计周期首日；含当天，周一为周首日"})
    period_end: date = Field(sa_column_kwargs={"comment": "职责统计周期末日；含当天，周日或自然月末日"})
    check_date: date = Field(sa_column_kwargs={"comment": "最近一次检查到的业务日期；只使用不晚于该日的记录"})
    status_code: str = Field(default="pending", max_length=32, sa_column_kwargs={"comment": "处理状态；字典 edu_duty_review_status"})
    handled_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), sa_column_kwargs={"comment": "处理时间；自动核对找到记录或本人填写说明的时间"})
    handled_by: UUID | None = audit_user_field("处理人；自动核对找到记录时为空，引用 sys_user.id", ondelete="SET NULL")
    handling_note: str = Field(default="", max_length=2000, sa_column_kwargs={"comment": "核实说明或不适用原因；自由文本，默认不向 AI 发布；不代表原工作已有记录"})
