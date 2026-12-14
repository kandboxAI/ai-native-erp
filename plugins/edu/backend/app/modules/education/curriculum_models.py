"""培养方案稳定身份与独立版本；当前公开写入仅支持内部演示草稿。"""

from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import CheckConstraint, ForeignKeyConstraint, Index, Numeric, Text, UniqueConstraint
from sqlmodel import Field, SQLModel

from app.framework.db.models import (
    audit_user_field, bool_field, created_at_field, flex_form_field,
    id_field, org_field, updated_at_field,
)


class EduCurriculum(SQLModel, table=True):
    __tablename__ = "edu_sched_curriculum"
    __table_args__ = (
        UniqueConstraint("org_id", "direction_id", "curriculum_no"),
        UniqueConstraint("id", "org_id"),
        CheckConstraint("length(trim(curriculum_no)) > 0", name="number_nonempty"),
        {"comment": "培养方案：一行为某组织培养方向下一个稳定方案身份；版本另存，不提供删除或换绑。"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(index=False, ondelete="RESTRICT")
    direction_id: UUID = Field(foreign_key="edu_training_direction.id", ondelete="RESTRICT", index=True,
                               nullable=False, sa_column_kwargs={"comment": "培养方向；引用edu_training_direction，同组织，专业由方向解析；身份不可换绑"})
    curriculum_no: str = Field(max_length=64, nullable=False,
                               sa_column_kwargs={"comment": "方案编号；同组织方向内唯一，创建后不可修改或复用"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人；引用sys_user", ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人；引用sys_user", ondelete="RESTRICT")
    flex_form: dict[str, Any] = flex_form_field()


class EduCurriculumVersion(SQLModel, table=True):
    __tablename__ = "edu_sched_curriculum_version"
    __table_args__ = (
        UniqueConstraint("curriculum_id", "version_no"),
        UniqueConstraint("id", "org_id"),
        UniqueConstraint("id", "org_id", "semester_count"),
        ForeignKeyConstraint(["curriculum_id", "org_id"], ["edu_sched_curriculum.id", "edu_sched_curriculum.org_id"],
                             ondelete="RESTRICT"),
        CheckConstraint("revision > 0", name="revision_positive"),
        CheckConstraint("semester_count > 0", name="semester_count_positive"),
        CheckConstraint("duration_years IS NULL OR duration_years > 0", name="duration_positive"),
        CheckConstraint("length(trim(version_no)) > 0", name="number_nonempty"),
        CheckConstraint("length(trim(title)) > 0", name="title_nonempty"),
        {"comment": "培养方案版本：一行为一个方案的独立内容版本；当前仅草稿维护，无审批或发布能力。"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(index=False, ondelete="RESTRICT")
    curriculum_id: UUID = Field(nullable=False,
                                sa_column_kwargs={"comment": "所属方案；复合外键引用edu_sched_curriculum及其组织，禁止跨组织绑定"})
    version_no: str = Field(max_length=64, nullable=False,
                            sa_column_kwargs={"comment": "版本编号；同方案内唯一，创建后不可修改，不以它代替内容修订号"})
    revision: int = Field(default=1, nullable=False,
                          sa_column_kwargs={"comment": "内容修订号；正整数；元信息及后续子内容维护均须比较后递增"})
    title: str = Field(max_length=256, nullable=False,
                       sa_column_kwargs={"comment": "该版本方案名称；仅草稿允许修订"})
    direction_name_snapshot: str = Field(max_length=128, nullable=False,
                                        sa_column_kwargs={"comment": "方向名称；快照：普通新建取方向当前名称，复制继承源版本快照；对应方向外键在所属方案，改名不回写"})
    semester_count: int = Field(nullable=False,
                                sa_column_kwargs={"comment": "全学程学期数量；正整数，不固定六学期，不等于实际学期编号"})
    duration_years: Decimal | None = Field(default=None, sa_type=Numeric(6, 2),
                                            sa_column_kwargs={"comment": "学制（年）；可空表示未提供，正十进制，不从学期数量推导"})
    formulation_date: date | None = Field(default=None,
                                         sa_column_kwargs={"comment": "版本制定日期；未提供为空，不从文件名推断，不表示入学届别"})
    status_code: str = Field(default="draft", max_length=32, nullable=False,
                             sa_column_kwargs={"comment": "版本状态；字典 edu_curriculum_status；当前仅创建draft，非draft禁止维护，无审批发布入口"})
    is_internal_demo: bool = bool_field("是否内部演示版本；当前新建固定为真，不表示校方批准", default=True)
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人；引用sys_user", ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人；引用sys_user", ondelete="RESTRICT")
    flex_form: dict[str, Any] = flex_form_field()


class EduCurriculumChapter(SQLModel, table=True):
    __tablename__ = "edu_sched_curriculum_chapter"
    __table_args__ = (
        UniqueConstraint("version_id", "chapter_no"),
        ForeignKeyConstraint(["version_id", "org_id"],
                             ["edu_sched_curriculum_version.id", "edu_sched_curriculum_version.org_id"],
                             ondelete="RESTRICT"),
        CheckConstraint("length(trim(chapter_no)) > 0", name="number_nonempty"),
        CheckConstraint("length(trim(title)) > 0", name="title_nonempty"),
        CheckConstraint("sort_no >= 0", name="sort_nonnegative"),
        CheckConstraint("length(body_text) <= 100000", name="body_length"),
        {"comment": "培养方案章节：一行为某独立版本的一个人工文本章节；无删除或换绑入口，维护共享父版本修订。"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(index=False, ondelete="RESTRICT")
    version_id: UUID = Field(nullable=False, sa_column_kwargs={
        "comment": "所属方案版本；复合外键引用edu_sched_curriculum_version及其组织，不可换绑"})
    chapter_no: str = Field(max_length=64, nullable=False, sa_column_kwargs={
        "comment": "章节编号；同版本内唯一，创建后不可修改或复用"})
    section_key: str = Field(max_length=64, nullable=False, sa_column_kwargs={
        "comment": "代码定义的章节语义键；由curriculum_service.CHAPTER_SECTIONS定义，创建后不可修改，非字典"})
    title: str = Field(max_length=256, nullable=False, sa_column_kwargs={"comment": "章节标题；仅草稿可编辑"})
    body_text: str = Field(default="", sa_type=Text, nullable=False, sa_column_kwargs={
        "comment": "人工录入纯文本；最多100000字符，空串为未填写，非校方原文或批准内容；默认不进入AI上下文"})
    sort_no: int = Field(default=0, nullable=False, sa_column_kwargs={
        "comment": "章节排序号；非负整数，可重复，同值按章节编号及UUID排序"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人；引用sys_user", ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人；引用sys_user", ondelete="RESTRICT")
    flex_form: dict[str, Any] = flex_form_field()


class EduCurriculumCategory(SQLModel, table=True):
    __tablename__ = "edu_sched_curriculum_category"
    __table_args__ = (
        UniqueConstraint("version_id", "category_no"),
        UniqueConstraint("id", "version_id", "org_id"),
        ForeignKeyConstraint(["version_id", "org_id"],
                             ["edu_sched_curriculum_version.id", "edu_sched_curriculum_version.org_id"],
                             ondelete="RESTRICT"),
        ForeignKeyConstraint(["parent_id", "version_id", "org_id"],
                             ["edu_sched_curriculum_category.id", "edu_sched_curriculum_category.version_id",
                              "edu_sched_curriculum_category.org_id"], ondelete="RESTRICT"),
        CheckConstraint("parent_id IS NULL OR parent_id <> id", name="parent_not_self"),
        CheckConstraint("length(trim(category_no)) > 0", name="number_nonempty"),
        CheckConstraint("length(trim(category_name)) > 0", name="name_nonempty"),
        CheckConstraint("sort_no >= 0", name="sort_nonnegative"),
        {"comment": "方案课程分类：一行为某独立版本的一个层级节点；父引用及编号固定，无删除或重挂入口。"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(index=False, ondelete="RESTRICT")
    version_id: UUID = Field(nullable=False, sa_column_kwargs={
        "comment": "所属版本；复合外键引用edu_sched_curriculum_version及组织，不可换绑"})
    parent_id: UUID | None = Field(default=None, sa_column_kwargs={
        "comment": "上级分类；复合外键引用同版本同组织edu_sched_curriculum_category，空为根，不可换绑"})
    category_no: str = Field(max_length=64, nullable=False, sa_column_kwargs={
        "comment": "分类节点编号；同版本内唯一，创建后不可修改或复用，非固定字典值"})
    category_name: str = Field(max_length=128, nullable=False, sa_column_kwargs={
        "comment": "分类节点名称；人工演示输入，同名允许，非校方批准，默认不进入AI上下文"})
    sort_no: int = Field(default=0, nullable=False, sa_column_kwargs={
        "comment": "排序号；非负整数，可重复，平面读取同值按分类编号及UUID排序"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人；引用sys_user", ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人；引用sys_user", ondelete="RESTRICT")
    flex_form: dict[str, Any] = flex_form_field()


class EduCurriculumItem(SQLModel, table=True):
    __tablename__ = "edu_sched_curriculum_item"
    __table_args__ = (
        UniqueConstraint("version_id", "item_no"),
        UniqueConstraint("id", "version_id", "org_id"),
        ForeignKeyConstraint(["category_id", "version_id", "org_id"],
                             ["edu_sched_curriculum_category.id", "edu_sched_curriculum_category.version_id",
                              "edu_sched_curriculum_category.org_id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["version_id", "org_id"],
                             ["edu_sched_curriculum_version.id", "edu_sched_curriculum_version.org_id"],
                             ondelete="RESTRICT"),
        CheckConstraint("length(trim(item_no)) > 0", name="number_nonempty"),
        CheckConstraint("length(trim(course_name_snapshot)) > 0", name="name_nonempty"),
        CheckConstraint("sort_no >= 0", name="sort_nonnegative"),
        CheckConstraint("total_hours IS NULL OR total_hours >= 0", name="hours_nonnegative"),
        CheckConstraint("theory_hours IS NULL OR theory_hours >= 0", name="theory_hours_nonnegative"),
        CheckConstraint("practice_hours IS NULL OR practice_hours >= 0", name="practice_hours_nonnegative"),
        CheckConstraint("credits IS NULL OR credits >= 0", name="credits_nonnegative"),
        CheckConstraint("content_text IS NULL OR length(content_text) <= 100000", name="content_length"),
        CheckConstraint("assessment_text IS NULL OR length(assessment_text) <= 10000", name="assessment_length"),
        {"comment": "方案课程项：一行为某独立方案版本的一个课程要求身份；数量为人工演示输入，非校方批准原值。"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(index=False, ondelete="RESTRICT")
    version_id: UUID = Field(nullable=False, sa_column_kwargs={
        "comment": "所属方案版本；复合外键引用edu_sched_curriculum_version及其组织，不可换绑"})
    item_no: str = Field(max_length=64, nullable=False, sa_column_kwargs={
        "comment": "课程项编号；同版本内唯一且不可修改，同课程允许多个不同编号项，不自动合并"})
    course_id: UUID = Field(foreign_key="edu_course.id", ondelete="RESTRICT", nullable=False,
                            index=True, sa_column_kwargs={"comment": "课程；引用edu_course，同组织可见，创建后不可换绑"})
    course_name_snapshot: str = Field(max_length=128, nullable=False, sa_column_kwargs={
        "comment": "课程名称；快照：普通新建取课程当前名称，复制继承源课程项快照，改名不回写；对应course_id"})
    category_id: UUID | None = Field(default=None, index=True, sa_column_kwargs={
        "comment": "课程分类节点；复合外键引用同版本同组织edu_sched_curriculum_category，空为未分类；可选任意层级，非历史路径快照"})
    course_nature_code: str | None = Field(default=None, max_length=64, sa_column_kwargs={
        "comment": "课程性质；字典 edu_curriculum_course_nature；空为未提供，新选启用项，历史存值保留"})
    content_text: str | None = Field(default=None, sa_type=Text, sa_column_kwargs={
        "comment": "人工课程内容纯文本；空值为未提供，空串为显式空文本，最多100000字符；非校方原件或批准，默认不进AI上下文"})
    assessment_text: str | None = Field(default=None, sa_type=Text, sa_column_kwargs={
        "comment": "人工考核要求纯文本；空值为未提供，空串为显式空文本，最多10000字符；非校方原件或批准，默认不进AI上下文"})
    total_hours: Decimal | None = Field(default=None, sa_type=Numeric(10, 2), sa_column_kwargs={
        "comment": "总学时（学时）；人工演示输入，空为未提供，0为明确零，不与节次或分钟自动换算"})
    theory_hours: Decimal | None = Field(default=None, sa_type=Numeric(10, 2), sa_column_kwargs={
        "comment": "理论参考学时（学时）；人工草稿输入，空为未提供，0为明确零；不从总学时或实践学时推导，不自动校正来源差异"})
    practice_hours: Decimal | None = Field(default=None, sa_type=Numeric(10, 2), sa_column_kwargs={
        "comment": "实践参考学时（学时）；人工草稿输入，空为未提供，0为明确零；非实践周数或段计划量，不折算或回写总学时"})
    credits: Decimal | None = Field(default=None, sa_type=Numeric(8, 2), sa_column_kwargs={
        "comment": "学分（学分）；人工演示输入，空为未提供，0为明确零，与学时独立，不自动折算"})
    sort_no: int = Field(default=0, nullable=False, sa_column_kwargs={
        "comment": "排序号；非负整数，同值按课程项编号及UUID排序"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人；引用sys_user", ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人；引用sys_user", ondelete="RESTRICT")
    flex_form: dict[str, Any] = flex_form_field()


class EduCurriculumCell(SQLModel, table=True):
    __tablename__ = "edu_sched_curriculum_cell"
    __table_args__ = (
        UniqueConstraint("item_id", "semester_no"),
        UniqueConstraint("id", "version_id", "org_id"),
        UniqueConstraint("id", "version_id", "org_id", "semantic_code"),
        ForeignKeyConstraint(["item_id", "version_id", "org_id"],
                             ["edu_sched_curriculum_item.id", "edu_sched_curriculum_item.version_id",
                              "edu_sched_curriculum_item.org_id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["version_id", "org_id", "semester_limit"],
                             ["edu_sched_curriculum_version.id", "edu_sched_curriculum_version.org_id",
                              "edu_sched_curriculum_version.semester_count"],
                             onupdate="CASCADE", ondelete="RESTRICT"),
        CheckConstraint("semester_no >= 1 AND semester_no <= semester_limit", name="semester_within_limit"),
        CheckConstraint("length(trim(semantic_code)) > 0", name="semantic_nonempty"),
        CheckConstraint("annotation_text IS NULL OR length(annotation_text) <= 10000", name="annotation_length"),
        {"comment": "方案学期单元格：一行为某版本课程项的一个学期安排语义；不是完整教学段或可执行任务。"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(index=False, ondelete="RESTRICT")
    version_id: UUID = Field(nullable=False, index=True, sa_column_kwargs={
        "comment": "所属方案版本；与组织及当前学期上限复合引用edu_sched_curriculum_version，不可换绑"})
    item_id: UUID = Field(nullable=False, sa_column_kwargs={
        "comment": "方案课程项；复合外键引用同版本同组织edu_sched_curriculum_item，不可换绑"})
    semester_no: int = Field(nullable=False, sa_column_kwargs={
        "comment": "方案学期序号；1至父版本学期数量，非真实edu_term编号，创建后不可修改"})
    semester_limit: int = Field(nullable=False, sa_column_kwargs={
        "comment": "当前父版本学期上限；复合外键ON UPDATE CASCADE维护的结构一致性边界，非历史快照，用户不可编辑"})
    semantic_code: str = Field(max_length=32, nullable=False, sa_column_kwargs={
        "comment": "单元格语义；字典 edu_curriculum_cell_semantic；未提供/明确值/明确不安排/待定，不证明数量或执行就绪"})
    annotation_text: str | None = Field(default=None, sa_type=Text, sa_column_kwargs={
        "comment": "人工演示说明纯文本；空值为未提供，空串为显式空文本，最多10000字符；非学校原件或批准，默认不进AI上下文"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人；引用sys_user", ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人；引用sys_user", ondelete="RESTRICT")
    flex_form: dict[str, Any] = flex_form_field()


class EduCurriculumSegment(SQLModel, table=True):
    __tablename__ = "edu_sched_curriculum_segment"
    __table_args__ = (
        UniqueConstraint("version_id", "segment_no"),
        # 唯一键名称超过63字节，version/org/form_code分别缩写version_id/org_id/implementation_form_code。
        UniqueConstraint("id", "version_id", "org_id", "implementation_form_code",
                         name="uk_edu_sched_curriculum_segment_id_version_org_form_code"),
        ForeignKeyConstraint(["cell_id", "version_id", "org_id", "cell_semantic_code"],
                             ["edu_sched_curriculum_cell.id", "edu_sched_curriculum_cell.version_id",
                              "edu_sched_curriculum_cell.org_id", "edu_sched_curriculum_cell.semantic_code"],
                             onupdate="RESTRICT", ondelete="RESTRICT"),
        CheckConstraint("length(trim(segment_no)) > 0", name="number_nonempty"),
        CheckConstraint("sort_no >= 0", name="sort_nonnegative"),
        CheckConstraint("planned_total_hours IS NULL OR planned_total_hours >= 0", name="hours_nonnegative"),
        CheckConstraint("weekly_quantity IS NULL OR weekly_quantity >= 0", name="weekly_nonnegative"),
        CheckConstraint("practice_weeks IS NULL OR practice_weeks >= 0", name="practice_nonnegative"),
        CheckConstraint("practice_hours_per_week IS NULL OR practice_hours_per_week >= 0",
                        name="practice_rate_nonnegative"),
        CheckConstraint("(weekly_quantity IS NULL AND weekly_unit_code IS NULL) OR "
                        "(weekly_quantity IS NOT NULL AND weekly_unit_code IS NOT NULL)", name="weekly_pair"),
        {"comment": "方案教学段：一行为明确值学期格下的一个稳定教学段；计划量独立，非完整执行任务或校方批准。"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(index=False, ondelete="RESTRICT")
    version_id: UUID = Field(nullable=False, sa_column_kwargs={
        "comment": "所属版本；随格复合外键引用同版本同组织edu_sched_curriculum_cell，不可换绑"})
    cell_id: UUID = Field(nullable=False, index=True, sa_column_kwargs={
        "comment": "所属学期格；复合外键引用edu_sched_curriculum_cell，不可换绑，引用期间禁止格改语义"})
    cell_semantic_code: str = Field(max_length=32, nullable=False, sa_column_kwargs={
        "comment": "格当前语义引用；字典 edu_curriculum_cell_semantic；服务仅写value且不可编辑，复合FK限制格转换，非历史快照"})
    segment_no: str = Field(max_length=64, nullable=False, sa_column_kwargs={
        "comment": "教学段编号；同版本内唯一，创建后不可修改或复用"})
    implementation_form_code: str | None = Field(default=None, max_length=64, sa_column_kwargs={
        "comment": "实施形态；字典 edu_curriculum_implementation_form；空为未提供、pending为显式尚待明确，人工演示选择，非执行就绪或校方批准"})
    weekly_quantity: Decimal | None = Field(default=None, sa_type=Numeric(10, 2), sa_column_kwargs={
        "comment": "每周计划数量；单位由weekly_unit_code明确，空为未提供、0明确零，人工输入，不自动折算总学时或分钟"})
    weekly_unit_code: str | None = Field(default=None, max_length=32, sa_column_kwargs={
        "comment": "每周数量单位；字典 edu_curriculum_weekly_unit；hour学时/周、period节次/周，与weekly_quantity成对，非执行就绪"})
    practice_hours_per_week: Decimal | None = Field(default=None, sa_type=Numeric(10, 2), sa_column_kwargs={
        "comment": "集中实践每周折算参考学时；单位学时/周，空未知、0明确零，人工输入非校方批准，不自动乘周数或覆盖计划总学时"})
    practice_weeks: Decimal | None = Field(default=None, sa_type=Numeric(10, 2), sa_column_kwargs={
        "comment": "集中实践计划周数；单位周，空为未提供、0明确零，允许两位小数，人工输入，不自动折算日期、总学时或学分，非执行就绪或校方批准"})
    planned_total_hours: Decimal | None = Field(default=None, sa_type=Numeric(10, 2), sa_column_kwargs={
        "comment": "计划总学时（学时）；人工演示输入，空为未提供、0明确零，非节次或分钟，不自动折算或计入课程项总量"})
    sort_no: int = Field(default=0, nullable=False, sa_column_kwargs={
        "comment": "排序号；非负整数，可重复，同值按教学段编号及UUID排序"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人；引用sys_user", ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人；引用sys_user", ondelete="RESTRICT")
    flex_form: dict[str, Any] = flex_form_field()


class EduCurriculumWeekRange(SQLModel, table=True):
    __tablename__ = "edu_sched_curriculum_week_range"
    __table_args__ = (
        UniqueConstraint("segment_id"),
        ForeignKeyConstraint(["segment_id", "version_id", "org_id", "segment_form_code"],
                             ["edu_sched_curriculum_segment.id", "edu_sched_curriculum_segment.version_id",
                              "edu_sched_curriculum_segment.org_id", "edu_sched_curriculum_segment.implementation_form_code"],
                             onupdate="RESTRICT", ondelete="RESTRICT"),
        CheckConstraint("start_week >= 1 AND end_week >= start_week", name="weeks_ordered"),
        {"comment": "方案教学周段：一行为一个教学段唯一的连续闭区间；不连续安排显式拆教学段，无删除或换绑入口。"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(index=False, ondelete="RESTRICT")
    version_id: UUID = Field(nullable=False, sa_column_kwargs={
        "comment": "方案版本；与段及组织形态复合引用edu_sched_curriculum_segment，不可换绑"})
    segment_id: UUID = Field(nullable=False, sa_column_kwargs={
        "comment": "所属教学段；复合外键引用同版同组织edu_sched_curriculum_segment，每段至多一个连续范围，不可换绑"})
    segment_form_code: str = Field(max_length=64, nullable=False, sa_column_kwargs={
        "comment": "所属段当前形态一致性引用；字典 edu_curriculum_implementation_form；服务写当前weekly或concentrated_practice，非快照或用户输入"})
    start_week: int = Field(nullable=False, sa_column_kwargs={
        "comment": "起始方案教学周序号；从1计，含该周，整数；非真实学期日期，不默认18周"})
    end_week: int = Field(nullable=False, sa_column_kwargs={
        "comment": "结束方案教学周序号；含该周且不小于起始周；不按周计划量自动折算总量"})
    week_pattern_code: str | None = Field(default=None, max_length=64, sa_column_kwargs={
        "comment": "方案教学周模式；字典 edu_week_pattern；空为未提供，every显式每周，odd/even按从1计的方案周序奇偶，不从起始周重计或推真实日期"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人；引用sys_user", ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人；引用sys_user", ondelete="RESTRICT")
    flex_form: dict[str, Any] = flex_form_field()


class EduCurriculumFusion(SQLModel, table=True):
    __tablename__ = "edu_sched_curriculum_fusion"
    __table_args__ = (
        Index("idx_edu_sched_curriculum_fusion_org_id_version_id", "org_id", "version_id"),
        UniqueConstraint("segment_id"),
        ForeignKeyConstraint(["segment_id", "version_id", "org_id", "segment_form_code"],
                             ["edu_sched_curriculum_segment.id", "edu_sched_curriculum_segment.version_id",
                              "edu_sched_curriculum_segment.org_id", "edu_sched_curriculum_segment.implementation_form_code"],
                             onupdate="RESTRICT", ondelete="RESTRICT"),
        ForeignKeyConstraint(["carrier_item_id", "version_id", "org_id"],
                             ["edu_sched_curriculum_item.id", "edu_sched_curriculum_item.version_id",
                              "edu_sched_curriculum_item.org_id"], onupdate="RESTRICT", ondelete="RESTRICT"),
        {"comment": "方案融合承载：一行为一个活动融合教学段的人工活动要求、课程项承载及独立学时、学分归属草稿；不证明执行或汇总就绪。"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(index=False, ondelete="RESTRICT")
    version_id: UUID = Field(nullable=False, sa_column_kwargs={
        "comment": "所属版本；与段和承载项复合引用同版本同组织实体，不可换绑"})
    segment_id: UUID = Field(nullable=False, sa_column_kwargs={
        "comment": "所属教学段；复合外键引用edu_sched_curriculum_segment，每段唯一，不可换绑"})
    segment_form_code: str = Field(max_length=64, nullable=False, sa_column_kwargs={
        "comment": "段当前形态一致性引用；字典 edu_curriculum_implementation_form；服务写activity_fusion，非快照或用户输入"})
    carrier_item_id: UUID | None = Field(default=None, index=True, sa_column_kwargs={
        "comment": "承载课程项；复合外键引用同版本同组织edu_sched_curriculum_item，空为未提供；服务拒绝自指和承载环"})
    counting_rule_code: str | None = Field(default=None, max_length=64, sa_column_kwargs={
        "comment": "本段计划学时归属；字典 edu_curriculum_fusion_counting；空为未提供，additional新增、included已包含于承载项；不改原数量或学分"})
    credit_counting_rule_code: str | None = Field(default=None, max_length=64, sa_column_kwargs={
        "comment": "本段学分归属；字典 edu_curriculum_fusion_credit_counting；空未提供，additional新增、included已包含于承载项学分；独立于学时，不分配课程项总学分或证明汇总就绪"})
    activity_requirements_text: str | None = Field(default=None, sa_type=Text, sa_column_kwargs={
        "comment": "人工活动要求说明；最多10000字符，原样保存；空未提供、空串显式空文本；非活动身份或来源批准，未确认安全的自由文本不进入AI上下文"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人；引用sys_user", ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人；引用sys_user", ondelete="RESTRICT")
    flex_form: dict[str, Any] = flex_form_field()


class EduCurriculumChoiceGroup(SQLModel, table=True):
    __tablename__ = "edu_sched_curriculum_choice_group"
    __table_args__ = (
        Index("idx_edu_sched_curriculum_choice_group_org_id_version_id", "org_id", "version_id"),
        UniqueConstraint("version_id", "group_no"),
        UniqueConstraint("id", "version_id", "org_id"),
        ForeignKeyConstraint(["version_id", "org_id"],
                             ["edu_sched_curriculum_version.id", "edu_sched_curriculum_version.org_id"],
                             onupdate="RESTRICT", ondelete="RESTRICT"),
        CheckConstraint("length(trim(group_no)) > 0", name="number_nonempty"),
        CheckConstraint("length(trim(group_name)) > 0", name="name_nonempty"),
        CheckConstraint("sort_no >= 0", name="sort_nonnegative"),
        CheckConstraint("min_item_count IS NULL OR min_item_count >= 0", name="count_nonnegative"),
        CheckConstraint("min_hours IS NULL OR min_hours >= 0", name="hours_nonnegative"),
        CheckConstraint("min_credits IS NULL OR min_credits >= 0", name="credits_nonnegative"),
        CheckConstraint("arrangement_text IS NULL OR length(arrangement_text) <= 10000", name="text_length"),
        {"comment": "方案选择组：一行为一个版本内的可选课程组及独立最低要求草稿；不代表已选、满足要求或执行就绪。"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(index=False, ondelete="RESTRICT")
    version_id: UUID = Field(nullable=False, sa_column_kwargs={
        "comment": "所属版本；与组织复合引用edu_sched_curriculum_version，不可换绑"})
    group_no: str = Field(max_length=64, nullable=False, sa_column_kwargs={
        "comment": "选择组编号；同版本唯一，创建后不可修改或复用"})
    group_name: str = Field(max_length=128, nullable=False, sa_column_kwargs={
        "comment": "选择组名称；人工演示输入，非校方批准"})
    min_item_count: int | None = Field(default=None, sa_column_kwargs={
        "comment": "最低选择课程项数；单位项，非负整数，空为未提供、0明确零；不从成员数量自动填充"})
    min_hours: Decimal | None = Field(default=None, sa_type=Numeric(10, 2), sa_column_kwargs={
        "comment": "最低学时要求；单位学时，非负两位小数，空为未提供、0明确零；与学分及项数同时满足，不自动折算"})
    min_credits: Decimal | None = Field(default=None, sa_type=Numeric(8, 2), sa_column_kwargs={
        "comment": "最低学分要求；单位学分，非负两位小数，空为未提供、0明确零；与学时及项数独立，不自动折算"})
    arrangement_text: str | None = Field(default=None, sa_type=Text, sa_column_kwargs={
        "comment": "人工安排时段说明纯文本；最多10000字符，空值未提供、空串显式空文本，非结构化占用或校方原文；默认不进AI上下文"})
    sort_no: int = Field(default=0, nullable=False, sa_column_kwargs={
        "comment": "排序号；非负整数，可重复，同值按选择组编号及UUID排序"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人；引用sys_user", ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人；引用sys_user", ondelete="RESTRICT")
    flex_form: dict[str, Any] = flex_form_field()


class EduCurriculumChoiceMember(SQLModel, table=True):
    __tablename__ = "edu_sched_curriculum_choice_member"
    __table_args__ = (
        Index("idx_edu_sched_curriculum_choice_member_org_id_version_id", "org_id", "version_id"),
        UniqueConstraint("group_id", "item_id"),
        ForeignKeyConstraint(["group_id", "version_id", "org_id"],
                             ["edu_sched_curriculum_choice_group.id", "edu_sched_curriculum_choice_group.version_id",
                              "edu_sched_curriculum_choice_group.org_id"], onupdate="RESTRICT", ondelete="RESTRICT"),
        ForeignKeyConstraint(["item_id", "version_id", "org_id"],
                             ["edu_sched_curriculum_item.id", "edu_sched_curriculum_item.version_id",
                              "edu_sched_curriculum_item.org_id"], onupdate="RESTRICT", ondelete="RESTRICT"),
        CheckConstraint("sort_no >= 0", name="sort_nonnegative"),
        {"comment": "方案选择组成员：一行为组与同版本同组织课程项的候选关系，停用保留身份；非学生实际选择或达标事实。"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(index=False, ondelete="RESTRICT")
    version_id: UUID = Field(nullable=False, sa_column_kwargs={
        "comment": "所属版本；通过组及课程项复合外键保证同版本同组织，不可换绑"})
    group_id: UUID = Field(nullable=False, sa_column_kwargs={
        "comment": "所属选择组；复合引用edu_sched_curriculum_choice_group，同组同项唯一含停用，不可换绑"})
    item_id: UUID = Field(index=True, nullable=False, sa_column_kwargs={
        "comment": "候选课程项；复合引用edu_sched_curriculum_item，允许同项多组，不可换绑；非课程主表或学生ID"})
    is_active: bool = bool_field("是否为当前草稿启用候选；false显式停用保留身份，非学生已选或历史有效期", default=True)
    sort_no: int = Field(default=0, nullable=False, sa_column_kwargs={
        "comment": "排序号；非负整数，可重复，同值按成员UUID排序"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人；引用sys_user", ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人；引用sys_user", ondelete="RESTRICT")
    flex_form: dict[str, Any] = flex_form_field()


class EduCurriculumChoiceBinding(SQLModel, table=True):
    __tablename__ = "edu_sched_curriculum_choice_binding"
    __table_args__ = (
        Index("idx_edu_sched_curriculum_choice_binding_org_id_version_id", "org_id", "version_id"),
        UniqueConstraint("segment_id"),
        ForeignKeyConstraint(["segment_id", "version_id", "org_id", "segment_form_code"],
                             ["edu_sched_curriculum_segment.id", "edu_sched_curriculum_segment.version_id",
                              "edu_sched_curriculum_segment.org_id", "edu_sched_curriculum_segment.implementation_form_code"],
                             onupdate="RESTRICT", ondelete="RESTRICT"),
        ForeignKeyConstraint(["group_id", "version_id", "org_id"],
                             ["edu_sched_curriculum_choice_group.id", "edu_sched_curriculum_choice_group.version_id",
                              "edu_sched_curriculum_choice_group.org_id"], onupdate="RESTRICT", ondelete="RESTRICT"),
        {"comment": "方案选择安排：一行为一个choice教学段到真实选择组的可空草稿绑定；不代表候选完整、学生已选或执行就绪。"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(index=False, ondelete="RESTRICT")
    version_id: UUID = Field(nullable=False, sa_column_kwargs={
        "comment": "所属版本；与段和选择组复合引用同版本同组织实体，不可换绑"})
    segment_id: UUID = Field(nullable=False, sa_column_kwargs={
        "comment": "所属教学段；复合外键引用edu_sched_curriculum_segment，每段唯一，不可换绑"})
    segment_form_code: str = Field(max_length=64, nullable=False, sa_column_kwargs={
        "comment": "段当前形态一致性引用；字典 edu_curriculum_implementation_form；服务写choice，非快照或用户输入"})
    group_id: UUID | None = Field(default=None, index=True, sa_column_kwargs={
        "comment": "选择组；复合外键引用同版本同组织edu_sched_curriculum_choice_group，空为未提供；多段可共组，非学生实际选择"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人；引用sys_user", ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人；引用sys_user", ondelete="RESTRICT")
    flex_form: dict[str, Any] = flex_form_field()
