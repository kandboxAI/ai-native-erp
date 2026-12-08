"""手机批次及学生收发明细；名单快照保留历史。"""
from datetime import date, datetime, time
from uuid import UUID
from sqlalchemy import CheckConstraint, DateTime, Index, Time, text
from sqlmodel import SQLModel, Field
from app.framework.db.models import (
    id_field, org_field, created_at_field, updated_at_field,
    audit_user_field, flex_form_field,
)


class PhoneAudit(SQLModel):
    id: UUID = id_field()
    org_id: UUID = org_field()
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人")
    flex_form: dict = flex_form_field()


class EduPhoneWindowSetting(PhoneAudit, table=True):
    __tablename__ = "edu_stu_phone_window_setting"
    __table_args__ = (
        Index("uk_edu_stu_phone_window_setting_org_id", "org_id", unique=True),
        {"comment": "学校手机上交时段配置：一行表示一所学校每天三个半小时窗口的开始时间。"},
    )
    org_id: UUID = org_field(index=False, ondelete="RESTRICT")
    morning: time = Field(sa_type=Time, sa_column_kwargs={"comment": "早间窗口开始时间，上海本地时间"})
    noon: time = Field(sa_type=Time, sa_column_kwargs={"comment": "午间窗口开始时间，上海本地时间"})
    evening: time = Field(sa_type=Time, sa_column_kwargs={"comment": "晚间窗口开始时间，上海本地时间"})


class EduPhoneBatch(PhoneAudit, table=True):
    __tablename__ = "edu_stu_phone_batch"
    __table_args__ = (


        Index("uk_edu_stu_phone_batch_window", "class_id", "batch_date", "session_code",
              unique=True, postgresql_where=text("window_ends_at is not null")),
    {'comment': '班级手机收发批次：一行表示一条班级手机收发批次。'})
    batch_no: str = Field(max_length=64, unique=True, sa_column_kwargs={"comment": '批次编号'})
    class_id: UUID = Field(foreign_key="edu_class.id", index=True, sa_column_kwargs={"comment": '班级；引用 edu_class.id'})
    class_name: str = Field(max_length=128, sa_column_kwargs={"comment": '业务发生时班级名称快照；沿用旧接口字段'})
    batch_date: date = Field(sa_column_kwargs={"comment": "手机收发批次日期"})
    session_code: str = Field(max_length=16, sa_column_kwargs={"comment": '收发时段；字典 student_phone_session'})
    window_starts_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), sa_column_kwargs={"comment": "上交窗口开始时间快照，旧批次为空"})
    window_ends_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), sa_column_kwargs={"comment": "上交窗口结束时间快照，旧批次为空"})
    teacher_name: str = Field(max_length=255, sa_column_kwargs={"comment": '教师姓名快照；敏感：个人信息'})
    status: str = Field(default="active", max_length=16, sa_column_kwargs={"comment": '业务状态；沿用旧接口取值，待统一 status_code'})
    qr_nonce: str = Field(max_length=64, sa_column_kwargs={"comment": '扫码随机凭据；敏感：机密，不向 AI 发布'})
    remark: str | None = Field(default=None, max_length=500, sa_column_kwargs={"comment": '备注；自由文本，默认不向 AI 发布'})
    closed_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), sa_column_kwargs={"comment": '关闭时间'})
    closed_by: UUID | None = audit_user_field("结束批次的人")


class EduPhoneRecord(PhoneAudit, table=True):
    __tablename__ = "edu_stu_phone_record"
    __table_args__ = (
        Index("uk_phone_record_student", "batch_id", "student_id", unique=True),
        CheckConstraint("returned_at is null or (collected_at is not null and returned_at >= collected_at)", name="phone_return_after_collect"),


    {'comment': '学生手机收发明细：一行表示一条学生手机收发明细。'})
    batch_id: UUID = Field(foreign_key="edu_stu_phone_batch.id", index=True, sa_column_kwargs={"comment": '业务批次'})
    student_id: UUID = Field(foreign_key="edu_student.id", index=True, sa_column_kwargs={"comment": '学生；引用 edu_student.id'})
    student_name: str = Field(max_length=128, sa_column_kwargs={"comment": '业务发生时学生姓名快照；敏感：个人信息'})
    student_no: str = Field(max_length=64, sa_column_kwargs={"comment": '业务发生时学号快照；敏感：个人信息'})
    collected_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), sa_column_kwargs={"comment": '收取时间'})
    collected_by: UUID | None = audit_user_field("收取确认人")
    collect_source: str | None = Field(default=None, max_length=16, sa_column_kwargs={"comment": '收取来源；沿用旧接口字段'})
    returned_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), sa_column_kwargs={"comment": '归还时间'})
    returned_by: UUID | None = audit_user_field("发还确认人")
    return_source: str | None = Field(default=None, max_length=16, sa_column_kwargs={"comment": '归还来源；沿用旧接口字段'})
    remark: str | None = Field(default=None, max_length=500, sa_column_kwargs={"comment": '备注；自由文本，默认不向 AI 发布'})
