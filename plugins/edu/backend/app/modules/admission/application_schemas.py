from datetime import date, datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from app.db.pagination import PageParams
from app.framework.datetime_local import parse_datetime_input
from .schemas import Name
from app.auth.login_email import normalize_login_mobile


class ApplicationBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    org_id: UUID | None = None
    full_name: Name
    identity_no: str | None = Field(default=None, max_length=18, description="有意向时可选，进入待缴费必须补齐；编辑留空保留已有证件")
    guardian_name: Name | None = None
    guardian_mobile: str | None = Field(default=None, max_length=32)
    recruitment_source: str | None = Field(default=None, max_length=255, description="招生来源，自定义文本，可选")
    enrollment_progress_code: Literal["interested", "awaiting_payment"] | None = None
    gender_code: str = Field(min_length=1, max_length=64)
    mobile: str = Field(max_length=32)
    email: str | None = Field(default=None, max_length=254)
    major_id: UUID
    campaign_id: UUID
    teacher_id: UUID
    term_id: UUID = Field(..., description="意向入学学期")
    cohort: int = Field(..., ge=2000, le=2200, description="届（入学年份）")
    applied_at: datetime
    residence_type_code: str = Field(min_length=1, max_length=64)
    category_code: str | None = Field(default=None, max_length=64)
    requested_tuition_reduction: Decimal = Field(default=Decimal("0.00"), ge=0, le=100000000, decimal_places=2)
    selected_fee_item_ids: list[UUID] | None = Field(
        default=None,
        max_length=100,
        description="兼容旧客户端字段，已停用；招生申请不再自动出账，传入内容忽略",
    )
    expected_updated_at: datetime | None = None

    @field_validator("identity_no", mode="before")
    @classmethod
    def valid_identity(cls, value):
        from app.modules.masterdata.identity import normalize_id_card
        if value is None or (isinstance(value, str) and not value.strip()):
            return None
        number = normalize_id_card(value)
        if number is None:
            raise ValueError("请输入有效的18位居民身份证号")
        return number

    @model_validator(mode="after")
    def boarding_gender(self):
        if bool(self.guardian_name) != bool(self.guardian_mobile):
            raise ValueError("家长姓名和家长手机号请一并填写")
        if self.guardian_mobile and self.guardian_mobile == self.mobile:
            raise ValueError("家长手机号不能与学生本人手机号相同")
        if self.residence_type_code == "boarding" and self.gender_code not in {"male", "female"}:
            raise ValueError("选择寄宿时，性别请选择男或女，以便分配宿舍")
        return self

    @field_validator("guardian_name", "guardian_mobile", "recruitment_source", mode="before")
    @classmethod
    def optional_guardian(cls, value):
        return value.strip() or None if isinstance(value, str) else value

    @field_validator("guardian_mobile")
    @classmethod
    def valid_guardian_mobile(cls, value):
        return normalize_login_mobile(value) if value else None

    @field_validator("applied_at", "expected_updated_at", mode="before")
    @classmethod
    def timezone(cls, value):
        return parse_datetime_input(value) if value is not None else None

    @field_validator("mobile")
    @classmethod
    def valid_mobile(cls, value):
        return normalize_login_mobile(value)

    @field_validator("email")
    @classmethod
    def valid_email(cls, value):
        value = (value or "").strip()
        if value:
            import re
            if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", value):
                raise ValueError("请输入有效的邮箱地址")
        return value or None

    @field_validator("selected_fee_item_ids")
    @classmethod
    def unique_fee_items(cls, value):
        if value is None:
            return None
        if len(set(value)) != len(value):
            raise ValueError("缴费项目不能重复勾选")
        return value


class FeePackageQuery(BaseModel):
    """默认缴费包试算参数。"""

    model_config = ConfigDict(extra="forbid")
    org_id: UUID | None = None
    major_id: UUID
    cohort: int = Field(..., ge=2000, le=2200)
    residence_type_code: str | None = Field(default=None, max_length=64)
    applied_at: datetime | None = None
    requested_tuition_reduction: Decimal = Field(default=Decimal("0.00"), ge=0, le=100000000, decimal_places=2)

    @field_validator("applied_at", mode="before")
    @classmethod
    def timezone(cls, value):
        return parse_datetime_input(value) if value is not None else None


EnrollmentProgress = Literal["interested", "awaiting_payment", "awaiting_enrollment", "enrolled", "cancelled"]


class ApplicationCreateBody(ApplicationBody):
    pass


class ApplicationQuery(PageParams):
    org_id: UUID | None = None
    full_name: str | None = Field(default=None, max_length=128)
    major_id: UUID | None = None
    teacher_id: UUID | None = None
    campaign_id: UUID | None = None
    status_code: str | None = Field(default=None, max_length=64)
    enrollment_progress_code: EnrollmentProgress | None = None
    enrollment_candidates_only: bool = False


class ApplicationItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    org_id: UUID
    party_id: UUID
    guardian_name: str | None = None
    guardian_mobile: str | None = None
    recruitment_source: str | None = None
    application_no: str
    major_id: UUID
    campaign_id: UUID
    teacher_id: UUID | None = None
    term_id: UUID | None = None
    cohort: int
    applied_at: datetime
    residence_type_code: str | None = None
    category_code: str | None = None
    is_payment_confirmed: bool
    paid_on: date | None = None
    tuition_bill_id: UUID | None = None
    requested_tuition_reduction: Decimal
    status_code: str
    enrollment_progress_code: EnrollmentProgress
    can_edit_progress: bool = False
    full_name: str = ""
    identity_no_masked: str | None = None
    payment_problem: str | None = None
    gender_code: str | None = None
    mobile: str | None = None
    email: str | None = None
    created_at: datetime
    updated_at: datetime


class QuotaBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    major_id: UUID
    quota: int = Field(ge=0, le=1000000)


class CampaignBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    org_id: UUID | None = None
    academic_year_id: UUID
    campaign_name: Name
    start_date: date
    end_date: date
    status_code: str = Field(default="draft", max_length=64)
    introduction: str | None = Field(default=None, max_length=20000)
    quotas: list[QuotaBody] = Field(min_length=1, max_length=200)
    expected_updated_at: datetime | None = None

    @field_validator("expected_updated_at", mode="before")
    @classmethod
    def timezone(cls, value):
        return parse_datetime_input(value) if value is not None else None

    @model_validator(mode="after")
    def valid_plan(self):
        if self.end_date < self.start_date:
            raise ValueError("结束日期不能早于开始日期")
        if len({q.major_id for q in self.quotas}) != len(self.quotas):
            raise ValueError("同一个专业只能设置一条招生名额")
        if self.status_code not in {"draft", "active", "closed"}:
            raise ValueError("招生计划状态必须是草稿、开放或关闭")
        return self


class CampaignQuery(PageParams):
    org_id: UUID | None = None
    academic_year_id: UUID | None = None
    status_code: str | None = Field(default=None, max_length=64)
