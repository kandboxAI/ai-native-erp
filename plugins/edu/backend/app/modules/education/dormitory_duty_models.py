"""自定义日期实际查寝排班（保留已发布表和列名），不修改值班老师的角色授权。"""
from datetime import date, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, Index, UniqueConstraint, text
from sqlmodel import Field, SQLModel
from app.framework.db.models import (id_field, org_field, audit_user_field, created_at_field,
    updated_at_field, deleted_at_field, flex_form_field, bool_field)


class EduDormWeekendDuty(SQLModel, table=True):
    __tablename__ = 'edu_dorm_weekend_duty'
    __table_args__ = (
        Index('uk_edu_dorm_weekend_duty_org_id_weekend_friday', 'org_id', 'weekend_friday', unique=True,
              postgresql_where=text('deleted_at is null')),
        CheckConstraint('ends_at > starts_at', name='ck_edu_dorm_weekend_duty_time_order'),
        {'comment': '查寝排班；一行为一所学校一段自定义日期的实际值班时段及启用状态'},
    )
    id: UUID = id_field()
    org_id: UUID = org_field(index=False, ondelete='RESTRICT')
    weekend_friday: date = Field(nullable=False, sa_column_kwargs={'comment': '排班起始日期，不限星期；保留历史列名weekend_friday，接口为duty_date'})
    starts_at: datetime = Field(sa_type=DateTime(timezone=True), nullable=False, sa_column_kwargs={'comment': '临时查寝授权开始时间；含此时刻'})
    ends_at: datetime = Field(sa_type=DateTime(timezone=True), nullable=False, sa_column_kwargs={'comment': '临时查寝授权结束时间；不含此时刻'})
    is_active: bool = bool_field('是否启用此查寝排班', default=True)
    version_no: int = Field(default=1, nullable=False, sa_column_kwargs={'comment': '排班并发修改版本号；每次修改加一'})
    remark: str = Field(default='', max_length=500, nullable=False, sa_column_kwargs={'comment': '排班说明；自由文本，默认不向AI发布'})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field('创建排班的租户用户', ondelete='SET NULL')
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field('最后修改排班的租户用户', ondelete='SET NULL')
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field('删除排班的租户用户', ondelete='SET NULL')
    flex_form: dict[str, Any] = flex_form_field()


class EduDormWeekendDutyTeacher(SQLModel, table=True):
    __tablename__ = 'edu_dorm_weekend_duty_teacher'
    __table_args__ = (
        UniqueConstraint('duty_id', 'teacher_id', name='uk_edu_dorm_weekend_duty_teacher_duty_id_teacher_id'),
        Index('idx_edu_dorm_weekend_duty_teacher_teacher_id', 'teacher_id'),
        {'comment': '查寝值班老师；一行为一位教师在某次自定义日期排班中的任职'},
    )
    id: UUID = id_field()
    org_id: UUID = org_field(index=False, ondelete='RESTRICT')
    duty_id: UUID = Field(foreign_key='edu_dorm_weekend_duty.id', ondelete='CASCADE', nullable=False, sa_column_kwargs={'comment': '所属查寝排班'})
    teacher_id: UUID = Field(foreign_key='edu_teacher.id', ondelete='RESTRICT', nullable=False, sa_column_kwargs={'comment': '值班教师教育身份'})
    teacher_name_snapshot: str = Field(max_length=128, nullable=False, sa_column_kwargs={'comment': '安排值班时的教师姓名快照；敏感：个人信息'})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field('安排该教师值班的租户用户', ondelete='SET NULL')
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field('最后修改人', ondelete='SET NULL')
    flex_form: dict[str, Any] = flex_form_field()
