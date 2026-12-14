from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, Index, UniqueConstraint, text
from sqlmodel import Field, SQLModel

from app.framework.db.models import (
    audit_user_field, created_at_field, deleted_at_field, flex_form_field,
    id_field, org_field, updated_at_field,
)


class PolicyRecord(SQLModel):
    id: UUID = id_field()
    org_id: UUID = org_field(ondelete="RESTRICT")
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人")
    flex_form: dict[str, Any] = flex_form_field()


class EduInsurancePurchaseNotice(PolicyRecord, table=True):
    __tablename__ = "edu_stu_insurance_notice"
    __table_args__ = (
        UniqueConstraint("class_id", "insurance_year", "insurance_type_code", name="uk_edu_stu_insurance_notice_class_year_type"),
        {"comment": "学生保险购买通知；一行为学校发给一个班级的一年度一险种通知"},
    )
    class_id: UUID = Field(foreign_key="edu_class.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "征集班级"})
    insurance_year: int = Field(ge=2000, le=2200, sa_column_kwargs={"comment": "拟购买保险年度"})
    insurance_type_code: str = Field(max_length=20, sa_column_kwargs={"comment": "征集险种；字典 edu_stu_insurance_type"})
    closes_at: datetime = Field(sa_type=DateTime(timezone=True), sa_column_kwargs={"comment": "确认不购买的截止时间；不包含该时刻"})
    purchase_instructions: str = Field(max_length=1000, sa_column_kwargs={"comment": "学校告知的线下投保方式和办理事项"})


class EduInsurancePurchaseNoticeStudent(PolicyRecord, table=True):
    __tablename__ = "edu_stu_insurance_notice_student"
    __table_args__ = (
        UniqueConstraint("notice_id", "student_id", name="uk_edu_stu_insurance_notice_student_link"),
        {"comment": "保险购买通知对象；一行为通知名单中的一名学生及可选的监护人放弃确认"},
    )
    notice_id: UUID = Field(foreign_key="edu_stu_insurance_notice.id", ondelete="RESTRICT",
                            sa_column_kwargs={"comment": "所属保险购买通知"})
    student_id: UUID = Field(foreign_key="edu_student.id", ondelete="RESTRICT", index=True,
                             sa_column_kwargs={"comment": "发布时所在名单的学生"})
    guardian_id: UUID | None = Field(default=None, foreign_key="edu_guardian.id", ondelete="RESTRICT",
                                    sa_column_kwargs={"comment": "提交确认的监护人"})
    guardian_name_snapshot: str | None = Field(default=None, max_length=160,
                                               sa_column_kwargs={"comment": "快照：确认人姓名；敏感：个人信息"})
    statement_snapshot: str | None = Field(default=None, max_length=500, sa_column_kwargs={"comment": "快照：确认时的声明原文"})
    confirmed_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True),
                                          sa_column_kwargs={"comment": "监护人提交确认的时刻；为空时尚未确认"})


class EduInsurancePolicy(PolicyRecord, table=True):
    __tablename__ = "edu_stu_insurance_policy"
    __table_args__ = (
        Index("uk_edu_stu_insurance_policy_org_insurer_no", "org_id", "insurer_name", "policy_no",
              unique=True, postgresql_where=text("deleted_at IS NULL")),
        CheckConstraint("expiry_at >= effective_at", name="period_at"),
        {"comment": "学生保险保单台账；一行为一个组织的一张保单，可关联多种险种和学生"},
    )
    insurer_name: str = Field(max_length=160, sa_column_kwargs={"comment": "保险公司名称"})
    policy_no: str = Field(max_length=100, sa_column_kwargs={"comment": "保险公司签发的保单号"})
    effective_at: datetime = Field(sa_type=DateTime(timezone=True), nullable=False,
                                   sa_column_kwargs={"comment": "保险保障生效时间，精确到分钟"})
    expiry_at: datetime = Field(sa_type=DateTime(timezone=True), nullable=False,
                                sa_column_kwargs={"comment": "保险保障截止时间，精确到分钟"})
    remark: str | None = Field(default=None, max_length=500, sa_column_kwargs={"comment": "保单备注或承保范围"})
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field("删除人")


class EduInsurancePolicyType(PolicyRecord, table=True):
    __tablename__ = "edu_stu_insurance_policy_type"
    __table_args__ = (
        UniqueConstraint("policy_id", "insurance_type_code", name="uk_edu_stu_insurance_policy_type_policy_type"),
        {"comment": "保单承保险种；一行为一张保单的一种险种"},
    )
    policy_id: UUID = Field(foreign_key="edu_stu_insurance_policy.id", ondelete="RESTRICT",
                            sa_column_kwargs={"comment": "所属保单"})
    insurance_type_code: str = Field(max_length=20, sa_column_kwargs={"comment": "保险类型；字典 edu_stu_insurance_type"})


class EduInsurancePolicyEnrollment(PolicyRecord, table=True):
    __tablename__ = "edu_stu_insurance_policy_enrollment"
    __table_args__ = (
        UniqueConstraint("insurance_id", "policy_type_id", name="uk_edu_stu_insurance_policy_enrollment_link"),
        {"comment": "学生参保关联；一行为一条学生年度保险登记关联的一张保单的一种险种"},
    )
    insurance_id: UUID = Field(foreign_key="edu_stu_insurance.id", ondelete="RESTRICT",
                               sa_column_kwargs={"comment": "学生年度保险登记"})
    policy_type_id: UUID = Field(foreign_key="edu_stu_insurance_policy_type.id", ondelete="RESTRICT", index=True,
                                 sa_column_kwargs={"comment": "学生关联的保单险种"})
