"""表模型（edu_eval_survey、edu_eval_survey_item、edu_eval_survey_participant、edu_eval_survey_submission、edu_eval_survey_answer）。

初始版本由 docs/foundation-platform/data-dictionary/tools/gen_models.py 按数据字典生成，之后以本文件为准维护。
"""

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


class EduSurvey(SQLModel, table=True):
    """满意度调查：一行为一个班级一个月的一次教师授课满意度调查。"""

    __tablename__ = "edu_eval_survey"
    __table_args__ = (
        Index("uk_edu_eval_survey_org_id_month_start_date_class_id", "org_id", "month_start_date", "class_id", unique=True, postgresql_where=text("deleted_at is null")),
        {'comment': '满意度调查：一行为一个班级一个月的一次教师授课满意度调查。'},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(index=False)
    month_start_date: date = Field(nullable=False, sa_column_kwargs={'comment': '调查月份；存当月第一天'})
    class_id: UUID = Field(foreign_key="edu_class.id", index=True, nullable=False, sa_column_kwargs={'comment': '班级'})
    title: str = Field(max_length=256, nullable=False, sa_column_kwargs={'comment': '标题'})
    deadline_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), nullable=True, sa_column_kwargs={'comment': '截止时间'})
    status_code: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '状态；字典 edu_survey_status'})
    published_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), nullable=True, sa_column_kwargs={'comment': '发布时间'})
    closed_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), nullable=True, sa_column_kwargs={'comment': '结束时间'})
    last_reminded_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), nullable=True, sa_column_kwargs={'comment': '最近提醒时间'})
    reminder_count: int | None = Field(default=None, nullable=True, sa_column_kwargs={'comment': '提醒次数'})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field('创建人；系统任务创建时为空')
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field('修改人')
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field('删除人；与删除时间同时出现')
    flex_form: dict[str, Any] = flex_form_field('扩展字段；租户自定义字段，结构见动态表单定义；默认 {}')


class EduSurveyItem(SQLModel, table=True):
    """调查项：一行为调查中的一门课程及其教师。"""

    __tablename__ = "edu_eval_survey_item"
    __table_args__ = (
        Index("uk_edu_eval_survey_item_survey_id_course_id_teacher_id", "survey_id", "course_id", "teacher_id", unique=True),
        {'comment': '调查项：一行为调查中的一门课程及其教师。'},
    )

    id: UUID = id_field()
    org_id: UUID = org_field()
    survey_id: UUID = Field(foreign_key="edu_eval_survey.id", nullable=False, sa_column_kwargs={'comment': '调查'})
    course_id: UUID = Field(foreign_key="edu_course.id", index=True, nullable=False, sa_column_kwargs={'comment': '课程'})
    teacher_id: UUID = Field(foreign_key="edu_teacher.id", index=True, nullable=False, sa_column_kwargs={'comment': '教师'})
    course_name_snapshot: str | None = Field(default=None, max_length=128, nullable=True, sa_column_kwargs={'comment': '课程名称；快照'})
    teacher_name_snapshot: str | None = Field(default=None, max_length=128, nullable=True, sa_column_kwargs={'comment': '教师姓名；快照'})
    sort_no: int | None = Field(default=None, nullable=True, sa_column_kwargs={'comment': '排序'})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field('创建人；系统任务创建时为空')
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field('修改人')
    flex_form: dict[str, Any] = flex_form_field('扩展字段；租户自定义字段，结构见动态表单定义；默认 {}')


class EduSurveyParticipant(SQLModel, table=True):
    """调查参与学生：一行为一名应参与调查的学生。"""

    __tablename__ = "edu_eval_survey_participant"
    __table_args__ = (
        Index("uk_edu_eval_survey_participant_survey_id_student_id", "survey_id", "student_id", unique=True),
        {'comment': '调查参与学生：一行为一名应参与调查的学生。'},
    )

    id: UUID = id_field()
    org_id: UUID = org_field()
    survey_id: UUID = Field(foreign_key="edu_eval_survey.id", nullable=False, sa_column_kwargs={'comment': '调查'})
    student_id: UUID = Field(foreign_key="edu_student.id", index=True, nullable=False, sa_column_kwargs={'comment': '学生'})
    first_seen_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), nullable=True, sa_column_kwargs={'comment': '首次查看时间'})
    last_notified_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), nullable=True, sa_column_kwargs={'comment': '最近提醒时间'})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field('创建人；系统任务创建时为空')
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field('修改人')
    flex_form: dict[str, Any] = flex_form_field('扩展字段；租户自定义字段，结构见动态表单定义；默认 {}')


class EduSurveySubmission(SQLModel, table=True):
    """调查提交：一行为一名学生的一次提交。"""

    __tablename__ = "edu_eval_survey_submission"
    __table_args__ = (
        {'comment': '调查提交：一行为一名学生的一次提交。提交方式不影响管理授权下的提交人追溯；教师仅可查看统计汇总。'},
    )

    id: UUID = id_field()
    org_id: UUID = org_field()
    survey_id: UUID = Field(foreign_key="edu_eval_survey.id", index=True, nullable=False, sa_column_kwargs={'comment': '调查'})
    respondent_user_id: UUID | None = Field(default=None, foreign_key="sys_user.id", index=True, nullable=True, sa_column_kwargs={'comment': '提交人；敏感：个人信息，仅调查管理/导出授权可读；历史匿名记录可能为空'})
    identity_mode_code: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '提交方式；字典 edu_survey_identity_mode'})
    submitted_at: datetime = Field(sa_type=DateTime(timezone=True), nullable=False, sa_column_kwargs={'comment': '提交时间'})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field('创建人；系统任务创建时为空')
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field('修改人')
    flex_form: dict[str, Any] = flex_form_field('扩展字段；租户自定义字段，结构见动态表单定义；默认 {}')


class EduSurveyAnswer(SQLModel, table=True):
    """调查答案：一行为一次提交中对一个调查项的评价。"""

    __tablename__ = "edu_eval_survey_answer"
    __table_args__ = (
        Index("uk_edu_eval_survey_answer_submission_id_item_id", "submission_id", "item_id", unique=True),
        {'comment': '调查答案：一行为一次提交中对一个调查项的评价。'},
    )

    id: UUID = id_field()
    org_id: UUID = org_field()
    submission_id: UUID = Field(foreign_key="edu_eval_survey_submission.id", nullable=False, sa_column_kwargs={'comment': '提交'})
    item_id: UUID = Field(foreign_key="edu_eval_survey_item.id", index=True, nullable=False, sa_column_kwargs={'comment': '调查项'})
    rating_code: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '满意度；字典 edu_satisfaction_rating'})
    explanation: str | None = Field(default=None, sa_type=Text, nullable=True, sa_column_kwargs={'comment': '说明'})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field('创建人；系统任务创建时为空')
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field('修改人')
    flex_form: dict[str, Any] = flex_form_field('扩展字段；租户自定义字段，结构见动态表单定义；默认 {}')
