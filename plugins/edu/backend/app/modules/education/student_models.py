"""学生基础档案：保险与体检记录。"""
from datetime import date, datetime
from uuid import UUID
from typing import Any
from sqlalchemy import Index, CheckConstraint, text
from sqlmodel import SQLModel, Field
from app.framework.db.models import id_field, org_field, created_at_field, updated_at_field, deleted_at_field, audit_user_field, flex_form_field

class StudentRecord(SQLModel):
    id: UUID = id_field()
    org_id: UUID = org_field()
    student_id: UUID = Field(foreign_key="edu_student.id", index=True, sa_column_kwargs={'comment': '学生；引用 edu_student.id'})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field('创建人')
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field('修改人')
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field('删除人')
    flex_form: dict[str, Any] = flex_form_field()

class EduStudentInsurance(StudentRecord, table=True):
    """每名学生每个自然年度一条保险登记，保留历年记录。"""
    __tablename__ = "edu_stu_insurance"
    __table_args__ = (Index("uk_edu_stu_insurance_student_year", "student_id", "insurance_year", unique=True, postgresql_where=text("deleted_at is null")),{'comment': '学生年度保险登记：一行为一名学生一个年度的保险登记。'})
    insurance_year: int = Field(ge=2000, le=2200, sa_column_kwargs={"comment": '保险年度'})
    insurance_student: bool = Field(default=False, sa_column_kwargs={'comment': '学生意外险办理标记；敏感：个人信息'})
    insurance_family: bool = Field(default=False, sa_column_kwargs={'comment': '家庭相关保险办理标记；敏感：个人信息'})
    insurance_campus: bool = Field(default=False, sa_column_kwargs={'comment': '校园保险办理标记；敏感：个人信息'})
    insurance_remark: str | None = Field(default=None, max_length=500, sa_column_kwargs={"comment": '保险备注；敏感：个人信息'})

class EduStudentPhysicalExam(StudentRecord, table=True):
    __tablename__ = "edu_stu_physical_exam"
    can_use_in_portrait: bool = Field(default=True, nullable=False, sa_column_kwargs={"server_default": "true", "comment": "是否纳入学生画像展示和AI生成；独立于家长发布，默认纳入"})
    __table_args__ = (CheckConstraint("height_cm IS NULL OR height_cm > 0", name="height_positive"), CheckConstraint("weight_kg IS NULL OR weight_kg > 0", name="weight_positive"),{'comment': '学生体检：一行为一次学生体检及健康结果；敏感：健康信息。'})
    exam_date: date = Field(sa_column_kwargs={'comment': '体检日期；敏感：健康信息'})
    exam_no: str | None = Field(default=None, max_length=64, sa_column_kwargs={"comment": '体检编号；敏感：健康信息'})
    hospital_name: str | None = Field(default=None, max_length=128, sa_column_kwargs={"comment": '体检机构名称；敏感：健康信息'})
    conclusion: str = Field(default="合格", max_length=32, sa_column_kwargs={"comment": '体检结论；敏感：健康信息'})
    height_cm: float | None = Field(default=None, sa_column_kwargs={'comment': '身高，单位：厘米；敏感：健康信息'})
    weight_kg: float | None = Field(default=None, sa_column_kwargs={'comment': '体重，单位：千克；敏感：健康信息'})
    bmi: float | None = Field(default=None, sa_column_kwargs={'comment': '身体质量指数，单位：千克每平方米；敏感：健康信息'})
    blood_pressure_systolic: int | None = Field(default=None, sa_column_kwargs={'comment': '收缩压，单位：mmHg；敏感：健康信息'})
    blood_pressure_diastolic: int | None = Field(default=None, sa_column_kwargs={'comment': '舒张压，单位：mmHg；敏感：健康信息'})
    pulse: int | None = Field(default=None, sa_column_kwargs={'comment': '脉搏，单位：次每分钟；敏感：健康信息'})
    left_vision: str | None = Field(default=None, max_length=1000, sa_column_kwargs={"comment": '左眼裸眼视力；敏感：健康信息'})
    right_vision: str | None = Field(default=None, max_length=1000, sa_column_kwargs={"comment": '右眼裸眼视力；敏感：健康信息'})
    left_corrected_vision: str | None = Field(default=None, max_length=1000, sa_column_kwargs={"comment": '左眼矫正视力；敏感：健康信息'})
    right_corrected_vision: str | None = Field(default=None, max_length=1000, sa_column_kwargs={"comment": '右眼矫正视力；敏感：健康信息'})
    color_vision: str | None = Field(default=None, max_length=1000, sa_column_kwargs={"comment": '色觉检查结果；敏感：健康信息'})
    hearing_left: str | None = Field(default=None, max_length=1000, sa_column_kwargs={"comment": '左耳听力检查结果；敏感：健康信息'})
    hearing_right: str | None = Field(default=None, max_length=1000, sa_column_kwargs={"comment": '右耳听力检查结果；敏感：健康信息'})
    dental: str | None = Field(default=None, max_length=1000, sa_column_kwargs={"comment": '口腔检查结果；敏感：健康信息'})
    internal_medicine: str | None = Field(default=None, max_length=1000, sa_column_kwargs={"comment": '内科检查结果；敏感：健康信息'})
    surgery: str | None = Field(default=None, max_length=1000, sa_column_kwargs={"comment": '外科检查结果；敏感：健康信息'})
    chest_xray: str | None = Field(default=None, max_length=1000, sa_column_kwargs={"comment": '胸部影像检查结果；敏感：健康信息'})
    liver_function: str | None = Field(default=None, max_length=1000, sa_column_kwargs={"comment": '肝功能检查结果；敏感：健康信息'})
    other_findings: str | None = Field(default=None, max_length=1000, sa_column_kwargs={"comment": '其他体检发现；敏感：健康信息'})
    doctor_advice: str | None = Field(default=None, max_length=1000, sa_column_kwargs={"comment": '医嘱；敏感：健康信息'})
