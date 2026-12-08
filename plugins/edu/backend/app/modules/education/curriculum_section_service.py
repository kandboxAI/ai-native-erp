"""有界编辑分区；同事务修订一致，不提供完整方案或批准凭证。"""

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation
import json
from uuid import UUID

from . import curriculum_service as service
from .curriculum_query_service import _parameters
from .curriculum_query_repository import repository

SECTION_BODY_LIMIT = 1048576
SUCCESS_PREFIX = b'{"code":0,"message":"success","data":'
SUCCESS_SUFFIX = b'}'
SECTION_DATA_LIMIT = SECTION_BODY_LIMIT - len(SUCCESS_PREFIX) - len(SUCCESS_SUFFIX)
VERSION_FIELDS = ("id", "org_id", "curriculum_id", "version_no", "revision", "title",
                  "direction_name_snapshot", "semester_count", "duration_years", "formulation_date",
                  "status_code", "is_internal_demo")
CHAPTER_FIELDS = ("id", "org_id", "version_id", "chapter_no", "section_key", "title", "body_text", "sort_no")
CATEGORY_FIELDS = ("id", "org_id", "version_id", "parent_id", "category_no", "category_name", "sort_no")
ITEM_FIELDS = ("id", "org_id", "version_id", "item_no", "course_id", "course_name_snapshot", "total_hours",
               "credits", "sort_no", "course_nature_code", "content_text", "assessment_text", "category_id",
               "theory_hours", "practice_hours")
CELL_FIELDS = ("id", "org_id", "version_id", "item_id", "semester_no", "semantic_code", "annotation_text")
SEGMENT_FIELDS = ("id", "org_id", "version_id", "cell_id", "segment_no", "planned_total_hours", "sort_no",
                  "implementation_form_code", "weekly_quantity", "weekly_unit_code", "practice_weeks", "practice_hours_per_week")
SECTION_FIELDS = {"chapters": CHAPTER_FIELDS, "categories": CATEGORY_FIELDS, "items": ITEM_FIELDS, "cells": CELL_FIELDS,
                  "segments": SEGMENT_FIELDS}
SECTION_ANCESTORS = {"chapters": (), "categories": (), "items": (), "cells": ("item_id",),
                     "segments": ("item_id", "cell_id")}
SECTION_REFERENCE_LIMIT = 10000
WEEK_RANGE_FIELDS = ("id", "org_id", "version_id", "segment_id", "start_week", "end_week", "week_pattern_code")
SECTION_FIELDS["week_ranges"] = WEEK_RANGE_FIELDS
SECTION_ANCESTORS["week_ranges"] = ("item_id", "cell_id", "segment_id")
FUSION_FIELDS = ("id", "org_id", "version_id", "segment_id", "carrier_item_id", "counting_rule_code",
                 "credit_counting_rule_code", "activity_requirements_text")
SECTION_FIELDS["fusions"] = FUSION_FIELDS
SECTION_ANCESTORS["fusions"] = ("item_id", "cell_id", "segment_id")
CHOICE_GROUP_FIELDS = ("id", "org_id", "version_id", "group_no", "group_name", "min_item_count", "min_hours",
                       "min_credits", "arrangement_text", "sort_no")
SECTION_FIELDS["choice_groups"] = CHOICE_GROUP_FIELDS
SECTION_ANCESTORS["choice_groups"] = ()
CHOICE_MEMBER_FIELDS = ("id", "org_id", "version_id", "group_id", "item_id", "is_active", "sort_no")
SECTION_FIELDS["choice_members"] = CHOICE_MEMBER_FIELDS
SECTION_ANCESTORS["choice_members"] = ("group_id",)
CHOICE_BINDING_FIELDS = ("id", "org_id", "version_id", "segment_id", "group_id")
SECTION_FIELDS["choice_bindings"] = CHOICE_BINDING_FIELDS
SECTION_ANCESTORS["choice_bindings"] = ("item_id", "cell_id", "segment_id")
SECTION_SCOPE_FLAGS = {
    "chapters": ("chapters",), "categories": ("categories",), "items": ("items",),
    "cells": ("items", "cells"), "segments": ("items", "cells", "segments"),
    "week_ranges": ("items", "cells", "segments", "week_ranges"),
    "fusions": ("items", "cells", "segments", "fusions"), "choice_groups": ("choice_groups",),
    "choice_members": ("items", "categories", "choice_groups", "choice_members"),
    "choice_bindings": ("items", "cells", "segments", "choice_groups", "choice_bindings"),
}


