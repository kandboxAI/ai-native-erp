"""学生扩展档案输入验证。"""
from copy import deepcopy
from datetime import date
from uuid import UUID
from typing import Literal
from pydantic import ConfigDict, Field, model_validator, create_model
from .schemas import OwnedBase, ItemMixin

def optional_field(field):
    result = deepcopy(field)
    result.default = None
    return result

class CertificateCreate(OwnedBase):
    can_use_in_portrait: bool | None = None
    student_id: UUID
    title: str = Field(max_length=128, min_length=1)
    category: Literal["技能证书", "职业资格", "大赛成果"]
    level: str | None = Field(default=None, max_length=64)
    issuer: str | None = Field(default=None, max_length=128)
    issue_date: date
    expiry_date: date | None = Field(default=None)
    certificate_no: str | None = Field(default=None, max_length=128)
    status: Literal["有效", "培训中", "过期"]

    @model_validator(mode="after")
    def validate_dates(self):
        if self.expiry_date and self.expiry_date < self.issue_date:
            raise ValueError("结束日期不能早于开始日期")
        return self

class CertificateItem(CertificateCreate, ItemMixin):
    pass

CertificateUpdate = create_model("CertificateUpdate", __base__=OwnedBase, **{key: (field.annotation | None, optional_field(field)) for key, field in CertificateCreate.model_fields.items() if key not in OwnedBase.model_fields})

class HonorCreate(OwnedBase):
    can_use_in_portrait: bool | None = None
    student_id: UUID
    title: str = Field(max_length=128, min_length=1)
    honor_level: str | None = Field(default=None, max_length=64)
    issuer: str | None = Field(default=None, max_length=128)
    awarded_date: date
    note: str | None = Field(default=None, max_length=1000)

class HonorItem(HonorCreate, ItemMixin):
    pass

HonorUpdate = create_model("HonorUpdate", __base__=OwnedBase, **{key: (field.annotation | None, optional_field(field)) for key, field in HonorCreate.model_fields.items() if key not in OwnedBase.model_fields})

class PostCreate(OwnedBase):
    can_use_in_portrait: bool | None = None
    student_id: UUID
    title: str = Field(max_length=128, min_length=1)
    post_kind: Literal["class", "department"]
    org_name: str = Field(max_length=128, min_length=1)
    valid_from: date
    valid_to: date | None = Field(default=None)
    note: str | None = Field(default=None, max_length=1000)

    @model_validator(mode="after")
    def validate_dates(self):
        if self.valid_to and self.valid_to <= self.valid_from:
            raise ValueError("结束日期必须晚于开始日期")
        return self

class PostItem(PostCreate, ItemMixin):
    pass

PostUpdate = create_model("PostUpdate", __base__=OwnedBase, **{key: (field.annotation | None, optional_field(field)) for key, field in PostCreate.model_fields.items() if key not in OwnedBase.model_fields})

class SkillCreate(OwnedBase):
    can_use_in_portrait: bool | None = None
    student_id: UUID
    title: str = Field(max_length=128, min_length=1)
    level: str = Field(max_length=64, min_length=1)
    assessment_date: date
    assessor: str | None = Field(default=None, max_length=128)
    note: str | None = Field(default=None, max_length=1000)

class SkillItem(SkillCreate, ItemMixin):
    pass

SkillUpdate = create_model("SkillUpdate", __base__=OwnedBase, **{key: (field.annotation | None, optional_field(field)) for key, field in SkillCreate.model_fields.items() if key not in OwnedBase.model_fields})

class EmploymentCreate(OwnedBase):
    can_use_in_portrait: bool | None = None
    student_id: UUID
    type: Literal["实习", "就业", "升学", "意向"]
    company: str = Field(max_length=128, min_length=1)
    position: str | None = Field(default=None, max_length=128)
    start_date: date
    end_date: date | None = Field(default=None)
    status: Literal["在岗", "实习中", "跟踪中", "未就业", "已结束"]
    note: str | None = Field(default=None, max_length=1000)

    @model_validator(mode="after")
    def validate_dates(self):
        if self.end_date and self.end_date < self.start_date:
            raise ValueError("结束日期不能早于开始日期")
        return self

class EmploymentItem(EmploymentCreate, ItemMixin):
    pass

EmploymentUpdate = create_model("EmploymentUpdate", __base__=OwnedBase, **{key: (field.annotation | None, optional_field(field)) for key, field in EmploymentCreate.model_fields.items() if key not in OwnedBase.model_fields})

class EmploymentFollowupCreate(OwnedBase):
    student_id: UUID
    employment_id: UUID
    follow_date: date
    method: Literal["电话", "问卷", "微信", "实地"]
    visitor: str | None = Field(default=None, max_length=128)
    content: str = Field(max_length=2000, min_length=1)

class EmploymentFollowupItem(EmploymentFollowupCreate, ItemMixin):
    pass

EmploymentFollowupUpdate = create_model("EmploymentFollowupUpdate", __base__=OwnedBase, **{key: (field.annotation | None, optional_field(field)) for key, field in EmploymentFollowupCreate.model_fields.items() if key not in OwnedBase.model_fields})

class ExitCreate(OwnedBase):
    model_config = ConfigDict(str_strip_whitespace=True)
    student_id: UUID
    date_of_leaving: date
    leaving_type: Literal["毕业", "退学", "转学"]
    destination: str | None = Field(default=None, max_length=255)
    leaving_certificate_number: str | None = Field(default=None, max_length=128)
    reason_for_leaving: str = Field(max_length=1000, min_length=1)
    starter_choices: dict[str, list[UUID]] | None = None

class ExitItem(ExitCreate, ItemMixin):
    pass

class ExitFollowupCreate(OwnedBase):
    student_id: UUID
    exit_id: UUID
    follow_date: date
    method: Literal["电话", "问卷", "微信", "实地"]
    visitor: str | None = Field(default=None, max_length=128)
    content: str = Field(max_length=2000, min_length=1)

class ExitFollowupItem(ExitFollowupCreate, ItemMixin):
    pass

ExitFollowupUpdate = create_model("ExitFollowupUpdate", __base__=OwnedBase, **{key: (field.annotation | None, optional_field(field)) for key, field in ExitFollowupCreate.model_fields.items() if key not in OwnedBase.model_fields})

