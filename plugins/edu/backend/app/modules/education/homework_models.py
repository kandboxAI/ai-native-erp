"""作业收集任务、学生任务、提交版本和附件。"""

from datetime import date, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import DateTime, Index, Text, CheckConstraint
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


class EduHomeworkTask(SQLModel, table=True):
    __tablename__ = "edu_homework_task"
    __table_args__ = (
        Index("idx_edu_homework_task_teacher_id_deadline_at", "teacher_id", "deadline_at"),
        {"comment": "教师面向一个开课班级发布的作业收集任务。"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(index=False)
    offering_id: UUID = Field(foreign_key="edu_sched_course_offering.id", ondelete="RESTRICT", index=True, nullable=False, sa_column_kwargs={"comment": "开课计划；引用 edu_sched_course_offering.id"})
    lesson_entry_id: UUID | None = Field(default=None,foreign_key="edu_sched_entry.id",ondelete="RESTRICT",sa_column_kwargs={"comment":"所选历史课次的周模板条目；日期及钟表快照共同定位实际课次；旧任务为空"})
    lesson_date: date | None = Field(default=None,sa_column_kwargs={"comment":"所选课次执行日期；按当天生效的正式课表，不是模板星期"})
    lesson_key: str | None = Field(default=None,max_length=128,sa_column_kwargs={"comment":"服务器生成的所选日期课次稳定标识；非外部系统编号，原始关联保留lesson_entry_id"})
    lesson_starts_at_snapshot: datetime | None = Field(default=None,sa_type=DateTime(timezone=True),sa_column_kwargs={"comment":"发布时所选课次开始时刻快照；北京时间显示"})
    lesson_ends_at_snapshot: datetime | None = Field(default=None,sa_type=DateTime(timezone=True),sa_column_kwargs={"comment":"发布时所选课次结束时刻快照；只允许已结束课次，不代表出勤确认"})
    course_id: UUID = Field(foreign_key="edu_course.id", index=True, nullable=False, sa_column_kwargs={"comment": "课程"})
    class_id: UUID = Field(foreign_key="edu_class.id", index=True, nullable=False, sa_column_kwargs={"comment": "发布时的行政班或教学班"})
    teacher_id: UUID = Field(foreign_key="edu_teacher.id", index=True, nullable=False, sa_column_kwargs={"comment": "发布教师"})
    teacher_user_id: UUID | None = Field(default=None, foreign_key="sys_user.id", index=True, nullable=True, sa_column_kwargs={"comment": "发布教师的租户用户；未关联账号的教师由管理人员代发时为空"})
    title: str = Field(max_length=160, nullable=False, sa_column_kwargs={"comment": "作业标题"})
    description: str = Field(sa_type=Text, nullable=False, sa_column_kwargs={"comment": "作业要求"})
    course_name_snapshot: str = Field(max_length=128, nullable=False, sa_column_kwargs={"comment": "发布时课程名称快照"})
    class_name_snapshot: str = Field(max_length=128, nullable=False, sa_column_kwargs={"comment": "发布时班级名称快照"})
    teacher_name_snapshot: str = Field(max_length=128, nullable=False, sa_column_kwargs={"comment": "发布时教师姓名快照；敏感级别：个人"})
    deadline_at: datetime = Field(sa_type=DateTime(timezone=True), nullable=False, sa_column_kwargs={"comment": "提交截止时间"})
    status_code: str = Field(default="published", max_length=16, nullable=False, sa_column_kwargs={"comment": "状态；字典 edu_homework_task_status"})
    student_count: int = Field(default=0, nullable=False, sa_column_kwargs={"comment": "发布时冻结的学生人数"})
    published_at: datetime = Field(sa_type=DateTime(timezone=True), nullable=False, sa_column_kwargs={"comment": "发布时间"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人")
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field("删除人")
    flex_form: dict[str, Any] = flex_form_field()


class EduHomeworkRecipient(SQLModel, table=True):
    __tablename__ = "edu_homework_recipient"
    __table_args__ = (
        Index("uk_edu_homework_recipient_task_student", "task_id", "student_id", unique=True),
        {"comment": "发布任务时冻结的班级学生名单及提交状态。"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(index=False)
    task_id: UUID = Field(foreign_key="edu_homework_task.id", index=True, nullable=False, sa_column_kwargs={"comment": "作业任务"})
    student_id: UUID = Field(foreign_key="edu_student.id", index=True, nullable=False, sa_column_kwargs={"comment": "学生在校身份"})
    student_user_id: UUID | None = Field(default=None, foreign_key="sys_user.id", index=True, sa_column_kwargs={"comment": "学生关联的租户用户；未开通账号时为空"})
    student_no_snapshot: str = Field(max_length=64, nullable=False, sa_column_kwargs={"comment": "发布时学号快照"})
    student_name_snapshot: str = Field(max_length=128, nullable=False, sa_column_kwargs={"comment": "发布时学生姓名快照；敏感级别：个人"})
    status_code: str = Field(default="pending", max_length=16, nullable=False, sa_column_kwargs={"comment": "提交状态；字典 edu_homework_recipient_status"})
    is_sampled: bool = bool_field("是否被教师抽检")
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人")
    flex_form: dict[str, Any] = flex_form_field()


class EduHomeworkSubmission(SQLModel, table=True):
    __tablename__ = "edu_homework_submission"
    __table_args__ = (
        Index("uk_edu_homework_submission_recipient_version", "recipient_id", "version_no", unique=True),
        {"comment": "学生作业提交版本及教师批阅结果。"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(index=False)
    recipient_id: UUID = Field(foreign_key="edu_homework_recipient.id", index=True, nullable=False, sa_column_kwargs={"comment": "学生任务"})
    version_no: int = Field(nullable=False, sa_column_kwargs={"comment": "提交版本号；从 1 递增"})
    submit_note: str | None = Field(default=None, sa_type=Text, sa_column_kwargs={"comment": "学生提交说明；敏感级别：内部"})
    submitted_at: datetime = Field(sa_type=DateTime(timezone=True), nullable=False, sa_column_kwargs={"comment": "提交时间"})
    submitted_by: UUID = Field(foreign_key="sys_user.id", nullable=False, sa_column_kwargs={"comment": "提交人"})
    reviewed_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), sa_column_kwargs={"comment": "批阅时间"})
    reviewed_by: UUID | None = Field(default=None, foreign_key="sys_user.id", sa_column_kwargs={"comment": "批阅人"})
    teacher_comment: str | None = Field(default=None, sa_type=Text, sa_column_kwargs={"comment": "教师评语；敏感级别：内部"})
    score_level_code: str | None = Field(default=None, max_length=32, sa_column_kwargs={"comment": "作业评价等级；字典 edu_homework_score_level"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人")
    flex_form: dict[str, Any] = flex_form_field()


class EduHomeworkPolicy(SQLModel, table=True):
    """显式采用新规则的作业；没有本行的存量任务沿用原规则。"""
    __tablename__ = "edu_res_homework_policy"
    __table_args__ = (Index("uk_edu_res_homework_policy_task_id", "task_id", unique=True),
                      CheckConstraint("correction_hours >= 1 AND correction_hours <= 720", name="ck_edu_res_homework_policy_hours"),
                      {"comment": "作业订正规则：一行对应一个显式启用新流程的作业任务。"})
    id: UUID = id_field()
    org_id: UUID = org_field()
    task_id: UUID = Field(foreign_key="edu_homework_task.id", nullable=False, sa_column_kwargs={"comment": "作业任务；唯一对应，不存在规则行时沿用旧流程"})
    correction_hours: int = Field(default=48, nullable=False, sa_column_kwargs={"comment": "默认订正期限；单位小时，教师退回时可指定截止时间"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("启用人")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人")
    flex_form: dict[str, Any] = flex_form_field()


class EduHomeworkCorrection(SQLModel, table=True):
    __tablename__ = "edu_res_homework_correction"
    __table_args__ = (
        CheckConstraint("round_no >= 1", name="ck_edu_res_homework_correction_round"),
        Index("uk_edu_res_homework_correction_submission_id", "submission_id", unique=True),
        Index("uk_edu_res_homework_correction_recipient_round", "recipient_id", "round_no", unique=True),
        {"comment": "作业退回订正轮次：一行为对一个提交版本的退回及其后续重交引用；原因和期限不覆盖。"},
    )
    id: UUID = id_field()
    org_id: UUID = org_field()
    recipient_id: UUID = Field(foreign_key="edu_homework_recipient.id", index=True, nullable=False, sa_column_kwargs={"comment": "被冻结的学生作业任务"})
    submission_id: UUID = Field(foreign_key="edu_homework_submission.id", nullable=False, sa_column_kwargs={"comment": "退回的原提交版本；每版只能被退回一次"})
    round_no: int = Field(nullable=False, sa_column_kwargs={"comment": "该学生任务的订正轮次；从1递增"})
    reason: str = Field(sa_type=Text, nullable=False, sa_column_kwargs={"comment": "退回原因；敏感级别：内部教学意见"})
    deadline_at: datetime = Field(sa_type=DateTime(timezone=True), nullable=False, sa_column_kwargs={"comment": "本轮订正截止时间；独立于原作业截止时间"})
    returned_at: datetime = Field(sa_type=DateTime(timezone=True), nullable=False, sa_column_kwargs={"comment": "退回时间"})
    returned_by: UUID = Field(foreign_key="sys_user.id", nullable=False, sa_column_kwargs={"comment": "退回教师的租户用户"})
    resubmission_id: UUID | None = Field(default=None, foreign_key="edu_homework_submission.id", sa_column_kwargs={"comment": "本轮首次重交版本；为空表示等待订正"})
    notice_registered_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), sa_column_kwargs={"comment": "通知中心已登记时间；不表示已送达或已读；为空可重试"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人")
    flex_form: dict[str, Any] = flex_form_field()
