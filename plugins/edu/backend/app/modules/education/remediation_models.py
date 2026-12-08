"""补考/重修结果只追加，原成绩及每次处理依据独立保留。"""
from datetime import date, datetime
from decimal import Decimal
from uuid import UUID
from sqlalchemy import Numeric, Index, CheckConstraint, Text
from sqlmodel import SQLModel, Field
from app.framework.db.models import (id_field, org_field, audit_user_field, created_at_field,
    flex_form_field, bool_field)


class EduExamRemediationAttempt(SQLModel, table=True):
    """一行为原成绩的一次补考、重修录分或结果更正，历史不覆盖。"""
    __tablename__ = 'edu_exam_remediation_attempt'
    __table_args__ = (
        Index('uk_edu_exam_remediation_attempt_score_id_attempt_no', 'score_id', 'attempt_no', unique=True),
        CheckConstraint('attempt_no > 0', name='positive_no'),
        CheckConstraint('score_value IS NULL OR (score_value >= 0 AND score_value <= full_score_snapshot)',
                        name='score_range'),
        CheckConstraint('full_score_snapshot > 0', name='positive_full_score'),
        CheckConstraint('(is_absent AND score_value IS NULL) OR (NOT is_absent AND score_value IS NOT NULL)',
                        name='absence_score'),
        {'comment': '补考重修结果：一行为原成绩的一次补考、重修录分或更正；只追加保留各次结果与当时规则，不覆盖原考试成绩。'},
    )
    id: UUID = id_field()
    org_id: UUID = org_field(ondelete='RESTRICT')
    score_id: UUID = Field(foreign_key='edu_exam_score.id', ondelete='RESTRICT', nullable=False,
        sa_column_kwargs={'comment':'原考试成绩；每次补考重修始终引用原成绩'})
    attempt_no: int = Field(nullable=False, sa_column_kwargs={'comment':'该原成绩的处理序号；从1递增，含追加更正'})
    kind_key: str = Field(max_length=32, nullable=False,
        sa_column_kwargs={'comment':'稳定处理类型标识；makeup补考、retake重修，不是租户字典'})
    attempt_date: date = Field(nullable=False, sa_column_kwargs={'comment':'补考或重修结果所属日期；按此日有效等级规则评定'})
    score_value: Decimal | None = Field(default=None, sa_type=Numeric(18,2),
        sa_column_kwargs={'comment':'本次得分；缺考为空，单位分'})
    is_absent: bool = bool_field('本次是否缺考；缺考没有分数', default=False)
    full_score_snapshot: Decimal = Field(sa_type=Numeric(18,2), nullable=False,
        sa_column_kwargs={'comment':'录入当时原成绩单满分快照；单位分'})
    level_code_snapshot: str | None = Field(default=None, max_length=64,
        sa_column_kwargs={'comment':'本次按当日规则评定的等级快照；字典 edu_score_level；缺考为空'})
    rule_id: UUID | None = Field(default=None, foreign_key='edu_exam_score_level_rule.id', ondelete='RESTRICT',
        sa_column_kwargs={'comment':'本次匹配的有效等级规则；缺考为空，原规则软删后快照仍保留'})
    rule_min_score_snapshot: Decimal | None = Field(default=None, sa_type=Numeric(18,2),
        sa_column_kwargs={'comment':'当时等级下限快照；百分制，缺考为空'})
    rule_max_score_snapshot: Decimal | None = Field(default=None, sa_type=Numeric(18,2),
        sa_column_kwargs={'comment':'当时等级上限快照；百分制，缺考为空'})
    source_score_value_snapshot: Decimal | None = Field(default=None, sa_type=Numeric(18,2),
        sa_column_kwargs={'comment':'录分时原考试分数快照；不覆盖原值，单位分'})
    source_level_code_snapshot: str | None = Field(default=None, max_length=64,
        sa_column_kwargs={'comment':'录分时原考试等级快照；字典 edu_score_level'})
    is_source_absent_snapshot: bool = bool_field('录分时原考试是否缺考快照', default=False)
    remark: str | None = Field(default=None, sa_type=Text, sa_column_kwargs={'comment':'本次处理说明；自由文本，不默认开放AI'})
    actor_name_snapshot: str | None = Field(default=None, max_length=128,
        sa_column_kwargs={'comment':'操作人当时显示名快照；原操作人见created_by；个人信息'})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field('本次录入人；租户sys_user', ondelete='RESTRICT')
    flex_form: dict = flex_form_field()
