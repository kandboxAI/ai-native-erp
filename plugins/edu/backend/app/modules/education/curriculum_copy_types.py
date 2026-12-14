"""完整源读取的显式不可变列契约；新增模型字段须先评审，禁止model_dump批量复制。"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import NamedTuple, TYPE_CHECKING
from uuid import UUID

from . import curriculum_models as models

if TYPE_CHECKING:
    from .curriculum_service import CurriculumReference, CurriculumVersionReference



class SourceChapter(NamedTuple):
    id: UUID
    org_id: UUID
    version_id: UUID
    chapter_no: str
    section_key: str
    title: str
    body_text: str
    sort_no: int


class SourceCategory(NamedTuple):
    id: UUID
    org_id: UUID
    version_id: UUID
    parent_id: UUID | None
    category_no: str
    category_name: str
    sort_no: int


class SourceItem(NamedTuple):
    id: UUID
    org_id: UUID
    version_id: UUID
    item_no: str
    course_id: UUID
    course_name_snapshot: str
    total_hours: Decimal | None
    credits: Decimal | None
    sort_no: int
    course_nature_code: str | None
    content_text: str | None
    assessment_text: str | None
    category_id: UUID | None
    theory_hours: Decimal | None
    practice_hours: Decimal | None


class SourceCell(NamedTuple):
    id: UUID
    org_id: UUID
    version_id: UUID
    item_id: UUID
    semester_no: int
    semantic_code: str
    annotation_text: str | None
    semester_limit: int


class SourceSegment(NamedTuple):
    id: UUID
    org_id: UUID
    version_id: UUID
    cell_id: UUID
    segment_no: str
    planned_total_hours: Decimal | None
    sort_no: int
    implementation_form_code: str | None
    weekly_quantity: Decimal | None
    weekly_unit_code: str | None
    practice_weeks: Decimal | None
    practice_hours_per_week: Decimal | None
    cell_semantic_code: str


class SourceWeekRange(NamedTuple):
    id: UUID
    org_id: UUID
    version_id: UUID
    segment_id: UUID
    start_week: int
    end_week: int
    week_pattern_code: str | None
    segment_form_code: str


class SourceFusion(NamedTuple):
    id: UUID
    org_id: UUID
    version_id: UUID
    segment_id: UUID
    carrier_item_id: UUID | None
    counting_rule_code: str | None
    credit_counting_rule_code: str | None
    activity_requirements_text: str | None
    segment_form_code: str


class SourceChoiceGroup(NamedTuple):
    id: UUID
    org_id: UUID
    version_id: UUID
    group_no: str
    group_name: str
    min_item_count: int | None
    min_hours: Decimal | None
    min_credits: Decimal | None
    arrangement_text: str | None
    sort_no: int


class SourceChoiceMember(NamedTuple):
    id: UUID
    org_id: UUID
    version_id: UUID
    group_id: UUID
    item_id: UUID
    is_active: bool
    sort_no: int


class SourceChoiceBinding(NamedTuple):
    id: UUID
    org_id: UUID
    version_id: UUID
    segment_id: UUID
    group_id: UUID | None
    segment_form_code: str


# Explicitly reviewed projection classes; no audit fields or arbitrary future model fields.
SOURCE_TABLES = (
    ("chapters", models.EduCurriculumChapter, SourceChapter),
    ("categories", models.EduCurriculumCategory, SourceCategory),
    ("items", models.EduCurriculumItem, SourceItem),
    ("cells", models.EduCurriculumCell, SourceCell),
    ("segments", models.EduCurriculumSegment, SourceSegment),
    ("week_ranges", models.EduCurriculumWeekRange, SourceWeekRange),
    ("fusions", models.EduCurriculumFusion, SourceFusion),
    ("choice_groups", models.EduCurriculumChoiceGroup, SourceChoiceGroup),
    ("choice_members", models.EduCurriculumChoiceMember, SourceChoiceMember),
    ("choice_bindings", models.EduCurriculumChoiceBinding, SourceChoiceBinding),
)


@dataclass(frozen=True)
class CurriculumSourceBundle:
    """当前事务内读取的完整草稿；不能证明新增引用可用、批准或跨事务一致性。"""
    curriculum: CurriculumReference
    version: CurriculumVersionReference
    chapters: tuple[SourceChapter, ...]
    categories: tuple[SourceCategory, ...]
    items: tuple[SourceItem, ...]
    cells: tuple[SourceCell, ...]
    segments: tuple[SourceSegment, ...]
    week_ranges: tuple[SourceWeekRange, ...]
    fusions: tuple[SourceFusion, ...]
    choice_groups: tuple[SourceChoiceGroup, ...]
    choice_members: tuple[SourceChoiceMember, ...]
    choice_bindings: tuple[SourceChoiceBinding, ...]
