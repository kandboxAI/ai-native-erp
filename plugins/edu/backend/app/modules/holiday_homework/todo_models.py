"""每日应交作业的业务来源；待办状态由统一待办模块维护。"""
from datetime import date, datetime
from typing import Any
from uuid import UUID
from sqlalchemy import Index, UniqueConstraint
from sqlmodel import Field, SQLModel
from app.framework.db.models import id_field, org_field, created_at_field, updated_at_field, audit_user_field, flex_form_field


class HolidayHomeworkTask(SQLModel, table=True):
    __tablename__ = 'edu_res_holiday_task'
    __table_args__ = (
        UniqueConstraint('batch_id', 'student_id', 'homework_date', name='uk_edu_res_holiday_task_batch_id_student_id_homework_date'),
        Index('idx_edu_res_holiday_task_batch_id_homework_date', 'batch_id', 'homework_date'),
        Index('idx_edu_res_holiday_task_student_id_homework_date', 'student_id', 'homework_date'),
        {'comment': '假期作业每日应交事项；一行为某批次一名学生一天的业务待办来源，保留历史，不提供删除入口'},
    )
    id: UUID = id_field()
    org_id: UUID = org_field(ondelete='RESTRICT', index=False)
    batch_id: UUID = Field(foreign_key='edu_res_holiday_homework_batch.id', ondelete='RESTRICT', nullable=False, sa_column_kwargs={'comment': '所属寒暑假作业批次'})
    student_id: UUID = Field(foreign_key='edu_student.id', ondelete='RESTRICT', nullable=False, sa_column_kwargs={'comment': '应交作业的学生教育身份'})
    homework_date: date = Field(nullable=False, sa_column_kwargs={'comment': '应交作业日期；按该日班级成员有效期匹配布置范围'})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field('创建来源事项的租户用户；定时扫描为空', ondelete='SET NULL')
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field('最后修订人', ondelete='SET NULL')
    flex_form: dict[str, Any] = flex_form_field()
