"""迎检资料：模板、指标树、检查任务与材料清单。

模板 = template + indicator（含 类别/指标 两级，用 node_type_code 区分）；
任务 = task + material（material 挂在模板指标上，任务展示时按 template 指标 join 材料）。
AI 生成本期不做（#6 已确认），source_code 本期仅取 uploaded/system。
"""

from datetime import date, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import BigInteger, Date, DateTime, Index, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlmodel import Field, SQLModel

from app.framework.db.models import (
    audit_user_field,
    bool_field,
    created_at_field,
    deleted_at_field,
    flex_form_field,
    id_field,
    org_field,
    updated_at_field,
)


class EduInspectionTemplate(SQLModel, table=True):
    __tablename__ = "edu_inspection_template"
    __table_args__ = (
        Index("ix_edu_inspection_template_type", "inspection_type_code"),
        {"comment": "迎检资料模板：一次检查类型下的资料指标体系（类别→指标）。"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(index=False)
    name: str = Field(max_length=160, nullable=False, sa_column_kwargs={"comment": '名称'})
    inspection_type_code: str = Field(max_length=32, nullable=False, sa_column_kwargs={"comment": '迎检类型；字典 edu_inspection_type'})
    version: str = Field(default="v1.0", max_length=32, nullable=False, sa_column_kwargs={"comment": '版本标识'})
    is_enabled: bool = bool_field("是否启用", default=True)
    description: str | None = Field(default=None, sa_type=Text, sa_column_kwargs={"comment": '说明；内部自由文本，默认不向 AI 发布'})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人")
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field("删除人")
    flex_form: dict[str, Any] = flex_form_field()


class EduInspectionIndicator(SQLModel, table=True):
    __tablename__ = "edu_inspection_indicator"
    __table_args__ = (
        Index("ix_edu_inspection_indicator_template_id", "template_id"),
        Index("ix_edu_inspection_indicator_parent_id", "parent_id"),
        {"comment": "迎检指标节点：node_type_code=category 为类别，indicator 为指标；支持自关联嵌套。"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(index=False)
    template_id: UUID = Field(foreign_key="edu_inspection_template.id", index=True, nullable=False, sa_column_kwargs={"comment": '迎检模板；引用 edu_inspection_template.id'}, ondelete='RESTRICT')
    parent_id: UUID | None = Field(default=None, foreign_key="edu_inspection_indicator.id", index=True, sa_column_kwargs={"comment": '父级指标；引用 edu_inspection_indicator.id'}, ondelete='RESTRICT')
    node_type_code: str = Field(default="indicator", max_length=16, nullable=False, sa_column_kwargs={"comment": '指标节点类型；字典 edu_inspection_node_type'})
    level_no: int = Field(default=0, nullable=False, sa_column_kwargs={"comment": '指标层级，类别为0、指标为1'})
    indicator_code: str | None = Field(default=None, max_length=64, sa_column_kwargs={"comment": '指标编号；旧接口字段，待迁移至 indicator_no'})
    indicator_name: str = Field(max_length=160, nullable=False, sa_column_kwargs={"comment": '指标名称'})
    requirement: str | None = Field(default=None, sa_type=Text, sa_column_kwargs={"comment": '指标要求；内部自由文本，默认不向 AI 发布'})
    description: str | None = Field(default=None, sa_type=Text, sa_column_kwargs={"comment": '说明；内部自由文本，默认不向 AI 发布'})
    color: str | None = Field(default=None, max_length=32, sa_column_kwargs={"comment": '展示颜色'})
    responsible_dept: str | None = Field(default=None, max_length=128, sa_column_kwargs={"comment": '责任部门名称说明'})
    responsible_person: str | None = Field(default=None, max_length=128, sa_column_kwargs={"comment": '责任人姓名；敏感：个人信息，默认不向 AI 发布'})
    materials_json: list[dict[str, Any]] = Field(
        default_factory=list,
        sa_type=JSONB,
        sa_column_kwargs={"comment": "模板材料定义 JSON；[{title,file_type_code,is_required}]，任务创建时实例化；默认 []"},
    )
    sort_no: int = Field(default=0, nullable=False, sa_column_kwargs={"comment": '显示排序序号'})
    is_enabled: bool = bool_field("是否启用", default=True)
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人")
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field("删除人")
    flex_form: dict[str, Any] = flex_form_field()


class EduInspectionTask(SQLModel, table=True):
    __tablename__ = "edu_inspection_task"
    __table_args__ = (
        Index("uk_edu_inspection_task_no", "task_no", unique=True),
        Index("ix_edu_inspection_task_status", "status_code"),
        Index("ix_edu_inspection_task_template_id", "template_id"),
        {"comment": "迎检任务：某次检查工作的执行单，引用模板并挂载材料清单。"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(index=False)
    task_no: str = Field(max_length=32, nullable=False, sa_column_kwargs={"comment": '任务编号'})
    name: str = Field(max_length=160, nullable=False, sa_column_kwargs={"comment": '名称'})
    inspection_type_code: str = Field(max_length=32, nullable=False, sa_column_kwargs={"comment": '迎检类型；字典 edu_inspection_type'})
    template_id: UUID | None = Field(default=None, foreign_key="edu_inspection_template.id", index=True, sa_column_kwargs={"comment": '迎检模板；引用 edu_inspection_template.id'}, ondelete='RESTRICT')
    template_name_snapshot: str | None = Field(default=None, max_length=160, sa_column_kwargs={"comment": '创建任务时的模板名称快照'})
    academic_term: str | None = Field(default=None, max_length=64, sa_column_kwargs={"comment": '任务所属学期文字说明'})
    inspection_date: date | None = Field(default=None, sa_type=Date, sa_column_kwargs={"comment": '检查日期'})
    issuer: str | None = Field(default=None, max_length=128, sa_column_kwargs={"comment": '检查发起单位说明'})
    owner_user_id: UUID | None = Field(default=None, foreign_key="sys_user.id", sa_column_kwargs={"comment": '负责人；引用 sys_user.id'}, ondelete='RESTRICT')
    owner_name: str | None = Field(default=None, max_length=128, sa_column_kwargs={"comment": '负责人姓名；敏感：个人信息，默认不向 AI 发布'})
    departments_json: list[str] = Field(
        default_factory=list,
        sa_type=JSONB,
        sa_column_kwargs={"comment": "参与部门列表 JSON；默认 []"},
    )
    status_code: str = Field(default="pending_confirm", max_length=32, nullable=False, sa_column_kwargs={"comment": '状态；字典 edu_inspection_task_status'})
    progress: int = Field(default=0, nullable=False, sa_column_kwargs={"comment": '任务完成百分比，范围 0 至 100'})
    remark: str | None = Field(default=None, sa_type=Text, sa_column_kwargs={"comment": '备注；内部自由文本，默认不向 AI 发布'})
    generated_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), sa_column_kwargs={"comment": '生成时间'})
    confirmed_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), sa_column_kwargs={"comment": '确认时间'})
    confirmed_by: UUID | None = Field(default=None, foreign_key="sys_user.id", sa_column_kwargs={"comment": '确认用户；引用 sys_user.id'}, ondelete='SET NULL')
    archived_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), sa_column_kwargs={"comment": '归档时间'})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人")
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field("删除人")
    flex_form: dict[str, Any] = flex_form_field()


