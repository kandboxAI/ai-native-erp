from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field, model_validator

Money = Annotated[Decimal, Field(ge=0, le=100000000, max_digits=18, decimal_places=2)]

class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

class LedgerQuery(Input):
    academic_year_id: UUID
    teacher_id: UUID | None = None
    class_id: UUID | None = None
    keyword: str = Field(default="", max_length=128)
    student_status_code: str | None = Field(default=None, max_length=64)
    owing_only: bool = False
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=20, ge=1, le=100)

class LedgerSave(Input):
    academic_year_id: UUID
    student_id: UUID | None = None
    party_id: UUID | None = None
    teacher_id: UUID | None = None
    expected_version: int = Field(ge=0)
    billing_cycle_code: Literal["term", "year"] = "term"
    tuition_standard_amount: Money = Decimal(0)
    voucher_amount: Money = Decimal(0)
    policy_waiver_amount: Money = Decimal(0)
    teacher_offset_amount: Money = Decimal(0)
    tuition_paid_amount: Money = Decimal(0)
    uniform_paid_amount: Money = Decimal(0)
    recruitment_base_amount: Money = Decimal(0)
    recruitment_deduction_amount: Money = Decimal(0)
    homeroom_fee_amount: Money = Decimal(0)
    teacher_fee_deduction_amount: Money = Decimal(0)
    remark: str | None = Field(default=None, max_length=2000)

    @model_validator(mode="after")
    def identity(self):
        if self.student_id is None and self.party_id is None:
            raise ValueError("请选择报名人员或学生")
        return self
