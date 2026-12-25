from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator



class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class RequirementBody(Input):
    title: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=5000)
    acceptance_criteria: str | None = Field(default=None, max_length=2000)
    source_version_id: UUID | None = None
    knowledge_version_id: UUID | None = None
    source_location: str | None = Field(default=None, max_length=200)
    milestone_id: UUID | None = None
    task_ids: list[UUID] = Field(default_factory=list, max_length=500)
    updated_at: AwareDatetime | None = None
    is_shared: bool = False

    @model_validator(mode="after")
    def validate_source(self):
        if self.knowledge_version_id and self.source_version_id:
            raise ValueError("需求只能选择一种来源")
        if self.source_location and not (self.source_version_id or self.knowledge_version_id):
            raise ValueError("请先选择来源资料版本")
        if len(set(self.task_ids)) != len(self.task_ids):
            raise ValueError("请勿重复关联任务")
        return self
