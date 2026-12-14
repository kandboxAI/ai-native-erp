from datetime import date

from pydantic import BaseModel, Field

from app.db.pagination import PageParams


class MaterialDef(BaseModel):
    title: str = Field(max_length=200)
    file_type_code: str = "DOCX"
    is_required: bool = False


class IndicatorInput(BaseModel):
    id: str | None = None
    indicator_code: str | None = Field(default=None, max_length=64)
    indicator_name: str = Field(max_length=160)
    requirement: str | None = None
    responsible_dept: str | None = Field(default=None, max_length=128)
    responsible_person: str | None = Field(default=None, max_length=128)
    is_enabled: bool = True
    materials: list[MaterialDef] = Field(default_factory=list)


class CategoryInput(BaseModel):
    id: str | None = None
    indicator_code: str | None = Field(default=None, max_length=64)
    indicator_name: str = Field(max_length=160)
    description: str | None = None
    color: str | None = Field(default=None, max_length=32)
    is_enabled: bool = True
    indicators: list[IndicatorInput] = Field(default_factory=list)


class TemplateSave(BaseModel):
    name: str = Field(max_length=160)
    inspection_type_code: str = Field(max_length=32)
    version: str = Field(default="v1.0", max_length=32)
    is_enabled: bool = True
    description: str | None = None
    categories: list[CategoryInput] = Field(default_factory=list)


class TaskQuery(PageParams):
    keyword: str | None = Field(default=None, max_length=128)
    status: str | None = None
    inspection_type: str | None = None


class TaskCreate(BaseModel):
    name: str = Field(max_length=160)
    inspection_type_code: str = Field(max_length=32)
    template_id: str | None = None
    academic_term: str | None = Field(default=None, max_length=64)
    inspection_date: date | None = None
    issuer: str | None = Field(default=None, max_length=128)
    owner: str | None = Field(default=None, max_length=128)
    departments: list[str] = Field(default_factory=list)
    remark: str | None = None


class TaskPatch(BaseModel):
    name: str | None = Field(default=None, max_length=160)
    academic_term: str | None = Field(default=None, max_length=64)
    inspection_date: date | None = None
    issuer: str | None = Field(default=None, max_length=128)
    owner: str | None = Field(default=None, max_length=128)
    departments: list[str] | None = None
    remark: str | None = None


class MaterialPatch(BaseModel):
    """材料人工维护：标题、摘要、正文（AI 生成本期不实现，正文仅人工编辑）。"""

    title: str | None = Field(default=None, max_length=200)
    summary: str | None = None
    content: str | None = None
