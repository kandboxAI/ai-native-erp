from datetime import date as Date, datetime
from uuid import UUID
from sqlalchemy import CheckConstraint, Index
from sqlmodel import Field, SQLModel
from app.framework.db.models import id_field, org_field, created_at_field, audit_user_field
from .review_models import EduDutyReviewBatch, EduDutyReviewTask  # 框架按 models.py 收集本模块模型


class EduDutyEightPunch(SQLModel, table=True):
    __tablename__ = "edu_safe_duty_punch"
    __table_args__ = (
        Index("uk_duty_eight_teacher_class_day_slot", "teacher_id", "class_id", "date", "slot_key", unique=True),

    {'comment': '教师到岗记录：一行表示一条教师到岗记录。'})
    id: UUID = id_field()
    org_id: UUID = org_field()
    teacher_id: UUID = Field(foreign_key="edu_teacher.id", sa_column_kwargs={"comment": '教师；引用 edu_teacher.id'})
    class_id: UUID = Field(foreign_key="edu_class.id", index=True, sa_column_kwargs={"comment": '班级；引用 edu_class.id'})
    date: Date = Field(index=True, sa_column_kwargs={"comment": '业务发生日期'})
    slot_key: str = Field(max_length=16, sa_column_kwargs={"comment": '程序定义的签到时段标识'})
    teacher: str = Field(max_length=128, sa_column_kwargs={"comment": '业务发生时教师姓名快照；敏感：个人信息'})
    class_name: str = Field(max_length=128, sa_column_kwargs={"comment": '业务发生时班级名称快照；沿用旧接口字段'})
    punched_at: datetime = created_at_field()
    remark: str = Field(default="", max_length=1000, sa_column_kwargs={"comment": '备注；自由文本，默认不向 AI 发布'})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("到岗账号")
