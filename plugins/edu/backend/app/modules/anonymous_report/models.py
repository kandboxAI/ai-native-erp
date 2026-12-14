"""匿名线索、照片和处理记录；身份仅向授权管理人员披露。"""
from uuid import UUID
from datetime import datetime
from sqlalchemy import Text, CheckConstraint
from sqlmodel import SQLModel, Field
from app.framework.db.models import id_field, org_field, created_at_field, updated_at_field, audit_user_field


class EduAnonymousReport(SQLModel, table=True):
    __tablename__ = "edu_safe_anonymous_report"
    __table_args__ = ({'comment': '匿名上报：一行表示一条匿名上报。'})
    id: UUID = id_field()
    org_id: UUID = org_field()
    student_id: UUID = Field(foreign_key="edu_student.id", index=True, sa_column_kwargs={"comment": '学生；引用 edu_student.id'})
    reporter_name: str = Field(max_length=128, sa_column_kwargs={"comment": '上报人姓名快照；敏感：个人信息'})
    reporter_student: str = Field(max_length=64, sa_column_kwargs={"comment": '上报学生姓名快照；敏感：个人信息'})
    reporter_class: str = Field(default="", max_length=128, sa_column_kwargs={"comment": '上报班级名称快照'})
    category: str = Field(max_length=32, sa_column_kwargs={"comment": '业务分类；沿用旧接口取值，待统一字典字段'})
    area: str = Field(max_length=32, sa_column_kwargs={"comment": '责任区域'})
    location: str = Field(default="", max_length=255, sa_column_kwargs={"comment": '发生地点'})
    description: str = Field(sa_type=Text, sa_column_kwargs={"comment": '说明；自由文本，默认不向 AI 发布'})
    status: str = Field(default="待处理", max_length=32, index=True, sa_column_kwargs={"comment": '业务状态；沿用旧接口取值，待统一 status_code'})
    process_note: str = Field(default="", sa_type=Text, sa_column_kwargs={"comment": '处理说明；自由文本，默认不向 AI 发布'})
    version: int = Field(default=1, sa_column_kwargs={'comment': '并发控制版本号'})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("上报账号")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("处理账号")


class EduAnonymousReportAction(SQLModel, table=True):
    __tablename__ = "edu_safe_anonymous_report_action"
    __table_args__ = ({'comment': '匿名上报处理动作：一行表示一条匿名上报处理动作。'},)
    id: UUID = id_field()
    org_id: UUID = org_field()
    report_id: UUID = Field(foreign_key="edu_safe_anonymous_report.id", index=True, sa_column_kwargs={"comment": '匿名上报；引用 edu_safe_anonymous_report.id'})
    from_status: str = Field(max_length=32, sa_column_kwargs={"comment": '变更前状态；沿用旧接口取值'})
    to_status: str = Field(max_length=32, sa_column_kwargs={"comment": '变更后状态；沿用旧接口取值'})
    note: str = Field(sa_type=Text, sa_column_kwargs={"comment": '补充说明；自由文本，默认不向 AI 发布'})
    actor_name: str = Field(max_length=128, sa_column_kwargs={"comment": '动作执行人姓名快照；敏感：个人信息'})
    created_by: UUID | None = audit_user_field("处理账号")
    created_at: datetime = created_at_field()
