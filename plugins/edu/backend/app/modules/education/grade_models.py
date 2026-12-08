"""表模型（edu_exam、edu_exam_score_sheet、edu_exam_score、edu_exam_score_level_rule、edu_exam_score_history）。

初始版本由 docs/foundation-platform/data-dictionary/tools/gen_models.py 按数据字典生成，之后以本文件为准维护。
"""

from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import DateTime, Index, Numeric, Text, text
from sqlalchemy.dialects.postgresql import JSONB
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


class EduExam(SQLModel, table=True):
    """考试：一行为一次考试安排。"""

    __tablename__ = "edu_exam"
    __table_args__ = (
        {'comment': '考试：一行为一次考试安排。'},
    )

    id: UUID = id_field()
    org_id: UUID = org_field()
    term_id: UUID = Field(foreign_key="edu_term.id", index=True, nullable=False, sa_column_kwargs={'comment': '学期'})
    exam_type_code: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '考试类型；字典 edu_exam_type'})
    exam_name: str = Field(max_length=128, nullable=False, sa_column_kwargs={'comment': '考试名称'})
    start_date: date | None = Field(default=None, nullable=True, sa_column_kwargs={'comment': '开始日期'})
    end_date: date | None = Field(default=None, nullable=True, sa_column_kwargs={'comment': '结束日期'})
    scope_code: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '考试范围；字典 edu_exam_scope'})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field('创建人；系统任务创建时为空')
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field('修改人')
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field('删除人；与删除时间同时出现')
    flex_form: dict[str, Any] = flex_form_field('扩展字段；租户自定义字段，结构见动态表单定义；默认 {}')


class EduScoreSheet(SQLModel, table=True):
    """成绩登记单：一行为一个开课计划在一次考试中的成绩单。"""

    __tablename__ = "edu_exam_score_sheet"
    __table_args__ = (
        Index("uk_edu_exam_score_sheet_org_id_sheet_no", "org_id", "sheet_no", unique=True),
        Index("uk_edu_exam_score_sheet_offering_id_exam_id", "offering_id", "exam_id", unique=True),
        {'comment': '成绩登记单：一行为一个开课计划在一次考试中的成绩单。学期、班级、课程、教师通过开课计划获得，不在此冗余。'},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(index=False)
    sheet_no: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '成绩单号'})
    offering_id: UUID = Field(foreign_key="edu_sched_course_offering.id", nullable=False, sa_column_kwargs={'comment': '开课计划'})
    exam_id: UUID = Field(foreign_key="edu_exam.id", index=True, nullable=False, sa_column_kwargs={'comment': '考试'})
    teacher_id: UUID | None = Field(default=None, foreign_key="edu_teacher.id", index=True, nullable=True, sa_column_kwargs={'comment': '登记教师'})
    full_score: Decimal = Field(sa_type=Numeric(18, 2), nullable=False, sa_column_kwargs={'comment': '满分'})
    has_own_score_item_config: bool = bool_field(
        "是否使用本成绩单的独立分项配置；独立配置可为空；历史共享配置为否",
    )
    source_code: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '来源；字典 edu_score_sheet_source'})
    status_code: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '状态；字典 edu_score_sheet_status'})
    submitted_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), nullable=True, sa_column_kwargs={'comment': '提交时间'})
    published_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), nullable=True, sa_column_kwargs={'comment': '发布时间'})
    import_batch_id: UUID | None = Field(default=None, nullable=True, sa_column_kwargs={'comment': '导入批次'})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field('创建人；系统任务创建时为空')
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field('修改人')
    flex_form: dict[str, Any] = flex_form_field('扩展字段；租户自定义字段，结构见动态表单定义；默认 {}')


class EduScore(SQLModel, table=True):
    """成绩：一行为一名学生在一张成绩单上的成绩。"""

    __tablename__ = "edu_exam_score"
    can_use_in_portrait: bool = Field(default=True, nullable=False, sa_column_kwargs={"server_default": "true", "comment": "是否纳入学生画像展示和AI生成；独立于家长发布，默认纳入"})
    __table_args__ = (
        Index("uk_edu_exam_score_sheet_id_student_id", "sheet_id", "student_id", unique=True),
        {'comment': '成绩：一行为一名学生在一张成绩单上的成绩。学生按成绩单所属开课计划的班级归属（规则 R-SCORE-06）。'},
    )

    id: UUID = id_field()
    org_id: UUID = org_field()
    sheet_id: UUID = Field(foreign_key="edu_exam_score_sheet.id", nullable=False, sa_column_kwargs={'comment': '成绩单'})
    student_id: UUID = Field(foreign_key="edu_student.id", index=True, nullable=False, sa_column_kwargs={'comment': '学生'})
    score_value: Decimal | None = Field(default=None, sa_type=Numeric(18, 2), nullable=True, sa_column_kwargs={'comment': '分数；缺考时为空'})
    score_level_code: str | None = Field(default=None, max_length=64, nullable=True, sa_column_kwargs={'comment': '等级；字典 edu_score_level；发布时按有效的等级规则计算'})
    is_absent: bool = bool_field('是否缺考', default=False)
    is_makeup: bool = bool_field('是否补考', default=False)
    remark: str | None = Field(default=None, sa_type=Text, nullable=True, sa_column_kwargs={'comment': '备注'})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field('创建人；系统任务创建时为空')
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field('修改人')
    flex_form: dict[str, Any] = flex_form_field('扩展字段；租户自定义字段，结构见动态表单定义；默认 {}')


