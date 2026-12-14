"""学生档案的输入验证。"""
from datetime import date
from typing import Literal
from uuid import UUID
from pydantic import Field
from .schemas import OwnedBase, ItemMixin

class PhysicalExamCreate(OwnedBase):
    can_use_in_portrait: bool | None = None
    student_id: UUID
    exam_date: date
    exam_no: str | None = Field(default=None, max_length=64)
    hospital_name: str | None = Field(default=None, max_length=128)
    conclusion: Literal["合格", "复查", "不合格"] = "合格"
    height_cm: float | None = Field(default=None, gt=0, le=250)
    weight_kg: float | None = Field(default=None, gt=0, le=300)
    blood_pressure_systolic: int | None = Field(default=None, gt=0, le=300)
    blood_pressure_diastolic: int | None = Field(default=None, gt=0, le=200)
    pulse: int | None = Field(default=None, gt=0, le=300)
    left_vision: str | None = Field(default=None, max_length=1000)
    right_vision: str | None = Field(default=None, max_length=1000)
    left_corrected_vision: str | None = Field(default=None, max_length=1000)
    right_corrected_vision: str | None = Field(default=None, max_length=1000)
    color_vision: str | None = Field(default=None, max_length=1000)
    hearing_left: str | None = Field(default=None, max_length=1000)
    hearing_right: str | None = Field(default=None, max_length=1000)
    dental: str | None = Field(default=None, max_length=1000)
    internal_medicine: str | None = Field(default=None, max_length=1000)
    surgery: str | None = Field(default=None, max_length=1000)
    chest_xray: str | None = Field(default=None, max_length=1000)
    liver_function: str | None = Field(default=None, max_length=1000)
    other_findings: str | None = Field(default=None, max_length=1000)
    doctor_advice: str | None = Field(default=None, max_length=1000)
    attachment_ids: list[UUID] = Field(default_factory=list, max_length=3, description="体检附件：先经 /api/files（场景 physical_exam_attachment）直传，提交文件 ID")

class PhysicalExamUpdate(PhysicalExamCreate):
    student_id: UUID | None = None
    exam_date: date | None = None

class PhysicalExamItem(PhysicalExamCreate, ItemMixin):
    bmi: float | None = None
    attachments: list[dict] = Field(default_factory=list)  # file_attachment 附件（含临时签名链接）

class InsuranceCreate(OwnedBase):
    student_id: UUID
    insurance_year: int = Field(ge=2000, le=2200)
    insurance_student: bool = False
    insurance_family: bool = False
    insurance_campus: bool = False
    insurance_remark: str | None = Field(default=None, max_length=500)

class InsuranceUpdate(InsuranceCreate):
    student_id: UUID | None = None
    insurance_year: int | None = Field(default=None, ge=2000, le=2200)

class InsuranceItem(InsuranceCreate, ItemMixin):
    pass
