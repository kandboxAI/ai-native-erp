"""安全事件、涉事学生、照片、处理记录。"""
from datetime import datetime, date
from uuid import UUID
from sqlalchemy import CheckConstraint, DateTime, Index, Text, text
from sqlmodel import Field, SQLModel
from app.framework.db.models import id_field, org_field, created_at_field, updated_at_field, audit_user_field


class EduSafetyIncident(SQLModel, table=True):
    __tablename__ = "edu_safe_incident"
    __table_args__ = (
        Index("idx_safety_incident_class_time", "class_id", "happened_at"),


    {'comment': '学生安全事项：一行表示一条安全事件或学生科隐患。'})
    id: UUID = id_field()
    org_id: UUID = org_field()
    incident_kind_key: str = Field(default="incident", max_length=24, sa_column_kwargs={"server_default": text("'incident'"), "comment": "业务归属标识，incident 安全事件、hazard 隐患上报"})
    class_id: UUID | None = Field(default=None, foreign_key="edu_class.id", index=True, sa_column_kwargs={"comment": '班级；引用 edu_class.id'})
    class_name: str = Field(max_length=128, sa_column_kwargs={"comment": '业务发生时班级名称快照；沿用旧接口字段'})
    happened_at: datetime = Field(sa_type=DateTime(timezone=True), sa_column_kwargs={"comment": '事件发生时间'})
    category: str = Field(max_length=32, sa_column_kwargs={"comment": '业务分类；沿用旧接口取值，待统一字典字段'})
    title: str = Field(max_length=200, sa_column_kwargs={"comment": '标题'})
    location: str = Field(max_length=255, sa_column_kwargs={"comment": '发生地点'})
    description: str = Field(sa_type=Text, sa_column_kwargs={"comment": '说明；自由文本，默认不向 AI 发布'})
    reporter: str = Field(max_length=128, sa_column_kwargs={"comment": '上报人姓名快照；敏感：个人信息'})
    status: str = Field(default="已上报", max_length=32, index=True, sa_column_kwargs={"comment": '业务状态；沿用旧接口取值，待统一 status_code'})
    process_note: str = Field(default="", sa_type=Text, sa_column_kwargs={"comment": '处理说明；自由文本，默认不向 AI 发布'})
    parent_contacted: bool = Field(default=False, sa_column_kwargs={'comment': '是否已向监护人发送或登记家长通知；处置勾选联系家长或单独通知后为真'})
    result: str = Field(default="", sa_type=Text, sa_column_kwargs={"comment": '处置结果；自由文本，默认不向 AI 发布'})
    version: int = Field(default=1, sa_column_kwargs={'comment': '并发控制版本号'})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("上报人")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("处理人")


class EduSafetyIncidentStudent(SQLModel, table=True):
    __tablename__ = "edu_safe_incident_student"
    can_use_in_portrait: bool = Field(default=True, nullable=False, sa_column_kwargs={"server_default": "true", "comment": "是否纳入学生画像展示和AI生成；独立于家长发布，默认纳入"})
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field('最后调整关联学生或画像纳入范围的租户用户', ondelete='SET NULL')
    __table_args__ = (Index("uk_safety_incident_student", "incident_id", "student_id", unique=True),{'comment': '安全事件关联学生：一行表示一条安全事件关联学生。'})
    id: UUID = id_field()
    org_id: UUID = org_field()
    incident_id: UUID = Field(foreign_key="edu_safe_incident.id", index=True, sa_column_kwargs={"comment": '安全事件；引用 edu_safe_incident.id'})
    student_id: UUID = Field(foreign_key="edu_student.id", index=True, sa_column_kwargs={"comment": '学生；引用 edu_student.id'})
    student_name: str = Field(max_length=128, sa_column_kwargs={"comment": '业务发生时学生姓名快照；敏感：个人信息'})
    sort_no: int = Field(default=0, sa_column_kwargs={'comment': '显示顺序，数值越小越靠前'})
    created_at: datetime = created_at_field()


class EduSafetyIncidentAction(SQLModel, table=True):
    __tablename__ = "edu_safe_incident_action"
    __table_args__ = ({'comment': '安全事件处置动作：一行表示一条安全事件处置动作。'},)
    id: UUID = id_field()
    org_id: UUID = org_field()
    incident_id: UUID = Field(foreign_key="edu_safe_incident.id", index=True, sa_column_kwargs={"comment": '安全事件；引用 edu_safe_incident.id'})
    from_status: str | None = Field(default=None, max_length=32, sa_column_kwargs={"comment": '变更前状态；沿用旧接口取值'})
    to_status: str = Field(max_length=32, sa_column_kwargs={"comment": '变更后状态；沿用旧接口取值'})
    note: str = Field(sa_type=Text, sa_column_kwargs={"comment": '补充说明；自由文本，默认不向 AI 发布'})
    parent_contacted: bool = Field(default=False, sa_column_kwargs={'comment': '本次动作是否勾选联系家长；与事件 parent_contacted 一并记录'})
    result: str = Field(default="", sa_type=Text, sa_column_kwargs={"comment": '处置结果；自由文本，默认不向 AI 发布'})
    actor_name: str = Field(max_length=128, sa_column_kwargs={"comment": '动作执行人姓名快照；敏感：个人信息'})
    created_by: UUID | None = audit_user_field("办理人")
    created_at: datetime = created_at_field()