class EduInspectionMaterial(SQLModel, table=True):
    __tablename__ = "edu_inspection_material"
    __table_args__ = (
        Index("ix_edu_inspection_material_task_id", "task_id"),
        Index("ix_edu_inspection_material_indicator_id", "indicator_id"),
        {"comment": "迎检材料：任务下按指标挂载的资料项（上传或系统生成）。"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(index=False)
    task_id: UUID = Field(foreign_key="edu_inspection_task.id", index=True, nullable=False, sa_column_kwargs={"comment": '迎检任务；引用 edu_inspection_task.id'}, ondelete='RESTRICT')
    indicator_id: UUID | None = Field(default=None, foreign_key="edu_inspection_indicator.id", index=True, sa_column_kwargs={"comment": '迎检指标；引用 edu_inspection_indicator.id'}, ondelete='RESTRICT')
    title: str = Field(max_length=200, nullable=False, sa_column_kwargs={"comment": '资料标题'})
    file_type_code: str = Field(default="DOCX", max_length=16, nullable=False, sa_column_kwargs={"comment": '资料文件类型；字典 edu_inspection_file_type'})
    source_code: str = Field(default="uploaded", max_length=16, nullable=False, sa_column_kwargs={"comment": '迎检材料来源；字典 edu_inspection_material_source'})
    status_code: str = Field(default="missing", max_length=16, nullable=False, sa_column_kwargs={"comment": '状态；字典 edu_inspection_material_status'})
    is_required: bool = bool_field("是否必需材料", default=False)
    # 统一附件（H-6）：新上传材料走 file_attachment；为空表示历史材料或系统生成内容。
    file_id: UUID | None = Field(default=None, foreign_key="file_attachment.id", index=True, sa_column_kwargs={"comment": "统一附件引用；引用 file_attachment.id；文件访问仍需鉴权"}, ondelete="RESTRICT")
    file_storage_key: str | None = Field(default=None, max_length=512, sa_column_kwargs={"comment": '私有文件存储键；不向 AI 发布'})
    original_file_name: str | None = Field(default=None, max_length=255, sa_column_kwargs={"comment": '原始文件名；敏感：内部信息'})
    extension: str | None = Field(default=None, max_length=16, sa_column_kwargs={"comment": '文件扩展名'})
    content_type: str | None = Field(default=None, max_length=128, sa_column_kwargs={"comment": '文件 MIME 类型'})
    file_size: int | None = Field(default=None, sa_type=BigInteger, sa_column_kwargs={"comment": '文件大小，单位字节'})
    summary: str | None = Field(default=None, sa_type=Text, sa_column_kwargs={"comment": '材料摘要；内部自由文本，默认不向 AI 发布'})
    content: str | None = Field(default=None, sa_type=Text, sa_column_kwargs={"comment": '材料内容；内部自由文本，默认不向 AI 发布'})
    generated_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), sa_column_kwargs={"comment": '生成时间'})
    confirmed_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), sa_column_kwargs={"comment": '确认时间'})
    confirmed_by: UUID | None = Field(default=None, foreign_key="sys_user.id", sa_column_kwargs={"comment": '确认用户；引用 sys_user.id'}, ondelete='SET NULL')
    sort_no: int = Field(default=0, nullable=False, sa_column_kwargs={"comment": '显示排序序号'})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("上传人")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人")
    flex_form: dict[str, Any] = flex_form_field()