@dataclass(frozen=True)
class CurriculumSectionPage:
    version: service.CurriculumVersionReference
    section: str
    items: tuple[
        service.CurriculumChapterReference | service.CurriculumCategoryReference
        | service.CurriculumItemReference | service.CurriculumCellReference | service.CurriculumSegmentReference
        | service.CurriculumWeekRangeReference | service.CurriculumFusionReference | service.CurriculumChoiceGroupReference
        | service.CurriculumChoiceMemberReference | service.CurriculumChoiceBindingReference, ...
    ]
    total: int
    page: int
    page_size: int
    view_kind: str
    # Transport must wrap this one data object, not serialize the whole dataclass.
    canonical_json: str = field(repr=False)


def _json_scalar(value):
    if isinstance(value, UUID):
        return str(value)
    if type(value) is date:
        return value.isoformat()
    if isinstance(value, Decimal):
        if not value.is_finite() or value != value.quantize(Decimal("0.01")):
            raise ValueError("invalid stored decimal")
        return format(value, ".2f")
    raise TypeError("unsupported section value")


def _canonical_page(version, items, total, page, page_size, *, section="chapters"):
    payload = {
        "version": {name: getattr(version, name) for name in VERSION_FIELDS},
        "section": section,
        "items": [{name: getattr(row, name) for name in SECTION_FIELDS[section]} for row in items],
        "total": total, "page": page, "page_size": page_size, "view_kind": "scope_filtered",
    }
    encoder = json.JSONEncoder(ensure_ascii=False, separators=(",", ":"), allow_nan=False, default=_json_scalar)
    chunks, size = [], 0
    try:
        for chunk in encoder.iterencode(payload):
            size += len(chunk.encode("utf-8"))
            if size > SECTION_DATA_LIMIT:
                raise service.CurriculumError("分区页内容超过响应上限，请减少每页数量后重试", 413,
                                              "curriculum_section_limit_exceeded")
            chunks.append(chunk)
    except (TypeError, ValueError, InvalidOperation) as exc:
        raise service.CurriculumError("分区内容无法完整表示，请核对存储内容", 409,
                                      "curriculum_section_content_invalid") from exc
    return "".join(chunks)


async def _lock_version(session, user, org_id, version_id, expected_revision):
    preview = await service.repository.version(session, user, service.READ_PERMISSION, org_id, version_id)
    if preview is None:
        raise service._unavailable()
    parent = await service._curriculum(session, user, service.READ_PERMISSION, org_id, preview.curriculum_id, lock=True)
    locked = await service.repository.version(session, user, service.READ_PERMISSION, org_id, version_id, lock=True)
    if locked is None or locked.curriculum_id != parent.id or locked.revision != expected_revision:
        raise service._conflict()
    return parent, service.CurriculumVersionReference(*locked)


async def _recheck_version(session, user, org_id, parent, version):
    final = await service.repository.version(session, user, service.READ_PERMISSION, org_id, version.id, lock=True)
    if final is None or service.CurriculumVersionReference(*final) != version:
        raise service._conflict()
    final_parent = await service._curriculum(session, user, service.READ_PERMISSION, org_id, parent.id, lock=True)
    if final_parent != parent:
        raise service._conflict()


