"""表模型（edu_adm_campaign、edu_adm_campaign_quota、edu_adm_lead、edu_adm_follow_up、edu_adm_application、edu_adm_offer）。

初始版本由 docs/foundation-platform/data-dictionary/tools/gen_models.py 按数据字典生成，之后以本文件为准维护。
"""

from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, Index, Numeric, Text, text
from sqlmodel import Field, SQLModel

from app.framework.db.models import (
    audit_user_field,
    bool_field,
    created_at_field,
    deleted_at_field,
    flex_form_field,
    id_field,
    org_field,
    updated_at_field,
)


def _restrict_reference(field):
    """沿用标准字段工厂，并显式禁止删除招生身份所引用的组织/审计用户。"""
    return Field(field.default, foreign_key=field.foreign_key, ondelete="RESTRICT",
                 index=field.index, sa_column_kwargs=field.sa_column_kwargs)


class AdmTeacher(SQLModel, table=True):
    """招生人员身份；不要求具有教学教师或登录账号身份。"""

    __tablename__ = "edu_adm_teacher"
    __table_args__ = (
        Index("uk_edu_adm_teacher_teacher_no", "teacher_no", unique=True, postgresql_where=text("deleted_at is null")),
        Index("uk_edu_adm_teacher_org_id_party_id", "org_id", "party_id", unique=True, postgresql_where=text("deleted_at is null")),
        {"comment": "招生老师：一行为一个人在一个学校或校区的招生身份；姓名与联系方式复用人员主数据。"},
    )

    id: UUID = id_field()
    org_id: UUID = _restrict_reference(org_field(index=False))
    party_id: UUID = Field(foreign_key="md_person.party_id", ondelete="RESTRICT", index=True, sa_column_kwargs={"comment": "人员；引用 md_person.party_id"})
    teacher_no: str = Field(max_length=64, nullable=False, sa_column_kwargs={"comment": "招生老师编号；租户内有效记录唯一"})
    responsible_area: str | None = Field(default=None, max_length=255, sa_column_kwargs={"comment": "负责区域；人工填写的招生地域说明，可包含多个地区；默认不开放 AI"})
    employment_type_code: str = Field(max_length=64, nullable=False, sa_column_kwargs={"comment": "任职类型；字典 hr_employee_type；regular 全职、part_time 兼职；不代表已建立员工档案"})
    is_active: bool = bool_field("是否在职；离职后保留历史招生身份", default=True)
    created_at: datetime = created_at_field()
    created_by: UUID | None = _restrict_reference(audit_user_field("创建人"))
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = _restrict_reference(audit_user_field("修改人"))
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = _restrict_reference(audit_user_field("删除人；仅删除招生身份，不删除人员主数据"))
    flex_form: dict[str, Any] = flex_form_field()


class AdmCampaign(SQLModel, table=True):
    """招生计划：一行为一个学年的招生。"""

    __tablename__ = "edu_adm_campaign"
    __table_args__ = (
        Index("uk_edu_adm_campaign_org_id_academic_year_id", "org_id", "academic_year_id", unique=True, postgresql_where=text("deleted_at is null")),
        CheckConstraint("end_date >= start_date", name="date_order"),
        {'comment': '招生计划：一行为一个学年的招生。'},
    )

    id: UUID = id_field()
    org_id: UUID = _restrict_reference(org_field(index=False))
    academic_year_id: UUID = Field(foreign_key="edu_academic_year.id", ondelete="RESTRICT", index=True, nullable=False, sa_column_kwargs={'comment': '学年'})
    campaign_name: str = Field(max_length=128, nullable=False, sa_column_kwargs={'comment': '计划名称'})
    introduction: str | None = Field(default=None, sa_type=Text, sa_column_kwargs={"comment": "招生简章简介；纯文本；默认不开放 AI"})
    start_date: date = Field(nullable=False, sa_column_kwargs={'comment': '开始日期'})
    end_date: date = Field(nullable=False, sa_column_kwargs={'comment': '结束日期'})
    status_code: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '状态；字典 adm_campaign_status'})
    created_at: datetime = created_at_field()
    created_by: UUID | None = _restrict_reference(audit_user_field('创建人；系统任务创建时为空'))
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = _restrict_reference(audit_user_field('修改人'))
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = _restrict_reference(audit_user_field('删除人；与删除时间同时出现'))
    flex_form: dict[str, Any] = flex_form_field('扩展字段；租户自定义字段，结构见动态表单定义；默认 {}')


