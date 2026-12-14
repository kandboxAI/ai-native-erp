"""学生成长画像：一次生成落成一份静态快照，之后档案变化不改写已生成的评价。"""

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import Index, Text, text, DateTime
from sqlalchemy.dialects.postgresql import JSONB
from sqlmodel import Field, SQLModel

from app.framework.db.models import (
    audit_user_field,
    created_at_field,
    deleted_at_field,
    flex_form_field,
    id_field,
    org_field,
    updated_at_field,
)


class EduStuPortrait(SQLModel, table=True):
    """学生画像独立版本；每次生成后立即生效，历史内容不可变。"""

    __tablename__ = "edu_stu_portrait"
    scope_revision: int = Field(default=0, nullable=False, sa_column_kwargs={"server_default": "0", "comment": "生成时学生画像取数范围修订号快照；旧版默认0"})
    __table_args__ = (
        Index("uk_edu_stu_portrait_student_id_version_no", "student_id", "version_no", unique=True),
        Index("idx_edu_stu_portrait_student_id_created_at", "student_id", "created_at"),
        {"comment": "学生画像历史版本：一行保存一次生成的完整正文、结构化分析和事实；生成即生效，无审核发布。"},
    )

    id: UUID = id_field()
    source_cutoff_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), sa_column_kwargs={"comment": "本版取数截止时间；历史未记录时为空"})
    version_no: int = Field(nullable=False, sa_column_kwargs={"comment": "同一学生内递增的画像版本号；生成时锁定学生分配"})
    plain_text: str = Field(sa_type=Text, nullable=False, sa_column_kwargs={"comment": "本次生成的完整纯文本画像；历史版本不可变"})
    facts_snapshot: dict[str, Any] = Field(default_factory=dict, sa_type=JSONB, sa_column_kwargs={"server_default": text("'{}'::jsonb"), "comment": "生成时实际提交模型的脱敏事实对象；用于复核当时取数，非关联 ID 数组；旧快照为空"})
    org_id: UUID = org_field(index=False)
    student_id: UUID = Field(foreign_key="edu_student.id", nullable=False, sa_column_kwargs={"comment": "学生"})
    headline: str = Field(sa_type=Text, nullable=False, sa_column_kwargs={"comment": "综合评价一句话"})
    report_summary: str = Field(sa_type=Text, nullable=False, sa_column_kwargs={"comment": "成长报告正文"})
    advisor_comment: str = Field(sa_type=Text, nullable=False, sa_column_kwargs={"comment": "寄语；模型拟写，页面需标明为生成内容"})
    resume_self_intro: str = Field(
        default="",
        sa_type=Text,
        nullable=False,
        sa_column_kwargs={
            "server_default": text("''"),
            "comment": "求职简历自我评价；随画像版本生成与修订，导出简历时读取；空则简历省略该模块",
        },
    )
    model_name: str = Field(max_length=64, nullable=False, sa_column_kwargs={"comment": "生成时使用的模型名称快照"})
    source_counts: dict[str, Any] = Field(
        default_factory=dict,
        sa_type=JSONB,
        nullable=False,
        sa_column_kwargs={"comment": "生成时纳入的条数；成绩、出勤、证书、技能、就业、请假、监护人、荣誉、职位、违纪、查寝、体检及本次纳入的人工访谈摘要。不含姓名、电话、证件、住址和体检编号"},
    )
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("生成人")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人")
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field("删除人；与删除时间同时出现")
    flex_form: dict[str, Any] = flex_form_field("扩展字段；租户自定义字段，结构见动态表单定义；默认 {}")


class EduStuPortraitItem(SQLModel, table=True):
    """学生画像条目：一行是优势、短板、下一步、报告亮点或建议中的一条。"""

    __tablename__ = "edu_stu_portrait_item"
    __table_args__ = (
        Index("idx_edu_stu_portrait_item_portrait_id", "portrait_id"),
        {"comment": "学生画像条目：一行是优势、短板、下一步、报告亮点或建议中的一条。"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(index=False)
    portrait_id: UUID = Field(foreign_key="edu_stu_portrait.id", nullable=False, sa_column_kwargs={"comment": "所属画像快照"})
    item_kind_key: str = Field(
        max_length=32,
        nullable=False,
        sa_column_kwargs={"comment": "条目类型标识；strength 优势、risk 短板、task 下一步、highlight 报告亮点、advice 报告建议"},
    )
    content: str = Field(sa_type=Text, nullable=False, sa_column_kwargs={"comment": "条目内容"})
    sort_no: int = Field(default=0, nullable=False, sa_column_kwargs={"comment": "同一类型内的排序号"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人")
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field("删除人；与删除时间同时出现")
    flex_form: dict[str, Any] = flex_form_field("扩展字段；租户自定义字段，结构见动态表单定义；默认 {}")
