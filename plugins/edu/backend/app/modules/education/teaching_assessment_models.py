"""教务处录入的月度教学常规考核；与画像指数和薪酬独立。"""

from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import CheckConstraint, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlmodel import Field, SQLModel

from app.framework.db.models import audit_user_field, created_at_field, flex_form_field, id_field, org_field, updated_at_field


def score_field(label: str):
    return Field(max_digits=4, decimal_places=2, nullable=False, sa_column_kwargs={
        "comment": f"{label}；单位分，教务核定；敏感：内部考核信息",
    })


class EduTeachingAssessment(SQLModel, table=True):
    __tablename__ = "edu_eval_teaching_assessment"
    __table_args__ = (
        UniqueConstraint("org_id", "teacher_id", "evaluation_month", name="uk_edu_eval_teaching_assessment_teacher_month"),
        CheckConstraint("EXTRACT(DAY FROM evaluation_month) = 1", name="month_start"),
        CheckConstraint("version_no >= 1", name="positive_version"),
        CheckConstraint(
            "ethics_score BETWEEN 0 AND 5 AND moral_education_score BETWEEN 0 AND 5 "
            "AND attendance_score BETWEEN 0 AND 10 AND planning_score BETWEEN 0 AND 2 "
            "AND preparation_score BETWEEN 0 AND 5 AND classroom_score BETWEEN 0 AND 10 "
            "AND assignment_score BETWEEN 0 AND 5 AND research_score BETWEEN 0 AND 3 "
            "AND feedback_score BETWEEN 0 AND 10 AND total_score = ethics_score + moral_education_score "
            "+ attendance_score + planning_score + preparation_score + classroom_score + assignment_score "
            "+ research_score + feedback_score",
            name="scores",
        ),
        {"comment": "教学常规考核；一行代表一个组织的一位教师在一个自然月的教务核定结果。"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(index=False, ondelete="RESTRICT")
    teacher_id: UUID = Field(foreign_key="edu_teacher.id", ondelete="RESTRICT", index=True, sa_column_kwargs={
        "comment": "受考核教师；引用 edu_teacher.id",
    })
    evaluation_month: date = Field(sa_column_kwargs={"comment": "考核月份；存自然月第一天"})
    rule_key: str = Field(max_length=48, sa_column_kwargs={"comment": "生成建议时使用的教学常规制度版本；程序标识"})
    version_no: int = Field(sa_column_kwargs={"comment": "核定记录并发版本；首次保存为 1"})
    ethics_score: Decimal = score_field("师德师风得分")
    moral_education_score: Decimal = score_field("德育工作得分")
    attendance_score: Decimal = score_field("出勤得分")
    planning_score: Decimal = score_field("教学计划与总结得分")
    preparation_score: Decimal = score_field("备课得分")
    classroom_score: Decimal = score_field("上课实训得分")
    assignment_score: Decimal = score_field("作业批改得分")
    research_score: Decimal = score_field("教研活动得分")
    feedback_score: Decimal = score_field("教学反馈得分")
    total_score: Decimal = score_field("考核总分，满分55")
    evidence_snapshot: dict = Field(sa_type=JSONB, sa_column_kwargs={
        "comment": "核定时填报的师德、德育、计划、教案、作业、教研和反馈依据；结构见 AssessmentEvidence；敏感：内部",
    })
    recommendation_snapshot: dict = Field(sa_type=JSONB, sa_column_kwargs={
        "comment": "核定时的逐项建议及来源统计快照；含 suggestions 和 references；敏感：内部",
    })
    note: str = Field(max_length=1000, sa_column_kwargs={"comment": "教务核分说明；敏感：内部考核信息"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("首次核分人；引用 sys_user.id", ondelete="SET NULL")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("最后核分人；引用 sys_user.id", ondelete="SET NULL")
    flex_form: dict = flex_form_field()