class AdmCampaignQuota(SQLModel, table=True):
    """招生名额：一行为计划中一个专业的名额。"""

    __tablename__ = "edu_adm_campaign_quota"
    __table_args__ = (
        Index("uk_edu_adm_campaign_quota_campaign_id_major_id", "campaign_id", "major_id", unique=True),
        CheckConstraint("quota >= 0", name="quota_nonnegative"),
        {'comment': '招生名额：一行为计划中一个专业的名额。'},
    )

    id: UUID = id_field()
    org_id: UUID = _restrict_reference(org_field(index=False))
    campaign_id: UUID = Field(foreign_key="edu_adm_campaign.id", ondelete="RESTRICT", nullable=False, sa_column_kwargs={'comment': '招生计划'})
    major_id: UUID = Field(foreign_key="edu_major.id", ondelete="RESTRICT", index=True, nullable=False, sa_column_kwargs={'comment': '专业'})
    study_mode_code: str | None = Field(default=None, max_length=64, nullable=True, sa_column_kwargs={'comment': '学习形式；字典 edu_study_mode'})
    quota: int = Field(nullable=False, sa_column_kwargs={'comment': '名额'})
    created_at: datetime = created_at_field()
    created_by: UUID | None = _restrict_reference(audit_user_field('创建人；系统任务创建时为空'))
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = _restrict_reference(audit_user_field('修改人'))
    flex_form: dict[str, Any] = flex_form_field('扩展字段；租户自定义字段，结构见动态表单定义；默认 {}')


class AdmLead(SQLModel, table=True):
    """招生线索：一行为一个潜在生源。"""

    __tablename__ = "edu_adm_lead"
    __table_args__ = (
        Index("uk_edu_adm_lead_lead_no", "lead_no", unique=True, postgresql_where=text("deleted_at is null")),
        Index("uk_edu_adm_lead_campaign_id_contact_phone_hash", "campaign_id", "contact_phone_hash", unique=True, postgresql_where=text("deleted_at is null")),
        {'comment': '招生线索：一行为一个潜在生源。潜在生源多为未成年人：联系电话加密存储，按哈希去重。'},
    )

    id: UUID = id_field()
    org_id: UUID = org_field()
    lead_no: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '线索编号'})
    campaign_id: UUID = Field(foreign_key="edu_adm_campaign.id", nullable=False, sa_column_kwargs={'comment': '招生计划'})
    party_id: UUID | None = Field(default=None, foreign_key="md_person.party_id", index=True, nullable=True, sa_column_kwargs={'comment': '人员；建档后关联'})
    display_name: str = Field(max_length=128, nullable=False, sa_column_kwargs={'comment': '姓名；敏感：个人'})
    contact_phone_encrypted: str | None = Field(default=None, sa_type=Text, nullable=True, sa_column_kwargs={'comment': '联系电话（密文）；敏感：机密'})
    contact_phone_hash: str | None = Field(default=None, max_length=128, nullable=True, sa_column_kwargs={'comment': '联系电话哈希；同一计划内去重'})
    source_school_id: UUID | None = Field(default=None, foreign_key="md_organization.party_id", index=True, nullable=True, sa_column_kwargs={'comment': '生源学校'})
    channel_code: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '招生渠道；字典 adm_channel'})
    intended_major_id: UUID | None = Field(default=None, foreign_key="edu_major.id", index=True, nullable=True, sa_column_kwargs={'comment': '意向专业'})
    advisor_user_id: UUID | None = Field(default=None, foreign_key="sys_user.id", index=True, nullable=True, sa_column_kwargs={'comment': '招生顾问'})
    status_code: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '线索状态；字典 adm_lead_status'})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field('创建人；系统任务创建时为空')
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field('修改人')
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field('删除人；与删除时间同时出现')
    flex_form: dict[str, Any] = flex_form_field('扩展字段；租户自定义字段，结构见动态表单定义；默认 {}')


