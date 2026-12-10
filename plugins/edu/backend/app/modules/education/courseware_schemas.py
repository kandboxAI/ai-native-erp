"""课件云盘请求模型。"""

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, SecretStr, field_validator

from app.db.pagination import PageParams

CoursewareFileType = Literal["ppt", "pdf", "word", "image", "video"]
ShareStatus = Literal["shared", "private"]
CoursewareFolderFilter = UUID | Literal["root"] | None


class CoursewareListQuery(PageParams):
    page_size: int = Field(default=10, ge=1, le=100)
    course_id: UUID | None = None
    folder_id: CoursewareFolderFilter = None
    file_type: CoursewareFileType | None = None
    share_status: ShareStatus | None = None


class CoursewareMobileQuery(PageParams):
    """移动端（小程序）课件查询。

    可见范围包括本人上传、个人分享及相关班级分享。班级按任课、班主任、就读或监护关系确定。
    """

    page_size: int = Field(default=10, ge=1, le=100)
    course_id: UUID | None = None
    folder_id: CoursewareFolderFilter = None
    file_type: CoursewareFileType | None = None


class CoursewareShareWrite(BaseModel):
    preserve_unavailable: bool = False
    class_ids: list[UUID] = Field(default_factory=list, max_length=200)
    user_ids: list[UUID] | None = Field(default=None, max_length=100)

    @field_validator("class_ids")
    @classmethod
    def unique_classes(cls, value: list[UUID]) -> list[UUID]:
        return list(dict.fromkeys(value))


class CoursewareExternalLinkWrite(BaseModel):
    password: SecretStr | None = None


class CoursewareExternalLinkAccess(CoursewareExternalLinkWrite):
    link_token: str
    action: Literal["view", "download", "archive"] = "view"
    courseware_id: UUID | None = None


class CoursewareRename(BaseModel):
    name: str = Field(min_length=1, max_length=128)


class CoursewareKnowledgeWrite(BaseModel):
    knowledge_base_id: UUID
    starter_choices: dict[str, list[UUID]] | None = None


class CoursewareFolderRename(BaseModel):
    folder_name: str = Field(min_length=1, max_length=128)


class CoursewareFolderCreate(CoursewareFolderRename):
    course_id: UUID
    parent_folder_id: UUID | None = None


class CoursewareMove(BaseModel):
    folder_id: UUID | None


class CoursewareFileWrite(BaseModel):
    file_id: UUID = Field(description="课件文件：先经 /api/files（场景 courseware）直传，提交文件 ID")


class CoursewareCreate(CoursewareFileWrite):
    name: str = Field(min_length=1, max_length=128)
    course_id: UUID
    folder_id: UUID | None = None
    description: str = Field(default="", max_length=1000)
