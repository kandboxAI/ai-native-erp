"""班级公共区责任分配、卫生报备、现场照片。"""
from datetime import date as Date, datetime
from uuid import UUID
from sqlalchemy import Index, Text, CheckConstraint, text
from sqlmodel import Field, SQLModel
from app.framework.db.models import id_field, org_field, created_at_field, updated_at_field, audit_user_field, deleted_at_field


class EduHygieneAssignment(SQLModel, table=True):
    __tablename__ = "edu_safe_hygiene_assignment"
    __table_args__ = (Index("uk_hygiene_assignment_class", "class_id", unique=True),{'comment': '班级卫生责任区域分配：一行表示一条班级卫生责任区域分配。'})
    id: UUID = id_field()
    org_id: UUID = org_field()
    class_id: UUID = Field(foreign_key="edu_class.id", sa_column_kwargs={"comment": '班级；引用 edu_class.id'})
    area: str = Field(max_length=255, sa_column_kwargs={"comment": '责任区域'})
    version: int = Field(default=1, sa_column_kwargs={'comment': '并发控制版本号'})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("分配人")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人")


class EduHygieneReport(SQLModel, table=True):
    __tablename__ = "edu_safe_hygiene_report"
    __table_args__ = (
        Index("uk_hygiene_report_class_day_slot", "class_id", "date", "slot_key", unique=True, postgresql_where=text("deleted_at IS NULL")),



    {'comment': '班级卫生报备：一行表示一条班级卫生报备。'})
    id: UUID = id_field()
    org_id: UUID = org_field()
    class_id: UUID = Field(foreign_key="edu_class.id", index=True, sa_column_kwargs={"comment": '班级；引用 edu_class.id'})
    class_name: str = Field(max_length=128, sa_column_kwargs={"comment": '业务发生时班级名称快照；沿用旧接口字段'})
    date: Date = Field(index=True, sa_column_kwargs={"comment": '业务发生日期'})
    slot_key: str = Field(max_length=16, sa_column_kwargs={"comment": '程序定义的签到时段标识'})
    area: str = Field(max_length=255, sa_column_kwargs={"comment": '责任区域'})
    duty_student_id: UUID | None = Field(default=None, foreign_key="edu_student.id", sa_column_kwargs={"comment": '值日学生；引用 edu_student.id'})
    duty_student: str = Field(default="", max_length=128, sa_column_kwargs={"comment": '值日学生姓名快照；敏感：个人信息'})
    reporter: str = Field(max_length=128, sa_column_kwargs={"comment": '上报人姓名快照；敏感：个人信息'})
    reported_at: datetime = created_at_field()
    status: str = Field(max_length=32, sa_column_kwargs={"comment": '业务状态；沿用旧接口取值，待统一 status_code'})
    source: str = Field(max_length=16, sa_column_kwargs={"comment": '数据来源；沿用旧接口字段'})
    remark: str = Field(default="", sa_type=Text, sa_column_kwargs={"comment": '备注；自由文本，默认不向 AI 发布'})
    version: int = Field(default=1, sa_column_kwargs={'comment': '并发控制版本号'})
    created_by: UUID | None = audit_user_field("报备账号")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改账号")
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field("删除账号")
