from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

from .project_task_schemas import task_choices


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class NewMaterial(Input):
    file_id: UUID
    title: str = Field(min_length=1, max_length=255)
    kind_code: str
    is_shared: bool = False

    @model_validator(mode="after")
    def valid_kind(self):
        if self.kind_code not in {item["value"] for item in task_choices("mini_material_kind")}:
            raise ValueError("资料分类无效")
        if self.kind_code == "contract" and self.is_shared:
            raise ValueError("合同原件不能共享给普通项目成员")
        return self


class MaterialBatch(Input):
    items: list[NewMaterial] = Field(min_length=1, max_length=10)

    @model_validator(mode="after")
    def distinct(self):
        if len({row.file_id for row in self.items}) != len(self.items) or len({row.title for row in self.items}) != len(self.items):
            raise ValueError("请勿重复上传同一附件或使用重复标题")
        return self


class VersionBody(Input):
    file_id: UUID
    previous_version_no: int = Field(ge=1, strict=True)
    change_note: str = Field(min_length=1, max_length=500)


class RequirementBody(Input):
    title: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=5000)
    acceptance_criteria: str | None = Field(default=None, max_length=2000)
    source_version_id: UUID | None = None
    source_location: str | None = Field(default=None, max_length=200)
    milestone_id: UUID | None = None
    task_ids: list[UUID] = Field(default_factory=list, max_length=500)
    updated_at: AwareDatetime | None = None
    is_shared: bool = False

    @model_validator(mode="after")
    def validate_source(self):
        if self.source_location and not self.source_version_id:
            raise ValueError("请先选择来源资料版本")
        if len(set(self.task_ids)) != len(self.task_ids):
            raise ValueError("请勿重复关联任务")
        return self
