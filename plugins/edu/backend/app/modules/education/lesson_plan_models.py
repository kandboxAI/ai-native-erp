"""月度教案检查任务、教师任务、应交课次、提交版本和附件。"""

from datetime import date, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import DateTime, Index, Text, text
from sqlmodel import Field, SQLModel

from app.framework.db.models import (
    audit_user_field,
    created_at_field,
    deleted_at_field,
    flex_form_field,
    id_field,
    org_field,
    updated_at_field,
)


class EduLessonPlanCheckTask(SQLModel, table=True):
    __tablename__ = "edu_lesson_plan_check_task"
    __table_args__ = (
        Index(
            "uk_edu_lesson_plan_check_task_org_month",
            "org_id",
            "month",
            unique=True,
            postgresql_where=text("deleted_at is null"),
        ),
        {"comment": "月度教案检查任务；发布时冻结课表及教师范围。"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(index=False)
    title: str = Field(max_length=160, nullable=False, sa_column_kwargs={"comment": "检查任务名称"})
    month: date = Field(nullable=False, sa_column_kwargs={"comment": "检查月份；固定为当月第一天"})
    deadline_at: datetime = Field(sa_type=DateTime(timezone=True), nullable=False, sa_column_kwargs={"comment": "提交截止时间"})
    status_code: str = Field(max_length=16, nullable=False, sa_column_kwargs={"comment": "任务状态；字典 edu_lesson_plan_task_status"})
    teacher_count: int = Field(default=0, nullable=False, sa_column_kwargs={"comment": "发布时纳入任务的教师数"})
    expected_count: int = Field(default=0, nullable=False, sa_column_kwargs={"comment": "发布时按课表生成的应交教案数"})
    snapshot_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), sa_column_kwargs={"comment": "课表与教师范围冻结时间"})
    published_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), sa_column_kwargs={"comment": "发布时间"})
    published_by: UUID | None = Field(default=None, foreign_key="sys_user.id", sa_column_kwargs={"comment": "发布人"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人")
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field("删除人")
    flex_form: dict[str, Any] = flex_form_field()


class EduLessonPlanTaskTeacher(SQLModel, table=True):
    __tablename__ = "edu_lesson_plan_task_teacher"
    __table_args__ = (
        Index("uk_edu_lesson_plan_task_teacher_task_id_teacher_id", "task_id", "teacher_id", unique=True),
        {"comment": "教案检查草稿任务选择的教师；一行代表任务与一位教师的关系。"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(index=False)
    task_id: UUID = Field(foreign_key="edu_lesson_plan_check_task.id", index=True, nullable=False, sa_column_kwargs={"comment": "教案检查任务"})
    teacher_id: UUID = Field(foreign_key="edu_teacher.id", index=True, nullable=False, sa_column_kwargs={"comment": "选中的教师"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人")
    flex_form: dict[str, Any] = flex_form_field()


class EduLessonPlanAssignment(SQLModel, table=True):
    __tablename__ = "edu_lesson_plan_assignment"
    __table_args__ = (
        Index("uk_edu_lesson_plan_assignment_task_teacher", "task_id", "teacher_id", unique=True),
        {"comment": "月度任务分配给一位教师的汇总快照。"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(index=False)
    task_id: UUID = Field(foreign_key="edu_lesson_plan_check_task.id", index=True, nullable=False, sa_column_kwargs={"comment": "教案检查任务"})
    teacher_id: UUID = Field(foreign_key="edu_teacher.id", index=True, nullable=False, sa_column_kwargs={"comment": "教师"})
    teacher_user_id: UUID | None = Field(default=None, foreign_key="sys_user.id", index=True, nullable=True, sa_column_kwargs={"comment": "发布时教师关联的有效租户用户；未关联账号时为空，不影响任务分配"})
    department_id: UUID | None = Field(default=None, foreign_key="sys_department.id", index=True, sa_column_kwargs={"comment": "发布时教师所属部门"})
    teacher_name_snapshot: str = Field(max_length=128, nullable=False, sa_column_kwargs={"comment": "发布时教师姓名快照；敏感级别：个人"})
    department_name_snapshot: str = Field(default="", max_length=128, nullable=False, sa_column_kwargs={"comment": "发布时部门名称快照"})
    expected_count: int = Field(default=0, nullable=False, sa_column_kwargs={"comment": "该教师应交教案数"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人")
    flex_form: dict[str, Any] = flex_form_field()


class EduLessonPlanRequirement(SQLModel, table=True):
    __tablename__ = "edu_lesson_plan_requirement"
    __table_args__ = (
        Index(
            "uk_edu_lesson_plan_requirement_occurrence",
            "task_id",
            "teacher_id",
            "schedule_entry_id",
            "lesson_date",
            unique=True,
        ),
        {"comment": "按月课表展开的一堂课，对应一份应交教案。"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(index=False)
    task_id: UUID = Field(foreign_key="edu_lesson_plan_check_task.id", index=True, nullable=False, sa_column_kwargs={"comment": "教案检查任务"})
    assignment_id: UUID = Field(foreign_key="edu_lesson_plan_assignment.id", index=True, nullable=False, sa_column_kwargs={"comment": "教师任务汇总"})
    teacher_id: UUID = Field(foreign_key="edu_teacher.id", index=True, nullable=False, sa_column_kwargs={"comment": "应提交教案的教师"})
    schedule_entry_id: UUID = Field(foreign_key="edu_sched_entry.id", ondelete="RESTRICT", index=True, nullable=False, sa_column_kwargs={"comment": "发布时对应的课表条目；引用 edu_sched_entry.id"})
    offering_id: UUID = Field(foreign_key="edu_sched_course_offering.id", ondelete="RESTRICT", index=True, nullable=False, sa_column_kwargs={"comment": "发布时对应的开课计划；引用 edu_sched_course_offering.id"})
    lesson_date: date = Field(nullable=False, sa_column_kwargs={"comment": "应交教案的授课日期"})
    weekday: int = Field(nullable=False, sa_column_kwargs={"comment": "授课星期；ISO 1 至 7"})
    consecutive_periods: int = Field(nullable=False, sa_column_kwargs={"comment": "连续课时数"})
    course_name_snapshot: str = Field(max_length=128, nullable=False, sa_column_kwargs={"comment": "发布时课程名称快照"})
    class_name_snapshot: str = Field(max_length=128, nullable=False, sa_column_kwargs={"comment": "发布时班级名称快照"})
    slot_name_snapshot: str = Field(max_length=128, nullable=False, sa_column_kwargs={"comment": "发布时起始节次名称快照"})
    status_code: str = Field(default="pending", max_length=16, nullable=False, sa_column_kwargs={"comment": "应交状态；字典 edu_lesson_plan_requirement_status"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人")
    flex_form: dict[str, Any] = flex_form_field()


class EduLessonPlanSubmission(SQLModel, table=True):
    __tablename__ = "edu_lesson_plan_submission"
    __table_args__ = (
        Index("uk_edu_lesson_plan_submission_requirement_version", "requirement_id", "version_no", unique=True),
        {"comment": "教师对一堂课提交的教案版本；驳回后重新提交产生新版本。"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(index=False)
    requirement_id: UUID = Field(foreign_key="edu_lesson_plan_requirement.id", index=True, nullable=False, sa_column_kwargs={"comment": "应交教案记录"})
    version_no: int = Field(nullable=False, sa_column_kwargs={"comment": "提交版本号；从 1 递增"})
    submit_note: str | None = Field(default=None, sa_type=Text, sa_column_kwargs={"comment": "教师提交说明；敏感级别：内部"})
    status_code: str = Field(default="submitted", max_length=16, nullable=False, sa_column_kwargs={"comment": "提交审核状态；字典 edu_lesson_plan_requirement_status"})
    submitted_at: datetime = Field(sa_type=DateTime(timezone=True), nullable=False, sa_column_kwargs={"comment": "提交时间"})
    submitted_by: UUID = Field(foreign_key="sys_user.id", nullable=False, sa_column_kwargs={"comment": "提交人"})
    reviewed_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), sa_column_kwargs={"comment": "审核时间"})
    reviewed_by: UUID | None = Field(default=None, foreign_key="sys_user.id", sa_column_kwargs={"comment": "审核人"})
    reject_reason: str | None = Field(default=None, sa_type=Text, sa_column_kwargs={"comment": "驳回原因；敏感级别：内部"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人")
    flex_form: dict[str, Any] = flex_form_field()
