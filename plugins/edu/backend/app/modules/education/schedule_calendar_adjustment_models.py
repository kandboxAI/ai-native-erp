"""独立学期日期调整：只追加审批和日期证据，不改发布快照。"""
from datetime import date, datetime
from uuid import UUID
from sqlalchemy import CheckConstraint, UniqueConstraint, DateTime, Index
from sqlmodel import SQLModel, Field
from app.framework.db.models import (id_field, org_field, audit_user_field,
    created_at_field, updated_at_field, flex_form_field)


class EduScheduleCalendarAdjustment(SQLModel, table=True):
    __tablename__ = 'edu_sched_calendar_adjustment'
    __table_args__ = (UniqueConstraint('org_id','request_key'),
        Index('idx_edu_sched_calendar_adjustment_org_term_status','org_id','term_id','status_code'),
        {'comment':'学期日期调整申请：一行为停课、调休或恢复正常的一次独立审批；不删除历史。'})
    id: UUID = id_field()
    org_id: UUID = org_field(index=False,ondelete='RESTRICT')
    term_id: UUID = Field(foreign_key='edu_term.id',ondelete='RESTRICT',nullable=False,sa_column_kwargs={'comment':'所属学期；引用edu_term'})
    request_key: UUID = Field(nullable=False,sa_column_kwargs={'comment':'提交幂等键；不构成授权'})
    status_code: str = Field(max_length=64,nullable=False,sa_column_kwargs={'comment':'审批状态；字典edu_sched_review_status'})
    submitted_by: UUID = Field(foreign_key='sys_user.id',ondelete='RESTRICT',nullable=False,sa_column_kwargs={'comment':'提交人；引用sys_user；敏感：内部'})
    wf_instance_id: UUID | None = Field(default=None,foreign_key='wf_instance.id',ondelete='RESTRICT',sa_column_kwargs={'comment':'真实统一工作流实例；引用wf_instance'})
    decided_by: UUID | None = Field(default=None,foreign_key='sys_user.id',ondelete='RESTRICT',sa_column_kwargs={'comment':'实际批准或驳回人；引用sys_user；敏感：内部'})
    decided_at: datetime | None = Field(default=None,sa_type=DateTime(timezone=True),sa_column_kwargs={'comment':'实际批准或驳回时间；带时区'})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field('创建人；引用sys_user；敏感：内部',ondelete='RESTRICT')
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field('修改人；引用sys_user；敏感：内部',ondelete='RESTRICT')
    flex_form: dict = flex_form_field()


class EduScheduleCalendarAdjustmentDay(SQLModel, table=True):
    __tablename__ = 'edu_sched_calendar_adjustment_day'
    __table_args__ = (UniqueConstraint('adjustment_id','occurrence_date',name='uk_edu_sched_calendar_adjustment_day_request_date'),
        Index('idx_edu_sched_calendar_adjustment_day_org_date','org_id','occurrence_date'),
        CheckConstraint('base_version_no_snapshot > 0',name='positive_version'),
        {'comment':'日期调整明细：一行为执行日绑定的正式方案、日期安排及原因；修正追加新行，不覆盖原行。'})
    id: UUID = id_field()
    org_id: UUID = org_field(index=False,ondelete='RESTRICT')
    adjustment_id: UUID = Field(foreign_key='edu_sched_calendar_adjustment.id',ondelete='RESTRICT',nullable=False,sa_column_kwargs={'comment':'所属独立调整申请；引用edu_sched_calendar_adjustment'})
    occurrence_date: date = Field(nullable=False,sa_column_kwargs={'comment':'实际执行日期；按此日期选择正式课表'})
    action_code: str = Field(max_length=64,nullable=False,sa_column_kwargs={'comment':'日期安排；字典edu_sched_calendar_action；teaching_date等于执行日表示恢复正常'})
    teaching_date: date | None = Field(default=None,sa_column_kwargs={'comment':'调休使用的教学模板日期；只读该日周模板，不递归应用该日调整；停课为空'})
    reason: str = Field(max_length=2000,nullable=False,sa_column_kwargs={'comment':'申请原因；内部自由文本，不进入AI'})
    base_plan_id: UUID = Field(foreign_key='edu_sched_plan.id',ondelete='RESTRICT',nullable=False,sa_column_kwargs={'comment':'执行日对应的真实正式课表；引用edu_sched_plan'})
    base_version_no_snapshot: int = Field(nullable=False,sa_column_kwargs={'comment':'提交时正式课表版本号快照'})
    supersedes_day_id: UUID | None = Field(default=None,foreign_key='edu_sched_calendar_adjustment_day.id',ondelete='RESTRICT',sa_column_kwargs={'comment':'本次修正替代的已批准同日明细；引用自身表；空表示首次独立调整'})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field('创建人；引用sys_user；敏感：内部',ondelete='RESTRICT')
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field('修改人；引用sys_user；敏感：内部',ondelete='RESTRICT')
    flex_form: dict = flex_form_field()
