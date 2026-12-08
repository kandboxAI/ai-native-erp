from datetime import date as Date, datetime
from uuid import UUID
from sqlalchemy import CheckConstraint, Index, Text
from sqlmodel import SQLModel, Field
from app.framework.db.models import id_field, org_field, created_at_field, updated_at_field, audit_user_field


class HolidayBatch(SQLModel, table=True):
    __tablename__ = "edu_res_holiday_homework_batch"
    __table_args__ = (CheckConstraint("end_date >= start_date", name="ck_homework_dates"),
        CheckConstraint("alert_days BETWEEN 1 AND 30", name="ck_homework_alert_days"),
         {'comment': '假期作业批次：一行表示一条假期作业批次。'})
    id: UUID = id_field()
    org_id: UUID = org_field()
    academic_year: str = Field(max_length=64, sa_column_kwargs={"comment": '学年标签快照；沿用旧接口字段'})
    academic_term: str = Field(max_length=128, sa_column_kwargs={"comment": '学期标签快照；沿用旧接口字段'})
    kind: str = Field(max_length=16, sa_column_kwargs={"comment": '假期类型；沿用旧接口字段'})
    title: str = Field(max_length=200, sa_column_kwargs={"comment": '标题'})
    start_date: Date = Field(sa_column_kwargs={'comment': '开始日期'})
    end_date: Date = Field(sa_column_kwargs={'comment': '结束日期'})
    deadline: str = Field(max_length=5, sa_column_kwargs={"comment": '提交截止日期'})
    alert_days: int = Field(default=2, sa_column_kwargs={'comment': '临近截止提醒提前天数'})
    assignment: str = Field(sa_type=Text, sa_column_kwargs={"comment": '作业要求；自由文本，默认不向 AI 发布'})
    version: int = Field(default=1, sa_column_kwargs={'comment': '并发控制版本号'})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("布置人")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人")


class HolidayBatchClass(SQLModel, table=True):
    __tablename__ = "edu_res_holiday_homework_class"
    __table_args__ = (Index("uk_homework_batch_class", "batch_id", "class_id", unique=True),{'comment': '假期作业发布班级：一行表示一条假期作业发布班级。'})
    id: UUID = id_field()
    org_id: UUID = org_field()
    batch_id: UUID = Field(foreign_key="edu_res_holiday_homework_batch.id", index=True, sa_column_kwargs={"comment": '业务批次'})
    class_id: UUID = Field(foreign_key="edu_class.id", index=True, sa_column_kwargs={"comment": '班级；引用 edu_class.id'})


class HolidaySubmission(SQLModel, table=True):
    __tablename__ = "edu_res_holiday_homework_submission"
    __table_args__ = (Index("uk_homework_student_day", "batch_id", "student_id", "date", unique=True),
         {'comment': '学生假期作业提交：一行表示一条学生假期作业提交。'})
    id: UUID = id_field()
    org_id: UUID = org_field()
    batch_id: UUID = Field(foreign_key="edu_res_holiday_homework_batch.id", index=True, sa_column_kwargs={"comment": '业务批次'})
    student_id: UUID = Field(foreign_key="edu_student.id", index=True, sa_column_kwargs={"comment": '学生；引用 edu_student.id'})
    class_id: UUID = Field(foreign_key="edu_class.id", index=True, sa_column_kwargs={"comment": '班级；引用 edu_class.id'})
    date: Date = Field(sa_column_kwargs={'comment': '业务发生日期'})
    note: str = Field(default="", sa_type=Text, sa_column_kwargs={"comment": '补充说明；自由文本，默认不向 AI 发布'})
    source: str = Field(max_length=16, sa_column_kwargs={"comment": '数据来源；沿用旧接口字段'})
    submitted_at: datetime = created_at_field()
    version: int = Field(default=1, sa_column_kwargs={'comment': '并发控制版本号'})
    created_by: UUID | None = audit_user_field("实际上传账号")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改账号")
