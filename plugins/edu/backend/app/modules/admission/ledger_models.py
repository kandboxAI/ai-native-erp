"""招生学生年度核算主表；直接维护累计金额，与财务收款、旧月度快照独立。"""
from decimal import Decimal
from uuid import UUID
from sqlalchemy import CheckConstraint, Index
from sqlmodel import Field
from .activity_models import AdmissionRecord, money


class AdmStudentLedger(AdmissionRecord, table=True):
    __tablename__ = "edu_adm_student_ledger"
    __table_args__ = (
        Index("uk_edu_adm_student_ledger_org_id_party_id_academic_year_id", "org_id", "party_id", "academic_year_id", unique=True),
        CheckConstraint("tuition_due_amount >= 0 AND tuition_standard_amount >= 0 AND voucher_amount >= 0 AND policy_waiver_amount >= 0 AND teacher_offset_amount >= 0 AND recruitment_base_amount >= 0 AND recruitment_deduction_amount >= 0 AND teacher_fee_deduction_amount >= 0 AND homeroom_fee_amount >= 0", name="amount_range"),
        CheckConstraint("tuition_paid_amount >= 0 AND uniform_paid_amount >= 0", name="recorded_amount_range"),
        {"comment": "招生年度台账：一行为一名报名人员或学生一学年的独立招生核算；入学准入按本台账登记核验，不连接财务。"},
    )
    party_id: UUID = Field(foreign_key="md_person.party_id", ondelete="RESTRICT", nullable=False, sa_column_kwargs={"comment": "人员；引用md_person.party_id；报名到入学沿用同一人员"})
    student_id: UUID | None = Field(default=None, foreign_key="edu_student.id", ondelete="RESTRICT", index=True, sa_column_kwargs={"comment": "入学后的学生身份；未入学可空；引用edu_student.id"})
    application_id: UUID | None = Field(default=None, foreign_key="edu_adm_application.id", ondelete="RESTRICT", index=True, sa_column_kwargs={"comment": "首次建账的招生申请；往届生可空；引用edu_adm_application.id"})
    academic_year_id: UUID = Field(foreign_key="edu_academic_year.id", ondelete="RESTRICT", nullable=False, index=True, sa_column_kwargs={"comment": "收费学年；引用edu_academic_year.id"})
    teacher_id: UUID | None = Field(default=None, foreign_key="edu_adm_teacher.id", ondelete="RESTRICT", index=True, sa_column_kwargs={"comment": "本学年归属招生老师；引用edu_adm_teacher.id"})
    class_id: UUID | None = Field(default=None, foreign_key="edu_class.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "登记时班级；引用edu_class.id"})
    student_name_snapshot: str = Field(max_length=128, sa_column_kwargs={"comment": "首次登记时学生姓名快照；敏感：个人"})
    student_no_snapshot: str = Field(max_length=64, sa_column_kwargs={"comment": "首次登记时学号或报名编号快照"})
    class_name_snapshot: str | None = Field(default=None, max_length=128, sa_column_kwargs={"comment": "登记时班级名称快照"})
    major_name_snapshot: str | None = Field(default=None, max_length=128, sa_column_kwargs={"comment": "登记时专业名称快照"})
    billing_cycle_code: str = Field(default="term", max_length=16, sa_column_kwargs={"comment": "计费周期；字典edu_adm_billing_cycle；招生本学年计费周期登记"})
    tuition_standard_amount: Decimal = money("登记的学费标准；元；招生独立登记", Decimal(0))
    voucher_amount: Decimal = money("奖券抵扣登记金额；元；参与招生应收学费抵扣", Decimal(0))
    policy_waiver_amount: Decimal = money("学校政策减免登记金额；元；参与招生应收学费抵扣", Decimal(0))
    teacher_offset_amount: Decimal = money("招生老师抵费登记金额；元；参与招生应收学费抵扣", Decimal(0))
    tuition_due_amount: Decimal = money("本学年应收学费；元；保存时按学费标准乘计费期数回写，按期为1、按年为2", Decimal(0))
    tuition_paid_amount: Decimal = money("已收学费金额；元；直接编辑本学年累计值", Decimal(0))
    uniform_paid_amount: Decimal = money("已收校服款；元；直接编辑本学年累计值", Decimal(0))
    recruitment_paid_amount: Decimal = money("支付招生老师费用；元；保存时按招生老师费用减招生老师抵扣费用回写，可为负", Decimal(0))
    recruitment_base_amount: Decimal = money("招生老师费用基数；元；人工填写，常见约8500，系统不预填", Decimal(0))
    recruitment_fee_amount: Decimal = money("总费用；元；保存时按招生老师费用加班主任补贴加招生老师再抵扣费用回写", Decimal(0))
    recruitment_deduction_amount: Decimal = money("学校政策招生老师需减去费用；元；需支付实际总费用为总费用减本项", Decimal(0))
    homeroom_fee_amount: Decimal = money("本学年核定班主任补贴；元", Decimal(0))
    teacher_fee_deduction_amount: Decimal = money("招生老师再抵扣费用；元；计入总费用，不并入招生老师抵扣费用", Decimal(0))
    remark: str | None = Field(default=None, max_length=2000, sa_column_kwargs={"comment": "核算备注；敏感：个人；不进入AI"})
    version_no: int = Field(default=1, nullable=False, sa_column_kwargs={"comment": "年度核算并发版本"})
