"""表模型（edu_eval_lesson_template、edu_eval_lesson_task、edu_eval_lesson_assignment、edu_eval_lesson_score）。

初始版本由 docs/foundation-platform/data-dictionary/tools/gen_models.py 按数据字典生成，之后以本文件为准维护。
"""

from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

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


class EduLessonEvaluationTemplate(SQLModel, table=True):
    """听评课模板：一行为一个评分模板。"""

    __tablename__ = "edu_eval_lesson_template"
    __table_args__ = (
        Index("uk_edu_eval_lesson_template_org_id_template_name", "org_id", "template_name", unique=True, postgresql_where=text("deleted_at is null")),
        {'comment': '听评课模板：一行为一个评分模板。'},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(index=False)
    template_name: str = Field(max_length=128, nullable=False, sa_column_kwargs={'comment': '模板名称'})
    description: str | None = Field(default=None, sa_type=Text, nullable=True, sa_column_kwargs={'comment': '说明'})
    dimension_config: Any = Field(sa_type=JSONB, nullable=False, sa_column_kwargs={'comment': '评分维度配置'})
    is_active: bool = bool_field('是否启用', default=True)
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field('创建人；系统任务创建时为空')
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field('修改人')
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field('删除人；与删除时间同时出现')
    flex_form: dict[str, Any] = flex_form_field('扩展字段；租户自定义字段，结构见动态表单定义；默认 {}')


class EduLessonEvaluationTask(SQLModel, table=True):
    """听评课任务：一行为一次听评课安排。"""

    __tablename__ = "edu_eval_lesson_task"
    __table_args__ = (
        Index("uk_edu_eval_lesson_task_org_id_task_no", "org_id", "task_no", unique=True),
        {'comment': '听评课任务：一行为一次听评课安排。'},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(index=False)
    task_no: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '任务编号'})
    evaluation_type_code: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '听评课类型；字典 edu_evaluation_type'})
    schedule_entry_id: UUID = Field(foreign_key="edu_sched_entry.id", index=True, nullable=False, sa_column_kwargs={'comment': '听课的课表条目'})
    scheduled_date: date = Field(nullable=False, sa_column_kwargs={'comment': '听课日期'})
    teacher_id: UUID = Field(foreign_key="edu_teacher.id", index=True, nullable=False, sa_column_kwargs={'comment': '授课教师'})
    template_id: UUID = Field(foreign_key="edu_eval_lesson_template.id", index=True, nullable=False, sa_column_kwargs={'comment': '评分模板'})
    template_snapshot: Any | None = Field(default=None, sa_type=JSONB, nullable=True, sa_column_kwargs={'comment': '模板快照；快照'})
    deadline_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), nullable=True, sa_column_kwargs={'comment': '截止时间'})
    status_code: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '状态；字典 edu_evaluation_task_status'})
    published_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), nullable=True, sa_column_kwargs={'comment': '发布时间'})
    remark: str | None = Field(default=None, sa_type=Text, nullable=True, sa_column_kwargs={'comment': '备注'})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field('创建人；系统任务创建时为空')
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field('修改人')
    flex_form: dict[str, Any] = flex_form_field('扩展字段；租户自定义字段，结构见动态表单定义；默认 {}')


class EduLessonEvaluationAssignment(SQLModel, table=True):
    """评课记录：一行为一位评课人对一次听课的评价。"""

    __tablename__ = "edu_eval_lesson_assignment"
    __table_args__ = (
        Index("uk_edu_eval_lesson_assignment_task_id_evaluator_user_id", "task_id", "evaluator_user_id", unique=True),
        {'comment': '评课记录：一行为一位评课人对一次听课的评价。'},
    )

    id: UUID = id_field()
    org_id: UUID = org_field()
    task_id: UUID = Field(foreign_key="edu_eval_lesson_task.id", nullable=False, sa_column_kwargs={'comment': '听评课任务'})
    evaluator_user_id: UUID = Field(foreign_key="sys_user.id", index=True, nullable=False, sa_column_kwargs={'comment': '评课人'})
    total_score: Decimal | None = Field(default=None, sa_type=Numeric(18, 2), nullable=True, sa_column_kwargs={'comment': '总分'})
    score_level_code: str | None = Field(default=None, max_length=64, nullable=True, sa_column_kwargs={'comment': '等级；字典 edu_score_level'})
    highlights: str | None = Field(default=None, sa_type=Text, nullable=True, sa_column_kwargs={'comment': '亮点'})
    issues: str | None = Field(default=None, sa_type=Text, nullable=True, sa_column_kwargs={'comment': '问题'})
    suggestions: str | None = Field(default=None, sa_type=Text, nullable=True, sa_column_kwargs={'comment': '建议'})
    status_code: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '状态；字典 edu_evaluation_assignment_status'})
    submitted_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), nullable=True, sa_column_kwargs={'comment': '提交时间'})
    reviewed_by: UUID | None = Field(default=None, foreign_key="sys_user.id", index=True, nullable=True, sa_column_kwargs={'comment': '审核人'})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field('创建人；系统任务创建时为空')
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field('修改人')
    flex_form: dict[str, Any] = flex_form_field('扩展字段；租户自定义字段，结构见动态表单定义；默认 {}')


class EduLessonEvaluationScore(SQLModel, table=True):
    """评课维度得分：一行为一条评课记录在一个维度上的得分。"""

    __tablename__ = "edu_eval_lesson_score"
    __table_args__ = (
        Index("uk_edu_eval_lesson_score_assignment_id_dimension_key", "assignment_id", "dimension_key", unique=True),
        {'comment': '评课维度得分：一行为一条评课记录在一个维度上的得分。'},
    )

    id: UUID = id_field()
    org_id: UUID = org_field()
    assignment_id: UUID = Field(foreign_key="edu_eval_lesson_assignment.id", nullable=False, sa_column_kwargs={'comment': '评课记录'})
    dimension_key: str = Field(max_length=128, nullable=False, sa_column_kwargs={'comment': '维度标识；对应模板的评分维度'})
    dimension_name_snapshot: str | None = Field(default=None, max_length=128, nullable=True, sa_column_kwargs={'comment': '维度名称；快照'})
    score_value: Decimal = Field(sa_type=Numeric(18, 2), nullable=False, sa_column_kwargs={'comment': '得分'})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field('创建人；系统任务创建时为空')
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field('修改人')
    flex_form: dict[str, Any] = flex_form_field('扩展字段；租户自定义字段，结构见动态表单定义；默认 {}')