class EduScoreLevelRule(SQLModel, table=True):
    """成绩等级规则：一行为一个分数段与等级的对应。"""

    __tablename__ = "edu_exam_score_level_rule"
    __table_args__ = (
        {'comment': '成绩等级规则：一行为一个分数段与等级的对应。'},
    )

    id: UUID = id_field()
    org_id: UUID = org_field()
    level_code: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '等级；字典 edu_score_level'})
    level_label: str | None = Field(default=None, max_length=128, nullable=True, sa_column_kwargs={'comment': '等级显示名'})
    min_score: Decimal = Field(sa_type=Numeric(18, 2), nullable=False, sa_column_kwargs={'comment': '最低分'})
    max_score: Decimal = Field(sa_type=Numeric(18, 2), nullable=False, sa_column_kwargs={'comment': '最高分'})
    valid_from: date = Field(nullable=False, sa_column_kwargs={'comment': '生效日期'})
    valid_to: date | None = Field(default=None, nullable=True, sa_column_kwargs={'comment': '失效日期'})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field('创建人；系统任务创建时为空')
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field('修改人')
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field('删除人；与删除时间同时出现')
    flex_form: dict[str, Any] = flex_form_field('扩展字段；租户自定义字段，结构见动态表单定义；默认 {}')


class EduScoreItemConfig(SQLModel, table=True):
    """一行是某张成绩单的分项；无成绩单 ID 的旧行供历史成绩单兼容读取。"""

    __tablename__ = "edu_score_item_config"
    __table_args__ = (
        Index("uk_edu_score_item_config_legacy_offering_item", "offering_id", "item_code", unique=True,
              postgresql_where=text("sheet_id IS NULL AND deleted_at IS NULL")),
        Index("uk_edu_score_item_config_sheet_item", "sheet_id", "item_code", unique=True,
              postgresql_where=text("sheet_id IS NOT NULL AND deleted_at IS NULL")),
        Index("idx_edu_score_item_config_offering_id_sort_no", "offering_id", "sort_no"),
        {'comment': '成绩分项配置：一行为一张成绩单的一项考核分项，历史共享配置的成绩单为空。'},
    )

    id: UUID = id_field()
    org_id: UUID = org_field()
    offering_id: UUID = Field(
        foreign_key="edu_sched_course_offering.id", index=True, nullable=False,
        sa_column_kwargs={'comment': '所属开课计划；历史共享分项据此读取，独立分项与成绩单所属开课计划一致'},
    )
    sheet_id: UUID | None = Field(
        default=None, foreign_key="edu_exam_score_sheet.id", ondelete="CASCADE", index=True,
        sa_column_kwargs={'comment': '所属成绩单；为空表示历史开课计划共享分项'},
    )
    item_code: str = Field(
        max_length=64, nullable=False,
        sa_column_kwargs={'comment': '分项类型；字典 edu_score_item_type；同一成绩单的有效分项不重复'},
    )
    item_name: str = Field(
        max_length=128, nullable=False,
        sa_column_kwargs={'comment': '分项名称；如 笔试、实操、课堂表现。允许教师自定义'},
    )
    weight_ratio: Decimal = Field(
        sa_type=Numeric(5, 2), nullable=False,
        sa_column_kwargs={'comment': '占比（%）；同一成绩单的有效分项合计必须为 100'},
    )
    full_score: Decimal = Field(
        sa_type=Numeric(18, 2), nullable=False,
        sa_column_kwargs={'comment': '该分项满分；用于把分项得分折算为百分制后再加权合成'},
    )
    sort_no: int = Field(
        default=0, nullable=False,
        sa_column_kwargs={'comment': '排序与录入顺序；小的在前'},
    )
    is_required: bool = bool_field('是否必录；提交审核时该项未录分则拒绝提交', default=True)
    remark: str | None = Field(default=None, sa_type=Text, nullable=True, sa_column_kwargs={'comment': '备注'})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field('创建人；系统任务创建时为空')
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field('修改人')
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field('删除人；与删除时间同时出现')
    flex_form: dict[str, Any] = flex_form_field('扩展字段；租户自定义字段，结构见动态表单定义；默认 {}')


