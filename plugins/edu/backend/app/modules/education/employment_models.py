"""就业/升学统计：证据材料、跟进记录、导出日志。"""

from datetime import date, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import BigInteger, Date, DateTime, Index
from sqlmodel import Field, SQLModel

from app.framework.db.models import (
    audit_user_field,
    created_at_field,
    flex_form_field,
    id_field,
    org_field,
    updated_at_field,
)


class EduEmploymentEvidence(SQLModel, table=True):
    __tablename__ = "edu_employment_evidence"
    __table_args__ = (
        Index("ix_edu_employment_evidence_employment_id", "employment_id"),
        {"comment": "就业升学证据材料：就业协议、劳动合同、录取通知书等佐证文件的元数据。"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(index=False)
    # 就业记录主表在 master 侧 ERP 重构后已更名为 edu_grad_employment（原 edu_student_employment）
    employment_id: UUID = Field(foreign_key="edu_grad_employment.id", index=True, nullable=False, sa_column_kwargs={"comment": '就业去向记录；引用 edu_grad_employment.id'}, ondelete='RESTRICT')
    # 统一附件（H-6）：新佐证走 file_attachment；为空表示历史材料，仍按 file_storage_key 读取。
    file_id: UUID | None = Field(default=None, foreign_key="file_attachment.id", index=True, sa_column_kwargs={"comment": "统一附件引用；引用 file_attachment.id；文件访问仍需鉴权"}, ondelete="RESTRICT")
    file_storage_key: str | None = Field(default=None, max_length=512, sa_column_kwargs={"comment": '私有文件存储键；不向 AI 发布'})
    original_file_name: str = Field(max_length=255, nullable=False, sa_column_kwargs={"comment": '原始文件名；敏感：内部信息'})
    extension: str = Field(max_length=16, nullable=False, sa_column_kwargs={"comment": '文件扩展名'})
    content_type: str = Field(max_length=128, nullable=False, sa_column_kwargs={"comment": '文件 MIME 类型'})
    file_size: int = Field(sa_type=BigInteger, nullable=False, sa_column_kwargs={"comment": '文件大小，单位字节'})
    checksum_sha256: str = Field(max_length=64, nullable=False, sa_column_kwargs={"comment": '文件内容 SHA256 校验摘要'})
    sort_no: int = Field(default=0, nullable=False, sa_column_kwargs={"comment": '显示排序序号'})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("上传人")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人")
    flex_form: dict[str, Any] = flex_form_field()


class EduEmploymentFollowup(SQLModel, table=True):
    __tablename__ = "edu_employment_followup"
    __table_args__ = (
        Index("ix_edu_employment_followup_student_id", "student_id"),
        {"comment": "就业升学跟进记录：上级核查与回访、整改闭环。"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(index=False)
    student_id: UUID = Field(foreign_key="edu_student.id", index=True, nullable=False, sa_column_kwargs={"comment": '学生；引用 edu_student.id'}, ondelete='RESTRICT')
    cohort: int | None = Field(default=None, sa_column_kwargs={"comment": '入学届别，四位年份'})
    followup_type_code: str = Field(max_length=32, nullable=False, sa_column_kwargs={"comment": '跟进方式；字典 edu_employment_followup_type'})
    method: str | None = Field(default=None, max_length=64, sa_column_kwargs={"comment": '联系与回访方式；敏感：个人信息'})
    contact: str | None = Field(default=None, max_length=64, sa_column_kwargs={"comment": '联系对象或联系方式；敏感：个人信息，默认不向 AI 发布'})
    planned_at: date | None = Field(default=None, sa_type=Date, sa_column_kwargs={"comment": '计划跟进时间'})
    completed_at: date | None = Field(default=None, sa_type=Date, sa_column_kwargs={"comment": '业务完成时间'})
    result: str | None = Field(default=None, max_length=500, sa_column_kwargs={"comment": '跟进结果；敏感：个人信息，默认不向 AI 发布'})
    issue: str | None = Field(default=None, max_length=500, sa_column_kwargs={"comment": '发现问题；敏感：个人信息，默认不向 AI 发布'})
    rectification: str | None = Field(default=None, max_length=500, sa_column_kwargs={"comment": '整改要求；敏感：个人信息，默认不向 AI 发布'})
    deadline: date | None = Field(default=None, sa_type=Date, sa_column_kwargs={"comment": '整改截止日期'})
    return_reason: str | None = Field(default=None, max_length=500, sa_column_kwargs={"comment": '最近一次回访复核打回原因；敏感：内部信息，默认不向 AI 发布'})
    status_code: str = Field(default="pending_visit", max_length=32, nullable=False, sa_column_kwargs={"comment": '状态；字典 edu_employment_followup_status'})
    owner_name: str | None = Field(default=None, max_length=128, sa_column_kwargs={"comment": '负责人姓名；敏感：个人信息，默认不向 AI 发布'})
    verified_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), sa_column_kwargs={"comment": '核查时间'})
    verified_by: UUID | None = Field(default=None, foreign_key="sys_user.id", sa_column_kwargs={"comment": '核查用户；引用 sys_user.id'}, ondelete='SET NULL')
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人")
    flex_form: dict[str, Any] = flex_form_field()


class EduEmploymentExportLog(SQLModel, table=True):
    __tablename__ = "edu_employment_export_log"
    __table_args__ = ({"comment": "就业升学导出日志。"},)

    id: UUID = id_field()
    org_id: UUID = org_field(index=False)
    file_name: str = Field(max_length=255, nullable=False, sa_column_kwargs={"comment": '导出文件名称；敏感：内部信息'})
    scope: str | None = Field(default=None, max_length=128, sa_column_kwargs={"comment": '导出范围说明；敏感：内部信息'})
    row_count: int = Field(default=0, nullable=False, sa_column_kwargs={"comment": '导出记录数，单位条'})
    exported_at: datetime = created_at_field()
    exported_by: UUID | None = Field(default=None, foreign_key="sys_user.id", sa_column_kwargs={"comment": '导出用户；引用 sys_user.id'}, ondelete='SET NULL')
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人")
    flex_form: dict[str, Any] = flex_form_field()
