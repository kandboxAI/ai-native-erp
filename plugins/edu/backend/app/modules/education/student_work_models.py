"""学生作品与作品资料附件。"""

from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import BigInteger, DateTime, Index, Numeric, Text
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


class EduStudentWork(SQLModel, table=True):
    __tablename__ = "edu_student_work"
    __table_args__ = (
        Index("ix_edu_student_work_student_id", "student_id"),
        Index("ix_edu_student_work_class_id", "class_id"),
        Index("ix_edu_student_work_instructor_id", "instructor_id"),
        Index("ix_edu_student_work_status_code", "status_code"),
        {"comment": "学生作品：一名学生的一项专业作品，含封面、资料附件、评分与发布状态。"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(index=False)
    student_id: UUID = Field(foreign_key="edu_student.id", index=True, nullable=False, sa_column_kwargs={"comment": '学生；引用 edu_student.id'}, ondelete='RESTRICT')
    class_id: UUID = Field(foreign_key="edu_class.id", index=True, nullable=False, sa_column_kwargs={"comment": '班级；引用 edu_class.id'}, ondelete='RESTRICT')
    major_id: UUID | None = Field(default=None, foreign_key="edu_major.id", index=True, sa_column_kwargs={"comment": '专业；引用 edu_major.id'}, ondelete='RESTRICT')
    course_id: UUID | None = Field(default=None, foreign_key="edu_course.id", index=True, sa_column_kwargs={"comment": '课程；引用 edu_course.id'}, ondelete='RESTRICT')
    # 开课计划表在 master 侧 ERP 重构后已更名为 edu_sched_course_offering（原 edu_course_offering）
    offering_id: UUID | None = Field(default=None, foreign_key="edu_sched_course_offering.id", index=True, sa_column_kwargs={"comment": '开课计划；引用 edu_course_offering.id'}, ondelete='RESTRICT')
    title: str = Field(max_length=160, nullable=False, sa_column_kwargs={"comment": '资料标题'})
    description: str = Field(sa_type=Text, nullable=False, sa_column_kwargs={"comment": '说明；内部自由文本，默认不向 AI 发布'})
    cover_storage_key: str | None = Field(default=None, max_length=512, sa_column_kwargs={"comment": '私有封面文件存储键；不向 AI 发布'})
    cover_file_name: str | None = Field(default=None, max_length=255, sa_column_kwargs={"comment": '封面文件原始名称'})
    # 统一附件（H-6）：新封面走 file_attachment；为空表示历史封面，仍按 cover_storage_key 读取。
    cover_file_id: UUID | None = Field(default=None, foreign_key="file_attachment.id", sa_column_kwargs={"comment": "统一附件引用；引用 file_attachment.id；文件访问仍需鉴权"}, ondelete="RESTRICT")
    instructor_id: UUID = Field(foreign_key="edu_teacher.id", index=True, nullable=False, sa_column_kwargs={"comment": '指导教师；引用 edu_teacher.id'}, ondelete='RESTRICT')
    instructor_user_id: UUID | None = Field(default=None, foreign_key="sys_user.id", index=True, sa_column_kwargs={"comment": '指导教师用户；引用 sys_user.id'}, ondelete='RESTRICT')
    instructor_name_snapshot: str = Field(max_length=128, nullable=False, sa_column_kwargs={"comment": '指导教师姓名快照；敏感：个人信息'})
    student_name_snapshot: str = Field(max_length=128, nullable=False, sa_column_kwargs={"comment": '学生姓名快照；敏感：个人信息'})
    class_name_snapshot: str = Field(max_length=128, nullable=False, sa_column_kwargs={"comment": '班级名称快照'})
    major_name_snapshot: str | None = Field(default=None, max_length=128, sa_column_kwargs={"comment": '专业名称快照'})
    score: Decimal | None = Field(default=None, sa_type=Numeric(5, 1), sa_column_kwargs={"comment": '作品评分'})
    comment: str | None = Field(default=None, sa_type=Text, sa_column_kwargs={"comment": '评分评语；个人教育信息，默认不向 AI 发布'})
    status_code: str = Field(default="pending", max_length=16, nullable=False, sa_column_kwargs={"comment": '状态；字典 edu_student_work_status'})
    visible_to_guardian: bool = bool_field("是否对家长可见；发布后置真", default=False)
    scored_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), sa_column_kwargs={"comment": '评分时间'})
    scored_by: UUID | None = Field(default=None, foreign_key="sys_user.id", sa_column_kwargs={"comment": '评分用户；引用 sys_user.id'}, ondelete='SET NULL')
    published_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), sa_column_kwargs={"comment": '发布时间'})
    published_by: UUID | None = Field(default=None, foreign_key="sys_user.id", sa_column_kwargs={"comment": '发布用户；引用 sys_user.id'}, ondelete='SET NULL')
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人")
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field("删除人")
    flex_form: dict[str, Any] = flex_form_field()


class EduStudentWorkAttachment(SQLModel, table=True):
    __tablename__ = "edu_student_work_attachment"
    __table_args__ = (
        Index("uk_edu_student_work_attachment_storage_key", "file_storage_key", unique=True),
        Index("ix_edu_student_work_attachment_work_id", "work_id"),
        {"comment": "学生作品资料附件：作品的图片、视频、表格、文档等资料元数据。"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(index=False)
    work_id: UUID = Field(foreign_key="edu_student_work.id", index=True, nullable=False, sa_column_kwargs={"comment": '学生作品；引用 edu_student_work.id'}, ondelete='RESTRICT')
    # 统一附件（H-6）：新资料走 file_attachment；为空表示历史资料，仍按 file_storage_key 读取。
    file_id: UUID | None = Field(default=None, foreign_key="file_attachment.id", index=True, sa_column_kwargs={"comment": "统一附件引用；引用 file_attachment.id；文件访问仍需鉴权"}, ondelete="RESTRICT")
    file_storage_key: str | None = Field(default=None, max_length=512, sa_column_kwargs={"comment": '私有文件存储键；不向 AI 发布'})
    original_file_name: str = Field(max_length=255, nullable=False, sa_column_kwargs={"comment": '原始文件名；敏感：内部信息'})
    extension: str = Field(max_length=16, nullable=False, sa_column_kwargs={"comment": '文件扩展名'})
    content_type: str = Field(max_length=128, nullable=False, sa_column_kwargs={"comment": '文件 MIME 类型'})
    file_size: int = Field(sa_type=BigInteger, nullable=False, sa_column_kwargs={"comment": '文件大小，单位字节'})
    material_type_code: str = Field(max_length=16, nullable=False, sa_column_kwargs={"comment": '作品资料类型；字典 edu_student_work_material_type'})
    checksum_sha256: str = Field(max_length=64, nullable=False, sa_column_kwargs={"comment": '文件内容 SHA256 校验摘要'})
    sort_no: int = Field(default=0, nullable=False, sa_column_kwargs={"comment": '显示排序序号'})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("上传人")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人")
    flex_form: dict[str, Any] = flex_form_field()
