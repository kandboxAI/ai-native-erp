"""学生入团文书的一次成功额度和持久生成任务。"""
from datetime import datetime
from typing import Any
from uuid import UUID
from sqlalchemy import CheckConstraint, DateTime, Index, UniqueConstraint
from sqlalchemy.schema import conv
from sqlmodel import Field, SQLModel
from app.framework.db.models import id_field, org_field, audit_user_field, created_at_field, updated_at_field, flex_form_field


class EduStuLeagueDraftGeneration(SQLModel, table=True):
    __tablename__ = 'edu_stu_league_draft_generation'
    __table_args__ = (
        UniqueConstraint('student_id', 'draft_kind_code', name='uk_edu_stu_league_draft_generation_student_id_draft_kind_code'),
        Index('idx_edu_stu_league_draft_generation_status_code_started_at', 'status_code', 'started_at'),
        CheckConstraint('attempt_count >= 0', name=conv('ck_edu_stu_league_draft_generation_attempt_count')),
        {'comment': '学生入团文书生成；一行为一名学生一种文书的任务及终身一次成功额度，失败不消耗成功额度'},
    )
    id: UUID = id_field()
    org_id: UUID = org_field(ondelete='RESTRICT', index=False)
    student_id: UUID = Field(foreign_key='edu_student.id', ondelete='RESTRICT', nullable=False, sa_column_kwargs={'comment': '额度所属学生教育身份；更换账号不重置'})
    draft_kind_code: str = Field(max_length=32, nullable=False, sa_column_kwargs={'comment': '文书类型；字典 edu_league_draft_kind'})
    status_code: str = Field(default='queued', max_length=32, nullable=False, sa_column_kwargs={'comment': '生成任务状态；字典 edu_league_generation_status'})
    source_key: str = Field(max_length=32, nullable=False, sa_column_kwargs={'comment': '触发来源稳定标识：student学生点击、approval审批通过'})
    attempt_count: int = Field(default=0, nullable=False, sa_column_kwargs={'comment': '已开始执行次数；作为过期任务结果的并发栅栏'})
    started_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), sa_column_kwargs={'comment': '最近一次执行开始时间；超时后允许任务重新领取'})
    completed_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), sa_column_kwargs={'comment': '成功生成并保存的时间；有值表示一次额度已使用，不因清稿或改账号重置'})
    portrait_id: UUID | None = Field(default=None, foreign_key='edu_stu_portrait.id', ondelete='RESTRICT', sa_column_kwargs={'comment': '成功稿使用的文字画像版本；不在任务中保存画像正文'})
    error_message: str | None = Field(default=None, max_length=256, sa_column_kwargs={'comment': '可展示的失败说明；不保存模型原始响应、画像或凭据'})
    requested_by: UUID | None = audit_user_field('触发任务的租户用户；自动任务为审批动作人', ondelete='SET NULL')
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field('创建人', ondelete='SET NULL')
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field('最后修改人；系统执行保持请求动作人', ondelete='SET NULL')
    flex_form: dict[str, Any] = flex_form_field()
