"""部门岗位；任职由人事模块维护。"""
from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.db.pagination import PageParams


class PositionWrite(BaseModel):
    org_id: UUID
    position_no: str = Field(min_length=1, max_length=64)
    position_name: str = Field(min_length=1, max_length=128)
    department_id: UUID
    parent_position_id: UUID | None = None
    is_department_head: bool = False
    headcount: int | None = Field(default=None, ge=1)
    sort_no: int | None = None
    is_active: bool = True


class PositionCreate(PositionWrite):
    create_knowledge_base: bool = Field(default=True, description="本次新增时创建岗位知识库")
    is_knowledge_review_exempt: bool = Field(default=True, description="新建的岗位知识库是否整库免审")


class PositionUpdate(PositionWrite):
    create_knowledge_base: bool = Field(default=False, description="仅在岗位尚未绑定知识库时补建")
    is_knowledge_review_exempt: bool = Field(default=True, description="新建知识库的免审设置，或明确指定关联库时修改该库的免审设置")
    knowledge_base_id: UUID | None = Field(default=None, description="关联指定知识库，明确传空解除绑定")


class PositionItem(PositionWrite):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    updated_at: datetime


class PositionQuery(PageParams):
    org_id: UUID | None = None
    is_active: bool | None = None
