"""智能组卷任务与密卷访问日志。"""
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import Column, Index, Text, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlmodel import Field, SQLModel

from app.framework.db.models import (
    audit_user_field, created_at_field, deleted_at_field, flex_form_field,
    id_field, org_field, updated_at_field,
)


class EduPaperTask(SQLModel, table=True):
    __tablename__ = "edu_res_paper_task"
    __table_args__ = (
        Index("uk_edu_res_paper_task_org_no", "org_id", "task_no", unique=True),
        Index("ix_edu_paper_task_course_status", "course_id", "status_code"),
        {"comment": "智能组卷任务；保存组卷配置和试卷快照。"},
    )
    id: UUID = id_field()
    org_id: UUID = org_field(index=False)
    task_no: str = Field(max_length=64, nullable=False, sa_column_kwargs={"comment": '任务编号'})
    task_name: str = Field(max_length=128, nullable=False, sa_column_kwargs={"comment": '任务名称'})
    course_id: UUID = Field(foreign_key="edu_course.id", index=True, nullable=False, sa_column_kwargs={"comment": '课程；引用 edu_course.id'})
    status_code: str = Field(default="pending_confirm", max_length=32, nullable=False, sa_column_kwargs={"comment": '业务状态'})
    config_json: dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSONB, nullable=False, server_default=text("'{}'::jsonb"), comment='组卷任务配置结构；试卷生成参数'))
    papers_json: list[dict[str, Any]] = Field(default_factory=list, sa_column=Column(JSONB, nullable=False, server_default=text("'[]'::jsonb"), comment='生成试卷结构；敏感：机密，未发布试题不向 AI 检索发布'))
    security_checks_json: list[dict[str, Any]] = Field(default_factory=list, sa_column=Column(JSONB, nullable=False, server_default=text("'[]'::jsonb"), comment='试卷安全检查结果结构'))
    risk_level: str = Field(default="low", max_length=16, nullable=False, sa_column_kwargs={"comment": '风险等级；沿用旧接口字段'})
    generation_round: int = Field(default=1, nullable=False, sa_column_kwargs={"comment": '生成轮次'})
    creator_user_id: UUID = Field(foreign_key="sys_user.id", nullable=False, sa_column_kwargs={"comment": '创建用户；引用 sys_user.id'})
    creator_name: str = Field(max_length=128, nullable=False, sa_column_kwargs={"comment": '创建人姓名快照；敏感：个人信息'})
    generated_at: datetime = Field(nullable=False, sa_column_kwargs={"comment": '生成时间'})
    sealed_at: datetime | None = Field(default=None, sa_column_kwargs={"comment": '封卷时间'})
    delivered_at: datetime | None = Field(default=None, sa_column_kwargs={"comment": '交付时间'})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人")
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field("删除人")
    flex_form: dict[str, Any] = flex_form_field("扩展字段")


class EduPaperSecurityLog(SQLModel, table=True):
    __tablename__ = "edu_res_paper_security_log"
    __table_args__ = ({"comment": "密卷生成、查看、下载、打印和状态变更日志。"},)
    id: UUID = id_field()
    org_id: UUID = org_field(index=False)
    task_id: UUID = Field(foreign_key="edu_res_paper_task.id", index=True, nullable=False, sa_column_kwargs={"comment": '试卷任务；引用 edu_res_paper_task.id'})
    action_code: str = Field(max_length=32, nullable=False, sa_column_kwargs={"comment": '操作；字典 edu_paper_action'})
    paper_version: str | None = Field(default=None, max_length=16, sa_column_kwargs={"comment": '试卷版本号'})
    operator_user_id: UUID = Field(foreign_key="sys_user.id", nullable=False, sa_column_kwargs={"comment": '操作用户；引用 sys_user.id，沿用旧接口字段'})
    operator_name: str = Field(max_length=128, nullable=False, sa_column_kwargs={"comment": '操作人姓名快照；敏感：个人信息'})
    detail: str = Field(sa_type=Text, nullable=False, sa_column_kwargs={"comment": '操作详情；自由文本，默认不向 AI 发布'})
    ip_address: str | None = Field(default=None, max_length=64, sa_column_kwargs={"comment": '来源 IP 地址；敏感：个人信息'})
    result_code: str = Field(default="success", max_length=16, nullable=False, sa_column_kwargs={"comment": '操作结果'})
    created_at: datetime = created_at_field()

