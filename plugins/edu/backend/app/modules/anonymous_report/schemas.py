from typing import Literal
from pydantic import BaseModel, Field
from uuid import UUID

from app.modules.class_log.schemas import Input

Category = Literal["校园欺凌", "设施隐患", "师德师风", "餐饮后勤", "其他"]
Area = Literal["教学区", "宿舍区", "食堂", "操场", "校门口", "其他"]
Status = Literal["待处理", "处理中", "已办结"]


class ReportCreate(Input):
    category: Category
    area: Area
    location: str = Field(default="", max_length=255)
    description: str = Field(min_length=1, max_length=10000)
    photo_ids: list[UUID] = Field(default_factory=list, max_length=3, description="照片：先经 /api/files 直传，提交文件 ID")


class ReportQuery(BaseModel):
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=20, ge=1, le=100)
    keyword: str = Field(default="", max_length=128)
    category: Category | None = None
    status: Status | None = None


class ReportProcess(Input):
    status: Literal["处理中", "已办结"]
    process_note: str = Field(min_length=1, max_length=5000)
    expected_version: int = Field(ge=1)
