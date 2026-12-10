from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator, model_validator

from app.db.pagination import PageParams

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128)]
Number = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)]


class TeacherDetails(BaseModel):
    model_config = ConfigDict(extra="forbid")
    org_id: UUID | None = None
    teacher_no: Number | None = None
    employment_type_code: Literal["regular", "part_time"]
    responsible_area: Annotated[str, StringConstraints(strip_whitespace=True, max_length=255)] | None = None
    mobile: str | None = Field(default=None, max_length=32)
    is_active: bool = True

    @field_validator("mobile")
    @classmethod
    def mobile_format(cls, value):
        value = (value or "").strip()
        if value and (not value.isascii() or not value.isdigit() or len(value) != 11 or not value.startswith("1")):
            raise ValueError("请输入有效的 11 位手机号")
        return value or None


class TeacherCreate(TeacherDetails):
    full_name: Name | None = None
    existing_party_id: UUID | None = None

    @model_validator(mode="after")
    def require_identity(self):
        if self.existing_party_id is None and not (self.full_name and self.mobile):
            raise ValueError("新增招生老师须填写姓名和登录手机号，或选择已有人员")
        if self.existing_party_id is not None and (self.full_name or self.mobile):
            raise ValueError("登记已有人员时使用原姓名和联系方式")
        return self


class TeacherUpdate(TeacherDetails):
    # 编辑完整表单；编号和组织不接受清空，由服务保留原值。
    full_name: Name


class TeacherAccountLink(BaseModel):
    model_config = ConfigDict(extra="forbid")
    existing_party_id: UUID | None = None
    mobile: Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^1[0-9]{10}$")] | None = None

    @model_validator(mode="after")
    def require_one_method(self):
        if (self.existing_party_id is None) == (self.mobile is None):
            raise ValueError("请选择已有人员或填写登录手机号")
        return self


class TeacherItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    org_id: UUID
    party_id: UUID
    teacher_no: str
    full_name: str = ""
    mobile: str | None = None
    has_account: bool = False
    employment_type_code: str
    responsible_area: str | None = None
    is_active: bool
    created_at: datetime
    updated_at: datetime


class TeacherListQuery(PageParams):
    org_id: UUID | None = None
    full_name: str | None = Field(default=None, max_length=128)
    employment_type_code: Literal["regular", "part_time"] | None = None
    is_active: bool | None = None
