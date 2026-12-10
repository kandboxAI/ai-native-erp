"""招生工作记录与核算快照；附件复用 file_attachment。"""
from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, Index, Numeric, Text, text
from sqlmodel import Field, SQLModel
from app.framework.db.models import audit_user_field, bool_field, created_at_field, deleted_at_field, flex_form_field, id_field, org_field, updated_at_field
from .models import _restrict_reference


class AdmissionRecord(SQLModel):
    id: UUID = id_field()
    org_id: UUID = _restrict_reference(org_field(index=False))
    created_at: datetime = created_at_field()
    created_by: UUID | None = _restrict_reference(audit_user_field("创建人"))
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = _restrict_reference(audit_user_field("修改人"))
    flex_form: dict[str, Any] = flex_form_field()


class AdmWorkLog(AdmissionRecord, table=True):
    __tablename__ = "edu_adm_work_log"
    __table_args__ = (
        Index("idx_edu_adm_work_log_teacher_id_punched_at", "teacher_id", "punched_at"),
        {"comment": "招生工作记录：一行为某招生老师的一次工作留痕；照片通过统一附件绑定。"},
    )
    teacher_id: UUID = Field(foreign_key="edu_adm_teacher.id", ondelete="RESTRICT", nullable=False, sa_column_kwargs={"comment": "招生老师；引用 edu_adm_teacher.id"})
    punched_at: datetime = Field(sa_type=DateTime(timezone=True), nullable=False, sa_column_kwargs={"comment": "工作发生时间；带时区"})
    location: str | None = Field(default=None, max_length=255, sa_column_kwargs={"comment": "工作地点；敏感：个人"})
    description: str = Field(sa_type=Text, nullable=False, sa_column_kwargs={"comment": "工作说明；敏感：个人；默认不开放 AI"})
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = _restrict_reference(audit_user_field("删除人"))


def money(comment, default=None):
    return Field(default=default, sa_type=Numeric(18, 2), nullable=False, sa_column_kwargs={"comment": comment}) if default is not None else Field(sa_type=Numeric(18, 2), nullable=False, sa_column_kwargs={"comment": comment})


class AdmSettlement(AdmissionRecord, table=True):
    __tablename__ = "edu_adm_settlement"
    __table_args__ = (
        Index("uk_edu_adm_settlement_teacher_id_period_start", "teacher_id", "period_start", unique=True, postgresql_where=text("deleted_at is null")),
        CheckConstraint("period_end > period_start", name="period_order"),
        CheckConstraint("base_per_student_snapshot >= 0 and reduction_factor_snapshot >= 0 and total_amount >= 0", name="amount_range"),
        {"comment": "招生核算：一行为招生老师一个月的核算快照；不代表发薪或付款。"},
    )
    teacher_id: UUID = Field(foreign_key="edu_adm_teacher.id", ondelete="RESTRICT", nullable=False, sa_column_kwargs={"comment": "招生老师；引用 edu_adm_teacher.id"})
    period_start: date = Field(sa_column_kwargs={"comment": "核算月首日；按招生申请缴费日期归月"})
    period_end: date = Field(sa_column_kwargs={"comment": "下月首日；核算区间左闭右开"})
    base_per_student_snapshot: Decimal = money("每名已登记缴清学生佣金；元；核算时规则快照")
    reduction_factor_snapshot: Decimal = Field(sa_type=Numeric(8, 4), nullable=False, sa_column_kwargs={"comment": "每元申请学费减免扣减的佣金；核算时规则快照"})
    student_count: int = Field(sa_column_kwargs={"comment": "招生人数；核算时快照"})
    paid_count: int = Field(sa_column_kwargs={"comment": "缴费日期落在本月且已缴清的申请数；核算时快照"})
    commission_amount: Decimal = money("系统计算佣金合计；元")
    adjustment_amount: Decimal = money("人工调整额；元；正数增加、负数扣减", Decimal("0"))
    total_amount: Decimal = money("核算金额；佣金加人工调整；元")
    remark: str | None = Field(default=None, sa_type=Text, sa_column_kwargs={"comment": "核算说明；人工调整时必填；敏感：个人"})
    submitted_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), sa_column_kwargs={"comment": "提交财务时间；为空表示尚未提交"})
    submitted_by: UUID | None = _restrict_reference(audit_user_field("提交财务的操作人"))
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = _restrict_reference(audit_user_field("删除人"))


class AdmSettlementLine(AdmissionRecord, table=True):
    __tablename__ = "edu_adm_settlement_line"
    __table_args__ = (
        Index("uk_edu_adm_settlement_line_settlement_id_student_id", "settlement_id", "student_id", unique=True),
        Index("uk_edu_adm_settlement_line_settlement_id_application_id", "settlement_id", "application_id", unique=True, postgresql_where=text("application_id is not null")),
        {"comment": "招生核算明细：一行为某核算单中的一条招生申请及当时的缴费、减免与佣金快照。"},
    )
    settlement_id: UUID = Field(foreign_key="edu_adm_settlement.id", ondelete="CASCADE", nullable=False, sa_column_kwargs={"comment": "核算单；引用 edu_adm_settlement.id"})
    application_id: UUID | None = Field(default=None, foreign_key="edu_adm_application.id", ondelete="RESTRICT", index=True, nullable=True, sa_column_kwargs={"comment": "招生申请；引用 edu_adm_application.id；按缴费日期核算"})
    student_id: UUID | None = Field(default=None, foreign_key="edu_student.id", ondelete="RESTRICT", index=True, nullable=True, sa_column_kwargs={"comment": "学生在校身份；历史核算行使用；新核算可为空"})
    student_no_snapshot: str = Field(max_length=64, sa_column_kwargs={"comment": "核算时报名编号或学号快照"})
    student_name_snapshot: str = Field(max_length=128, sa_column_kwargs={"comment": "核算时申请人或学生姓名快照；敏感：个人"})
    paid_on_snapshot: date | None = Field(default=None, nullable=True, sa_column_kwargs={"comment": "核算时缴费日期快照"})
    has_bill_snapshot: bool = bool_field("核算时申请是否已生成学费单", default=False)
    is_paid_snapshot: bool = bool_field("核算时申请是否已缴清", default=False)
    tuition_reduction_snapshot: Decimal = money("核算时申请学费减免；元")
    commission_amount: Decimal = money("该学生佣金；元；最低为零")