class AdmFollowUp(SQLModel, table=True):
    """跟进记录：一行为对线索的一次跟进。"""

    __tablename__ = "edu_adm_follow_up"
    __table_args__ = (
        {'comment': '跟进记录：一行为对线索的一次跟进。'},
    )

    id: UUID = id_field()
    org_id: UUID = org_field()
    lead_id: UUID = Field(foreign_key="edu_adm_lead.id", index=True, nullable=False, sa_column_kwargs={'comment': '线索'})
    follow_up_type_code: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '跟进方式；字典 adm_follow_up_type'})
    followed_at: datetime = Field(sa_type=DateTime(timezone=True), nullable=False, sa_column_kwargs={'comment': '跟进时间'})
    followed_by: UUID = Field(foreign_key="sys_user.id", index=True, nullable=False, sa_column_kwargs={'comment': '跟进人'})
    content: str | None = Field(default=None, sa_type=Text, nullable=True, sa_column_kwargs={'comment': '跟进内容；敏感：个人'})
    next_follow_up_date: date | None = Field(default=None, nullable=True, sa_column_kwargs={'comment': '下次跟进日期'})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field('创建人；系统任务创建时为空')
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field('修改人')
    flex_form: dict[str, Any] = flex_form_field('扩展字段；租户自定义字段，结构见动态表单定义；默认 {}')


