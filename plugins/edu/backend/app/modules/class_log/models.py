from datetime import date as CalendarDate
"""班务日志与照片。"""
from datetime import date, datetime
from uuid import UUID
from sqlalchemy import CheckConstraint, DateTime, Index, Text
from sqlmodel import Field, SQLModel
from app.framework.db.models import (id_field, org_field, created_at_field, updated_at_field,
    deleted_at_field, audit_user_field, flex_form_field)
from .recording_models import EduClassLogRecording, EduClassLogSegment  # 注册模块拥有的录音与转写表


class EduClassLog(SQLModel, table=True):
    __tablename__ = "edu_stu_class_log"
    can_use_in_portrait: bool = Field(default=True, nullable=False, sa_column_kwargs={"server_default": "true", "comment": "是否纳入学生画像展示和AI生成；独立于家长发布，默认纳入"})
    __table_args__ = (Index("idx_class_log_class_date", "class_id", "date"),
        {'comment': '班务日志：一行表示一条班务日志。'})
    id: UUID = id_field()
    org_id: UUID = org_field()
    class_id: UUID = Field(foreign_key="edu_class.id", index=True, sa_column_kwargs={"comment": '班级；引用 edu_class.id'})
    student_id: UUID | None = Field(default=None, foreign_key="edu_student.id", index=True, sa_column_kwargs={"comment": '学生；引用 edu_student.id'})
    date: CalendarDate = Field(sa_column_kwargs={'comment': '业务发生日期'})
    log_type: str = Field(max_length=32, sa_column_kwargs={"comment": '班务日志类型；沿用旧接口字段'})
    title: str = Field(max_length=200, sa_column_kwargs={"comment": '标题'})
    class_name: str = Field(max_length=128, sa_column_kwargs={"comment": '业务发生时班级名称快照；沿用旧接口字段'})
    student_name: str = Field(default="", max_length=128, sa_column_kwargs={"comment": '业务发生时学生姓名快照；敏感：个人信息'})
    teacher: str = Field(max_length=128, sa_column_kwargs={"comment": '业务发生时教师姓名快照；敏感：个人信息'})
    content: str = Field(sa_type=Text, sa_column_kwargs={"comment": '正文；自由文本，默认不向 AI 发布'})
    portrait_summary: str = Field(default="", sa_type=Text, sa_column_kwargs={"server_default": "", "comment": "当前访谈画像依据：手写总结原文或校对后AI摘要；非家长摘要，默认不向通用AI开放"})
    portrait_summary_status_code: str = Field(default="not_applicable", max_length=32, sa_column_kwargs={"server_default": "not_applicable", "comment": "摘要状态；字典 edu_class_log_summary_status"})
    portrait_summary_source_hash: str = Field(default="", max_length=64, sa_column_kwargs={"server_default": "", "comment": "总结依据的日志内容及录音校对版本 SHA-256，变更时旧摘要停止纳入"})
    portrait_summary_generated_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), sa_column_kwargs={"comment": "AI 摘要生成完成时间；非人工摘要确认时间"})
    portrait_summary_model: str = Field(default="", max_length=64, sa_column_kwargs={"server_default": "", "comment": "本次摘要模型名称；不保存密钥"})
    portrait_summary_error: str = Field(default="", max_length=300, sa_column_kwargs={"server_default": "", "comment": "可展示的摘要等待/失败原因，不保存模型原始响应"})
    portrait_summary_requested_by: UUID | None = audit_user_field("触发当前摘要任务的用户；后台重新校验其当前权限", ondelete="SET NULL")
    portrait_summary_started_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), sa_column_kwargs={"comment": "摘要任务本次领取时间；作为执行租约，超时可恢复"})
    parent_summary: str = Field(default="", sa_type=Text, sa_column_kwargs={"comment": '向监护人发布的摘要；自由文本，默认不向 AI 发布'})
    parent_visible: bool = Field(default=False, sa_column_kwargs={'comment': '是否向关联监护人发布；沿用旧接口字段'})
    published_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), sa_column_kwargs={"comment": '发布时间'})
    version: int = Field(default=1, sa_column_kwargs={'comment': '并发控制版本号'})
    created_at: datetime = created_at_field()
    updated_at: datetime = updated_at_field()
    created_by: UUID | None = audit_user_field("记录人")
    updated_by: UUID | None = audit_user_field("修改人")
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field("删除人")


class EduClassLogTodo(SQLModel, table=True):
    """一条班务记录可完成对应待办，约谈记录可同时完成周/月约谈。"""

    __tablename__ = "edu_stu_class_log_todo"
    __table_args__ = (Index("uk_edu_stu_class_log_todo_todo_id", "todo_id", unique=True),
        {"comment": "班务待办结果：一行表示一项约谈或催缴待办由哪条班务日志完成。"})
    id: UUID = id_field()
    org_id: UUID = org_field(ondelete="RESTRICT")
    todo_id: UUID = Field(foreign_key="sys_todo.id", ondelete="RESTRICT",
        sa_column_kwargs={"comment": "已完成的班务待办；引用 sys_todo.id；每项待办仅关联一条结果"})
    log_id: UUID = Field(foreign_key="edu_stu_class_log.id", ondelete="RESTRICT", index=True,
        sa_column_kwargs={"comment": "完成待办的班务记录；引用 edu_stu_class_log.id"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("关联创建人；系统匹配时为空", ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("关联修改人", ondelete="RESTRICT")
    flex_form: dict = flex_form_field()
