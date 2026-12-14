"""课件云盘表模型。"""

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import CheckConstraint, Column, DateTime, Index, Text, text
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


class EduCoursewareFolder(SQLModel, table=True):
    """教师在所属课程中建立的课件文件夹。"""

    __tablename__ = "edu_res_courseware_folder"
    __table_args__ = (
        Index("idx_edu_res_courseware_folder_course_id", "course_id"),
        Index(
            "uk_edu_res_courseware_folder_org_course_creator_parent_name",
            "org_id", "course_id", "created_by", "parent_folder_id", "folder_name", unique=True,
            postgresql_where=text("deleted_at is null"), postgresql_nulls_not_distinct=True,
        ),
        {"comment": "课件云盘文件夹；一行表示一名教师为一门课程创建的文件夹。"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(index=False, ondelete="RESTRICT")
    course_id: UUID = Field(foreign_key="edu_course.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "所属课程；引用 edu_course.id"})
    parent_folder_id: UUID | None = Field(
        default=None, foreign_key="edu_res_courseware_folder.id", ondelete="RESTRICT", index=True,
        sa_column_kwargs={"comment": "上级课件文件夹；引用 edu_res_courseware_folder.id，空值表示根目录"},
    )
    folder_name: str = Field(max_length=128, sa_column_kwargs={"comment": "文件夹显示名称"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("文件夹创建人", ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人", ondelete="RESTRICT")
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field("删除人", ondelete="RESTRICT")
    flex_form: dict[str, Any] = flex_form_field()


class EduCoursewareFolderShare(SQLModel, table=True):
    __tablename__ = "edu_res_courseware_folder_share"
    __table_args__ = (
        CheckConstraint("(class_id IS NULL) <> (recipient_user_id IS NULL)", name="ck_edu_res_courseware_folder_share_recipient"),
        Index("uk_edu_res_courseware_folder_share_recipient", "folder_id", "class_id", "recipient_user_id",
              unique=True, postgresql_nulls_not_distinct=True),
        {"comment": "课件文件夹分享；一行授权一个班级或租户用户查看当前目录内的课件。"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(ondelete="RESTRICT")
    folder_id: UUID = Field(foreign_key="edu_res_courseware_folder.id", ondelete="CASCADE", sa_column_kwargs={"comment": "课件文件夹"})
    class_id: UUID | None = Field(default=None, foreign_key="edu_class.id", ondelete="RESTRICT", index=True, sa_column_kwargs={"comment": "接收班级；与接收人二选一"})
    recipient_user_id: UUID | None = Field(default=None, foreign_key="sys_user.id", ondelete="RESTRICT", index=True, sa_column_kwargs={"comment": "接收人用户 ID；与接收班级二选一，个人信息"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("分享人", ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人", ondelete="RESTRICT")
    flex_form: dict[str, Any] = flex_form_field()


class EduCourseware(SQLModel, table=True):
    """一个上传到课件云盘的文件。"""

    __tablename__ = "edu_res_courseware"
    __table_args__ = (
        Index("uk_edu_res_courseware_file_id", "file_id", unique=True),
        Index("ix_edu_courseware_course_created", "course_id", "created_at"),
        {"comment": "课件云盘：一行为一个课件。文件统一存放在 file_attachment（file_id），本表只保存课件业务信息。"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(index=False)
    course_id: UUID = Field(foreign_key="edu_course.id", index=True, nullable=False, sa_column_kwargs={"comment": '课程；引用 edu_course.id'})
    folder_id: UUID | None = Field(default=None, foreign_key="edu_res_courseware_folder.id", ondelete="RESTRICT", index=True, sa_column_kwargs={"comment": "所属课件文件夹；空值表示根目录"})
    name: str = Field(max_length=128, nullable=False, sa_column_kwargs={"comment": '名称'})
    description: str | None = Field(default=None, sa_type=Text, sa_column_kwargs={"comment": '说明；自由文本，默认不向 AI 发布'})
    file_id: UUID = Field(foreign_key="file_attachment.id", nullable=False, sa_column_kwargs={"comment": "课件文件；引用 file_attachment"})
    file_type_code: str = Field(max_length=32, nullable=False, sa_column_kwargs={"comment": '文件类型；字典 edu_courseware_file_type'})
    page_count: int = Field(default=0, nullable=False, sa_column_kwargs={"server_default": text("0"), 'comment': '总页数'})
    preview_json: list[dict[str, Any]] = Field(
        default_factory=list,
        sa_column=Column(JSONB, nullable=False, server_default=text("'[]'::jsonb"), comment='预览结构：页面及转换状态，不作为主业务关系'))
    uploader_user_id: UUID = Field(foreign_key="sys_user.id", index=True, nullable=False, sa_column_kwargs={"comment": '上传用户；引用 sys_user.id'})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人")
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field("删除人")
    flex_form: dict[str, Any] = flex_form_field()


class EduCoursewareShare(SQLModel, table=True):
    """课件分享给一个班级。"""

    __tablename__ = "edu_res_courseware_share"
    __table_args__ = (
        Index("uk_edu_res_courseware_share_courseware_class", "courseware_id", "class_id", unique=True),
        {"comment": "课件班级分享；一行表示一个课件对一个班级可见。"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(index=False)
    courseware_id: UUID = Field(foreign_key="edu_res_courseware.id", index=True, nullable=False, sa_column_kwargs={"comment": '课件；引用 edu_res_courseware.id'})
    class_id: UUID = Field(foreign_key="edu_class.id", index=True, nullable=False, sa_column_kwargs={"comment": '班级；引用 edu_class.id'})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("分享人")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人")
    flex_form: dict[str, Any] = flex_form_field()


class EduCoursewareUserShare(SQLModel, table=True):
    __tablename__ = "edu_res_courseware_user_share"
    __table_args__ = (
        Index("uk_edu_res_courseware_user_share_recipient", "courseware_id", "recipient_user_id", unique=True),
        {"comment": "课件个人分享；一行表示一份课件授权给一个租户用户查看。"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(ondelete="RESTRICT")
    courseware_id: UUID = Field(foreign_key="edu_res_courseware.id", ondelete="CASCADE", sa_column_kwargs={"comment": "课件 ID"})
    recipient_user_id: UUID = Field(foreign_key="sys_user.id", ondelete="RESTRICT", index=True, sa_column_kwargs={"comment": "接收人用户 ID；引用 sys_user.id，个人信息"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("分享人", ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人", ondelete="RESTRICT")
    flex_form: dict[str, Any] = flex_form_field()


class EduCoursewareExternalShare(SQLModel, table=True):
    __tablename__ = "edu_res_courseware_external_share"
    __table_args__ = (
        Index("uk_edu_res_courseware_external_share_courseware", "courseware_id", unique=True),
        Index("uk_edu_res_courseware_external_share_folder", "folder_id", unique=True),
        Index("uk_edu_res_courseware_external_share_link_token", "link_token", unique=True),
        CheckConstraint("(courseware_id IS NULL) <> (folder_id IS NULL)",
                        name="ck_edu_res_courseware_external_share_one_target"),
        {"comment": "课件云盘外部分享；一行表示一个课件或文件夹的对外访问链接。"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(ondelete="RESTRICT")
    courseware_id: UUID | None = Field(default=None, foreign_key="edu_res_courseware.id", ondelete="CASCADE", sa_column_kwargs={"comment": "分享的课件；引用 edu_res_courseware.id"})
    folder_id: UUID | None = Field(default=None, foreign_key="edu_res_courseware_folder.id", ondelete="CASCADE", sa_column_kwargs={"comment": "分享的文件夹；引用 edu_res_courseware_folder.id"})
    is_recursive: bool = Field(default=False, sa_column_kwargs={
        "comment": "是否包含子文件夹；已有链接默认保持原分享范围", "server_default": text("false"),
    })
    link_token: str = Field(max_length=64, sa_column_kwargs={"comment": "外部分享的随机访问凭据；敏感"})
    password_hash: str | None = Field(default=None, max_length=60, sa_column_kwargs={"comment": "访问密码的 bcrypt 哈希；空值表示无需密码；机密"})
    expires_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), sa_column_kwargs={"comment": "外部链接失效时间；为空表示永久有效"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("分享人", ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人", ondelete="RESTRICT")
    flex_form: dict[str, Any] = flex_form_field()