class AdmApplication(SQLModel, table=True):
    """报名：一行为一次报名。"""

    __tablename__ = "edu_adm_application"
    __table_args__ = (
        Index("uk_edu_adm_application_application_no", "application_no", unique=True),
        Index("idx_edu_adm_application_teacher_id_paid_on", "teacher_id", "paid_on"),
        Index("idx_edu_adm_application_teacher_id_applied_at", "teacher_id", "applied_at"),
        CheckConstraint("requested_tuition_reduction >= 0", name="requested_reduction_nonnegative"),
        {'comment': '报名：一行为一次报名。'},
    )

    id: UUID = id_field()
    org_id: UUID = _restrict_reference(org_field())
    application_no: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '报名编号'})
    lead_id: UUID | None = Field(default=None, foreign_key="edu_adm_lead.id", ondelete="RESTRICT", index=True, nullable=True, sa_column_kwargs={'comment': '来源线索；直接登记时为空'})
    campaign_id: UUID = Field(foreign_key="edu_adm_campaign.id", ondelete="RESTRICT", index=True, nullable=False, sa_column_kwargs={'comment': '招生计划；每次申请必须关联计划并校验专业名额'})
    party_id: UUID = Field(foreign_key="md_person.party_id", ondelete="RESTRICT", index=True, sa_column_kwargs={"comment": "申请人；引用 md_person.party_id；不代表已入学"})
    guardian_name: str | None = Field(default=None, max_length=128, sa_column_kwargs={"comment": "拟入学学生家长姓名；入学时用于建立监护人；敏感：个人"})
    guardian_mobile: str | None = Field(default=None, max_length=32, sa_column_kwargs={"comment": "拟入学学生家长手机号；入学时用于开通或关联家长账号；敏感：个人"})
    recruitment_source: str | None = Field(default=None, max_length=255, sa_column_kwargs={"comment": "招生来源；自定义文本，可空，不使用固定字典；可能包含个人信息"})
    teacher_id: UUID | None = Field(default=None, foreign_key="edu_adm_teacher.id", ondelete="RESTRICT", nullable=True, sa_column_kwargs={"comment": "招生老师；引用 edu_adm_teacher.id；与申请所属组织一致"})
    term_id: UUID | None = Field(default=None, foreign_key="edu_term.id", ondelete="RESTRICT", index=True, nullable=True, sa_column_kwargs={"comment": "意向入学学期；引用 edu_term.id"})
    cohort: int = Field(nullable=False, sa_column_kwargs={"comment": "届（入学年份）；与班级/学籍 cohort 对齐，如 2026"})
    residence_type_code: str | None = Field(default=None, max_length=64, sa_column_kwargs={"comment": "意向住宿类型；字典 edu_adm_residence_type"})
    category_code: str | None = Field(default=None, max_length=64, sa_column_kwargs={"comment": "招生类别；字典 edu_adm_category"})
    is_payment_confirmed: bool = bool_field("历史AR缴费登记；当前准入以招生年度收费登记实时核验，本列不作为依据", default=False)
    paid_on: date | None = Field(default=None, nullable=True, sa_column_kwargs={"comment": "历史AR缴费日期；当前收款日期保存在招生年度收付明细，本列不作为准入依据"})
    tuition_bill_id: UUID | None = Field(default=None, foreign_key="ar_bill.id", ondelete="RESTRICT", index=True, nullable=True, sa_column_kwargs={"comment": "历史入学AR学费单；引用ar_bill.id；当前新申请不生成"})
    requested_tuition_reduction: Decimal = Field(default=Decimal("0.00"), sa_type=Numeric(18, 2), nullable=False, sa_column_kwargs={"server_default": text("0"), "comment": "申请学费减免说明；元；须在招生核算核定登记后参与当前缴清校验；兼容旧月度佣金规则"})
    major_id: UUID = Field(foreign_key="edu_major.id", ondelete="RESTRICT", index=True, nullable=False, sa_column_kwargs={'comment': '报名专业；引用 edu_major.id'})
    applied_at: datetime = Field(sa_type=DateTime(timezone=True), nullable=False, sa_column_kwargs={'comment': '报名时间'})
    status_code: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '状态；字典 adm_application_status'})
    created_at: datetime = created_at_field()
    created_by: UUID | None = _restrict_reference(audit_user_field('创建人；系统任务创建时为空'))
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = _restrict_reference(audit_user_field('修改人'))
    flex_form: dict[str, Any] = flex_form_field('扩展字段；租户自定义字段，结构见动态表单定义；默认 {}')


class AdmOffer(SQLModel, table=True):
    """录取：一行为一次录取决定。"""

    __tablename__ = "edu_adm_offer"
    __table_args__ = (
        Index("uk_edu_adm_offer_offer_no", "offer_no", unique=True),
        {'comment': '录取：一行为一次录取决定。报到时生成学生在校身份与学籍。'},
    )

    id: UUID = id_field()
    org_id: UUID = org_field()
    offer_no: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '录取编号'})
    application_id: UUID = Field(foreign_key="edu_adm_application.id", index=True, nullable=False, sa_column_kwargs={'comment': '报名'})
    major_id: UUID = Field(foreign_key="edu_major.id", index=True, nullable=False, sa_column_kwargs={'comment': '录取专业'})
    offered_at: datetime = Field(sa_type=DateTime(timezone=True), nullable=False, sa_column_kwargs={'comment': '录取时间'})
    offer_status_code: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '录取状态；字典 adm_offer_status'})
    student_id: UUID | None = Field(default=None, foreign_key="edu_student.id", index=True, nullable=True, sa_column_kwargs={'comment': '报到后的学生'})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field('创建人；系统任务创建时为空')
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field('修改人')
    flex_form: dict[str, Any] = flex_form_field('扩展字段；租户自定义字段，结构见动态表单定义；默认 {}')