class EduScoreItemValue(SQLModel, table=True):
    """成绩分项得分：一行为一名学生在一项分项上的得分。

    与 ``edu_exam_score.score_value`` 的关系：**总成绩由分项加权合成后写入**
    ``edu_exam_score.score_value``（保持既有查询、等级换算、名次、画像取数口径全部不变），
    本表只保存「各分项原始分」，供成绩单按分项展示与分项级留痕。
    直接计分时由教师录入 ``score_value``；已撤下分项的历史得分可保留在本表。
    """

    __tablename__ = "edu_score_item_value"
    __table_args__ = (
        Index("uk_edu_score_item_value_score_id_item_config_id", "score_id", "item_config_id", unique=True),
        {'comment': '成绩分项得分：一行为一名学生在一项分项上的得分。总成绩由各分项按占比加权合成后'
                    '写入 edu_exam_score.score_value，本表保留分项原始分。'},
    )

    id: UUID = id_field()
    org_id: UUID = org_field()
    score_id: UUID = Field(
        foreign_key="edu_exam_score.id", index=True, nullable=False,
        sa_column_kwargs={'comment': '成绩；一名学生在一张成绩单上的成绩'},
    )
    item_config_id: UUID = Field(
        foreign_key="edu_score_item_config.id", index=True, nullable=False,
        sa_column_kwargs={'comment': '分项配置。配置行可能被改名或调占比，故明细展示以本表的名称快照为准'},
    )
    item_name_snapshot: str = Field(
        max_length=128, nullable=False,
        sa_column_kwargs={'comment': '分项名称快照；分项改名后已录成绩仍显示原名称'},
    )
    item_value: Decimal | None = Field(
        default=None, sa_type=Numeric(18, 2), nullable=True,
        sa_column_kwargs={'comment': '分项得分；为空表示该分项未评'},
    )
    remark: str | None = Field(default=None, sa_type=Text, nullable=True, sa_column_kwargs={'comment': '备注'})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field('创建人；系统任务创建时为空')
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field('修改人')
    # 单据类明细（与 edu_exam_score / edu_exam_score_sheet 一致）：不做软删；
    # 分项得分随成绩单的修改与撤回由服务层覆写。
    flex_form: dict[str, Any] = flex_form_field('扩展字段；租户自定义字段，结构见动态表单定义；默认 {}')


class EduScoreHistory(SQLModel, table=True):
    """成绩修改历史：一行为一次成绩修改。"""

    __tablename__ = "edu_exam_score_history"
    __table_args__ = (
        {'comment': '成绩修改历史：一行为一次成绩修改。成绩发布后的每次修改都留痕。'},
    )

    id: UUID = id_field()
    org_id: UUID = org_field()
    score_id: UUID = Field(foreign_key="edu_exam_score.id", index=True, nullable=False, sa_column_kwargs={'comment': '成绩'})
    old_score_value: Decimal | None = Field(default=None, sa_type=Numeric(18, 2), nullable=True, sa_column_kwargs={'comment': '修改前分数'})
    new_score_value: Decimal | None = Field(default=None, sa_type=Numeric(18, 2), nullable=True, sa_column_kwargs={'comment': '修改后分数'})
    reason: str = Field(sa_type=Text, nullable=False, sa_column_kwargs={'comment': '修改原因'})
    actor_user_id: UUID = Field(foreign_key="sys_user.id", index=True, nullable=False, sa_column_kwargs={'comment': '修改人'})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field('创建人；系统任务创建时为空')
    detail_snapshot: dict[str, Any] = Field(
        default_factory=dict, sa_type=JSONB, nullable=False,
        # 该表已有存量行，NOT NULL 列必须带默认值（与 flex_form_field 同一约定）
        sa_column_kwargs={
            'server_default': text("'{}'::jsonb"),
            'comment': '分项得分快照；结构 {"items":[{"item_code","item_name","weight_ratio",'
                       '"full_score","old_value","new_value"}]}。无分项时为空对象',
        },
    )

# 统考整班成绩的现行模型注册；新流程不依赖开课计划。
from .exam_register_models import (
    EduExamSubject, EduExamRegister, EduExamSelectedSubject, EduExamClassSheet, EduExamCandidate, EduExamClassSubject, EduExamMarkItem, EduExamMark, EduExamMarkValue, EduExamMarkChange, EduExamFollowup, EduExamLevelRule, EduExamGradeSubject, EduExamClassLevelRule
)
