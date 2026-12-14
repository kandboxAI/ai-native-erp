"""题库与课程章节表模型。"""
from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import Column, DateTime, Index, Numeric, Text, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlmodel import Field, SQLModel

from app.framework.db.models import (
    audit_user_field, bool_field, created_at_field, deleted_at_field,
    flex_form_field, id_field, org_field, updated_at_field,
)


class EduCourseChapter(SQLModel, table=True):
    """一门课程下的一个章节。"""
    __tablename__ = "edu_res_course_chapter"
    __table_args__ = (
        Index("uk_edu_res_course_chapter_course_no", "course_id", "chapter_no",
              unique=True, postgresql_where=text("deleted_at is null")),
        {"comment": "课程章节；供题库、组卷和教学资源共同引用。"},
    )
    id: UUID = id_field()
    org_id: UUID = org_field(index=False)
    course_id: UUID = Field(foreign_key="edu_course.id", index=True, nullable=False, sa_column_kwargs={"comment": '课程；引用 edu_course.id'})
    chapter_no: str = Field(max_length=64, nullable=False, sa_column_kwargs={"comment": '章节编号'})
    chapter_name: str = Field(max_length=128, nullable=False, sa_column_kwargs={"comment": '章节名称'})
    sort_no: int = Field(default=0, nullable=False, sa_column_kwargs={"server_default": text("0"), 'comment': '显示顺序，数值越小越靠前'})
    is_active: bool = bool_field("是否启用", default=True)
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人")
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field("删除人")
    flex_form: dict[str, Any] = flex_form_field("扩展字段")


class EduQuestion(SQLModel, table=True):
    """题库中的一道题。"""
    __tablename__ = "edu_res_question"
    __table_args__ = (
        Index("uk_edu_res_question_org_no", "org_id", "question_no", unique=True),
        Index("ix_edu_question_course_status", "course_id", "status_code"),
        {"comment": "题库题目；课程和章节使用真实外键。"},
    )
    id: UUID = id_field()
    org_id: UUID = org_field(index=False)
    question_no: str = Field(max_length=64, nullable=False, sa_column_kwargs={"comment": '试题编号'})
    course_id: UUID = Field(foreign_key="edu_course.id", index=True, nullable=False, sa_column_kwargs={"comment": '课程；引用 edu_course.id'})
    chapter_id: UUID | None = Field(default=None, foreign_key="edu_res_course_chapter.id", index=True, sa_column_kwargs={"comment": '课程章节；引用 edu_res_course_chapter.id'})
    question_type_code: str = Field(max_length=64, nullable=False, sa_column_kwargs={"comment": '题型；字典 edu_question_type'})
    stem: str = Field(sa_type=Text, nullable=False, sa_column_kwargs={"comment": '题干；未公开试题不向 AI 检索发布'})
    options_json: list[str] = Field(default_factory=list, sa_column=Column(JSONB, nullable=False, server_default=text("'[]'::jsonb"), comment='选项结构：选项标识及正文'))
    answer_json: list[str] = Field(default_factory=list, sa_column=Column(JSONB, nullable=False, server_default=text("'[]'::jsonb"), comment='参考答案结构；敏感：机密'))
    analysis: str | None = Field(default=None, sa_type=Text, sa_column_kwargs={"comment": '答案解析；未公开试题不向 AI 检索发布'})
    default_score: Decimal = Field(default=Decimal("0"), sa_type=Numeric(8, 2), nullable=False, sa_column_kwargs={"comment": '默认分值，单位：分'})
    difficulty_code: str = Field(max_length=64, nullable=False, sa_column_kwargs={"comment": '难度；字典 edu_question_difficulty'})
    knowledge_point: str | None = Field(default=None, max_length=255, sa_column_kwargs={"comment": '知识点说明'})
    tags_json: list[str] = Field(default_factory=list, sa_column=Column(JSONB, nullable=False, server_default=text("'[]'::jsonb"), comment='题目标签文本列表'))
    author_user_id: UUID = Field(foreign_key="sys_user.id", index=True, nullable=False, sa_column_kwargs={"comment": '编写用户；引用 sys_user.id'})
    source_name: str = Field(max_length=128, nullable=False, sa_column_kwargs={"comment": '试题来源说明'})
    status_code: str = Field(default="draft", max_length=64, nullable=False, sa_column_kwargs={"comment": '业务状态'})
    review_comment: str | None = Field(default=None, max_length=1000, sa_column_kwargs={"comment": '审核意见；自由文本，默认不向 AI 发布'})
    reviewed_by: UUID | None = Field(default=None, foreign_key="sys_user.id", sa_column_kwargs={"comment": '审核用户；引用 sys_user.id'})
    reviewed_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), sa_column_kwargs={"comment": '审核时间'})
    used_count: int = Field(default=0, nullable=False, sa_column_kwargs={"comment": '使用次数'})
    last_used_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), sa_column_kwargs={"comment": '最近使用时间'})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人")
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field("删除人")
    flex_form: dict[str, Any] = flex_form_field("扩展字段")