async def read_curriculum_section(session, *, current_user, org_id: UUID, version_id: UUID,
                                   expected_revision: int, section: str, page=1, page_size=20, item_id=service._UNSET,
                                   cell_id=service._UNSET, segment_id=service._UNSET, group_id=service._UNSET
                                   ) -> CurriculumSectionPage:
    """严格分区祖先白名单；先真实祖先校验再返回范围页，不声明完整图。"""
    _parameters(page, page_size, None, service._invalid)
    if type(expected_revision) is not int or expected_revision < 1 or type(section) is not str or section not in SECTION_FIELDS:
        raise service._invalid()
    ancestors = dict(item_id=item_id, cell_id=cell_id, segment_id=segment_id, group_id=group_id)
    for name, value in ancestors.items():
        if (name in SECTION_ANCESTORS[section] and not isinstance(value, UUID)
                or name not in SECTION_ANCESTORS[section] and value is not service._UNSET):
            raise service._invalid()
    await service._authorize(current_user, service.READ_PERMISSION, org_id, version_id,
                             **{flag: True for flag in SECTION_SCOPE_FLAGS[section]})
    with session.no_autoflush:
        parent, version = await _lock_version(session, current_user, org_id, version_id, expected_revision)
        checked = set()
        query_kwargs = {}
        if section == "cells":
            await service._cell_item(session, current_user, service.READ_PERMISSION, org_id, version_id, item_id,
                                     max_category_nodes=SECTION_REFERENCE_LIMIT, checked_categories=checked)
            query_kwargs["item_id"] = item_id
        elif section == "segments":
            await service._segment_cell(session, current_user, service.READ_PERMISSION, org_id, version_id, item_id, cell_id,
                                         max_category_nodes=SECTION_REFERENCE_LIMIT, checked_categories=checked)
            query_kwargs["cell_id"] = cell_id
        elif section == "week_ranges":
            await service._week_range_segment(session, current_user, service.READ_PERMISSION, org_id, version_id,
                item_id, cell_id, segment_id, max_category_nodes=SECTION_REFERENCE_LIMIT, checked_categories=checked)
            query_kwargs["segment_id"] = segment_id
        elif section == "fusions":
            await service._fusion_segment(session, current_user, service.READ_PERMISSION, org_id, version_id,
                item_id, cell_id, segment_id, max_category_nodes=SECTION_REFERENCE_LIMIT, checked_categories=checked)
            query_kwargs["segment_id"] = segment_id
        elif section == "choice_members":
            await service._choice_group(session, current_user, service.READ_PERMISSION, org_id, version_id, group_id)
            query_kwargs["group_id"] = group_id
        elif section == "choice_bindings":
            await service._choice_binding_segment(session, current_user, service.READ_PERMISSION, org_id, version_id,
                item_id, cell_id, segment_id, max_category_nodes=SECTION_REFERENCE_LIMIT, checked_categories=checked)
            query_kwargs["segment_id"] = segment_id
        query, projection = {
            "chapters": (repository.chapter_page, service.CurriculumChapterReference),
            "categories": (repository.category_page, service.CurriculumCategoryReference),
            "items": (repository.item_page, service.CurriculumItemReference),
            "cells": (repository.cell_page, service.CurriculumCellReference),
            "segments": (repository.segment_page, service.CurriculumSegmentReference),
            "week_ranges": (repository.week_range_page, service.CurriculumWeekRangeReference),
            "fusions": (repository.fusion_page, service.CurriculumFusionReference),
            "choice_groups": (repository.choice_group_page, service.CurriculumChoiceGroupReference),
            "choice_members": (repository.choice_member_page, service.CurriculumChoiceMemberReference),
            "choice_bindings": (repository.choice_binding_page, service.CurriculumChoiceBindingReference),
        }[section]
        rows, total = await query(session, current_user, service.READ_PERMISSION, org_id,
                                  version_id, page=page, page_size=page_size, **query_kwargs)
        if section == "categories":
            for row in rows:
                await service._category_chain(session, current_user, service.READ_PERMISSION, org_id, version_id,
                                               row.id, checked=checked, max_nodes=SECTION_REFERENCE_LIMIT)
        elif section == "items":
            for course_id in sorted({row.course_id for row in rows}, key=str):
                await service._item_course(session, current_user, org_id, course_id)
            for category_id in sorted({row.category_id for row in rows if row.category_id is not None}, key=str):
                await service._item_category(session, current_user, service.READ_PERMISSION, org_id, version_id,
                                              category_id, checked=checked, max_nodes=SECTION_REFERENCE_LIMIT)
        elif section == "fusions":
            for row in rows:
                await service._fusion_carrier(session, current_user, service.READ_PERMISSION, org_id, version_id,
                    item_id, row.carrier_item_id, max_category_nodes=SECTION_REFERENCE_LIMIT, checked_categories=checked)
        elif section == "choice_members":
            for member_item_id in sorted({row.item_id for row in rows}, key=str):
                await service._cell_item(session, current_user, service.READ_PERMISSION, org_id, version_id, member_item_id,
                    max_category_nodes=SECTION_REFERENCE_LIMIT, checked_categories=checked)
        elif section == "choice_bindings":
            for row in rows:
                await service._choice_binding_group(session, current_user, service.READ_PERMISSION, org_id, version_id, row.group_id)
        items = tuple(projection(*row) for row in rows)
        canonical = _canonical_page(version, items, total, page, page_size, section=section)
        await _recheck_version(session, current_user, org_id, parent, version)
        return CurriculumSectionPage(version, section, items, total, page, page_size, "scope_filtered", canonical)
