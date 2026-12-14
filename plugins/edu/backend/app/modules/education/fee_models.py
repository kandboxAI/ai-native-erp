"""学费（edu_fee_）：L2 应收与计费（ar_）的教育扩展表。

edu_fee_account、edu_fee_standard_scope、edu_fee_bill 都以 L2 表的主键作为主键兼外键，一对一外挂；
L2 的表不知道这些扩展表的存在。设计见 docs/foundation-platform/ar-billing-design.md §6.1。
"""

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import Index, text
from sqlmodel import Field, SQLModel

from app.framework.db.models import (
    audit_user_field,
    created_at_field,
    flex_form_field,
    org_field,
    updated_at_field,
)


class EduFeeAccount(SQLModel, table=True):
    """学生收费账户：一行为一个学生在校身份对应的收费账户。"""

    __tablename__ = "edu_fee_account"
    __table_args__ = (
        Index("uk_edu_fee_account_student_id", "student_id", unique=True),
        {'comment': '学生收费账户：一行为一个学生在校身份对应的收费账户（扩展 ar_account）。一个学生身份一个账户；户号默认取学号，学号变更不改户号。'},
    )

    account_id: UUID = Field(primary_key=True, foreign_key="ar_account.id", nullable=False, sa_column_kwargs={'comment': '收费账户；主键兼外键，引用 ar_account.id'})
    org_id: UUID = org_field()
    student_id: UUID = Field(foreign_key="edu_student.id", nullable=False, sa_column_kwargs={'comment': '学生（在校身份）'})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field('创建人；系统任务创建时为空')
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field('修改人')
    flex_form: dict[str, Any] = flex_form_field()


class EduFeeStandardScope(SQLModel, table=True):
    """收费标准适用范围：一行为一个收费标准在教育中的适用范围。"""

    __tablename__ = "edu_fee_standard_scope"
    __table_args__ = (
        {'comment': '收费标准适用范围：一行为一个收费标准按专业、届、年级、学习形式的适用范围（扩展 ar_fee_standard）。同一适用范围内有效期不重叠，由教育模块校验。'},
    )

    fee_standard_id: UUID = Field(primary_key=True, foreign_key="ar_fee_standard.id", nullable=False, sa_column_kwargs={'comment': '收费标准；主键兼外键，引用 ar_fee_standard.id'})
    org_id: UUID = org_field()
    major_id: UUID | None = Field(default=None, foreign_key="edu_major.id", index=True, nullable=True, sa_column_kwargs={'comment': '适用专业；空表示全部'})
    cohort: int | None = Field(default=None, nullable=True, sa_column_kwargs={'comment': '适用届'})
    grade_level: int | None = Field(default=None, nullable=True, sa_column_kwargs={'comment': '适用年级'})
    study_mode_code: str | None = Field(default=None, max_length=64, nullable=True, sa_column_kwargs={'comment': '适用学习形式；字典 edu_study_mode'})
    priority: int = Field(default=0, sa_column_kwargs={'server_default': text('0'), 'comment': '同一具体程度规则的优先级；较大值优先，同级冲突拒绝发布'})
    treatment_group_id: UUID | None = Field(default=None, foreign_key="edu_fee_treatment_group.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "适用特殊待遇名单；引用 edu_fee_treatment_group；空表示不以待遇名单限定"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field('创建人；系统任务创建时为空')
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field('修改人')
    flex_form: dict[str, Any] = flex_form_field()


class EduFeeBill(SQLModel, table=True):
    """学生账单：一行为一张账单的学生、学期、学年。"""

    __tablename__ = "edu_fee_bill"
    __table_args__ = (
        {'comment': '学生账单：一行为一张账单的教育维度（扩展 ar_bill）。student_id 必须等于账单所属账户在 edu_fee_account 中对应的学生，由教育模块出账时写入。'},
    )

    bill_id: UUID = Field(primary_key=True, foreign_key="ar_bill.id", nullable=False, sa_column_kwargs={'comment': '账单；主键兼外键，引用 ar_bill.id'})
    org_id: UUID = org_field()
    student_id: UUID = Field(foreign_key="edu_student.id", index=True, nullable=False, sa_column_kwargs={'comment': '学生（在校身份）'})
    billing_period_id: UUID | None = Field(default=None, foreign_key="edu_fee_period.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "原财务账单的历史期间关联；可为空，班级收款只读取，不创建或改写"})
    term_id: UUID | None = Field(default=None, foreign_key="edu_term.id", index=True, nullable=True, sa_column_kwargs={'comment': '学期；按学期计费时'})
    academic_year_id: UUID | None = Field(default=None, foreign_key="edu_academic_year.id", index=True, nullable=True, sa_column_kwargs={'comment': '学年；按学年计费时'})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field('创建人；系统任务创建时为空')
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field('修改人')
    flex_form: dict[str, Any] = flex_form_field()


__all__ = ["EduFeeAccount", "EduFeeBill", "EduFeeStandardScope"]

# 独立Excel台账模型：仅注册，不与原AR资金表关联。
from .fee_ledger_models import EduFeeLedgerStudent,EduFeeLedgerBatch,EduFeeLedgerBill,EduFeeLedgerReceipt,EduFeeLedgerAllocation
