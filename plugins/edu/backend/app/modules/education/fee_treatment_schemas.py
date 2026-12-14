"""特殊待遇名单维护请求。"""
from uuid import UUID
from typing import Literal
from pydantic import BaseModel, Field, field_validator
from app.db.pagination import PageParams


class TreatmentGroupSave(BaseModel):
    org_id: UUID
    group_name: str = Field(min_length=1, max_length=128)
    remark: str | None = Field(default=None, max_length=1000)
    student_ids: list[UUID] = Field(default_factory=list, max_length=5000)

    @field_validator("group_name")
    @classmethod
    def name(cls, value):
        if not value.strip():
            raise ValueError("请填写特殊待遇名单名称")
        return value.strip()

    @field_validator("student_ids")
    @classmethod
    def members(cls, value):
        if len(set(value)) != len(value):
            raise ValueError("学生不能重复")
        return value


class TreatmentGroupQuery(PageParams):
    org_id: UUID
    keyword: str | None = Field(default=None, max_length=128)


class TreatmentStudentQuery(PageParams):
    keyword: str | None = Field(default=None, max_length=128)
    membership_key: Literal["member", "available"] = "member"
    class_id: UUID | None = None
    major_id: UUID | None = None
    cohort: int | None = Field(default=None, ge=1900, le=2200)
    grade_level: int | None = Field(default=None, ge=1, le=20)


class TreatmentMembersChange(BaseModel):
    action_key: Literal["add", "remove"]
    student_ids: list[UUID] = Field(min_length=1, max_length=5000)

    @field_validator("student_ids")
    @classmethod
    def unique_ids(cls, value):
        if len(set(value)) != len(value):
            raise ValueError("学生不能重复")
        return value


class TreatmentGroupName(BaseModel):
    remark: str | None = Field(default=None, max_length=1000)
    group_name: str = Field(min_length=1, max_length=128)

    @field_validator("group_name")
    @classmethod
    def name(cls, value):
        if not value.strip():
            raise ValueError("请填写特殊待遇名单名称")
        return value.strip()
