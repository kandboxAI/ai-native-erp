"""表模型（edu_sched_change）。

初始版本由 docs/foundation-platform/data-dictionary/tools/gen_models.py 按数据字典生成，之后以本文件为准维护。
"""

from datetime import date, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import DateTime, Index, Text
from sqlmodel import Field, SQLModel

from app.framework.db.models import (
    audit_user_field,
    created_at_field,
    flex_form_field,
    id_field,
    org_field,
    updated_at_field,
)


class EduScheduleChange(SQLModel, table=True):
    """调代课：一行为一次调课、代课或改自习。"""

    __tablename__ = "edu_sched_change"
    __table_args__ = (
        Index("uk_edu_sched_change_org_id_change_no", "org_id", "change_no", unique=True),
        {'comment': '调代课：一行为一次调课、代课或改自习。'},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(index=False)
    change_no: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '申请编号'})
    change_type_code: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '类型；字典 edu_schedule_change_type'})
    original_entry_id: UUID = Field(foreign_key="edu_sched_entry.id", index=True, nullable=False, sa_column_kwargs={'comment': '原课次'})
    original_date: date = Field(nullable=False, sa_column_kwargs={'comment': '原上课日期'})
    target_entry_id: UUID | None = Field(default=None, foreign_key="edu_sched_entry.id", index=True, nullable=True, sa_column_kwargs={'comment': '调换后的课次'})
    target_date: date | None = Field(default=None, nullable=True, sa_column_kwargs={'comment': '调换后的日期'})
    applicant_teacher_id: UUID = Field(foreign_key="edu_teacher.id", index=True, nullable=False, sa_column_kwargs={'comment': '申请教师'})
    counterpart_teacher_id: UUID | None = Field(default=None, foreign_key="edu_teacher.id", index=True, nullable=True, sa_column_kwargs={'comment': '对方或代课教师'})
    reason: str | None = Field(default=None, sa_type=Text, nullable=True, sa_column_kwargs={'comment': '原因'})
    status_code: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '状态；字典 edu_schedule_change_status'})
    submitted_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), nullable=True, sa_column_kwargs={'comment': '提交时间'})
    counterpart_confirmed_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), nullable=True, sa_column_kwargs={'comment': '对方确认时间'})
    wf_instance_id: UUID | None = Field(default=None, foreign_key="wf_instance.id", index=True, nullable=True, sa_column_kwargs={'comment': '审批实例'})
    # 需求 4：请假审批通过后自动生成的调代课单回指来源请假，
    # 便于「这个代课是因为谁请假」双向可查（教师请假 → 代课 → 考勤扣款）。
    leave_item_id: UUID | None = Field(default=None, foreign_key="edu_teacher_leave_item.id", index=True, nullable=True, sa_column_kwargs={'comment': '来源请假课次；手工发起的调代课为空'})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field('创建人；系统任务创建时为空')
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field('修改人')
    flex_form: dict[str, Any] = flex_form_field('扩展字段；租户自定义字段，结构见动态表单定义；默认 {}')
