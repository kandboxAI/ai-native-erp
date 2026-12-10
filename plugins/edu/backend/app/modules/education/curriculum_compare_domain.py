"""完整草稿纯内容比较；不提供授权、历史来源或跨事务可信性。"""
from dataclasses import dataclass, fields
from datetime import date
from decimal import Decimal
from functools import cache
import json
from types import UnionType
from typing import get_args, get_origin, get_type_hints
from uuid import UUID

from . import curriculum_service as service
from .curriculum_compare_source import CurriculumComparisonSources
from .curriculum_copy_plan import INTERNAL_REFERENCES, _validate_input
from .curriculum_copy_source import COPY_SOURCE_LIMIT, _require
from .curriculum_copy_types import CurriculumSourceBundle, SOURCE_TABLES

OUTPUT_LIMIT = 1048576
CORRESPONDENCE_LIMIT = 10000
CURRICULUM_FIELDS = ("id", "org_id", "direction_id", "curriculum_no")
VERSION_FIELDS = ("title", "direction_name_snapshot", "semester_count", "duration_years",
                  "formulation_date", "status_code", "is_internal_demo")
VERSION_HEADER_FIELDS = ("id", "org_id", "curriculum_id", "version_no", "revision", *VERSION_FIELDS)
# Explicit allowlist. Future projection/model fields require review and coverage tests.
CONTENT_FIELDS = {
    "chapters": ("chapter_no", "section_key", "title", "body_text", "sort_no"),
    "categories": ("parent_id", "category_no", "category_name", "sort_no"),
    "items": ("item_no", "course_id", "course_name_snapshot", "total_hours", "credits", "sort_no",
              "course_nature_code", "content_text", "assessment_text", "category_id", "theory_hours", "practice_hours"),
    "cells": ("item_id", "semester_no", "semantic_code", "annotation_text", "semester_limit"),
    "segments": ("cell_id", "segment_no", "planned_total_hours", "sort_no", "implementation_form_code",
                 "weekly_quantity", "weekly_unit_code", "practice_weeks", "practice_hours_per_week", "cell_semantic_code"),
    "week_ranges": ("segment_id", "start_week", "end_week", "week_pattern_code", "segment_form_code"),
    "fusions": ("segment_id", "carrier_item_id", "counting_rule_code", "credit_counting_rule_code",
                "activity_requirements_text", "segment_form_code"),
    "choice_groups": ("group_no", "group_name", "min_item_count", "min_hours", "min_credits", "arrangement_text", "sort_no"),
    "choice_members": ("group_id", "item_id", "is_active", "sort_no"),
    "choice_bindings": ("segment_id", "group_id", "segment_form_code"),
}
EXCLUSIONS = ("audit_fields", "common_curriculum_flex_form", "current_masterdata_names",
              "copy_history", "approval_and_execution_evidence")


@dataclass(frozen=True)
class CompareCorrespondence:
    table_key: str
    left_id: UUID
    right_id: UUID


@dataclass(frozen=True)
class FieldChange:
    field: str
    left: object
    right: object


@dataclass(frozen=True)
class UnresolvedField:
    field: str
    target_table: str
    left_id: UUID
    right_id: UUID


@dataclass(frozen=True)
class ComparisonRow:
    left_id: UUID | None
    right_id: UUID | None
    outcome: str
    changed_fields: tuple[FieldChange, ...] = ()
    unresolved_fields: tuple[UnresolvedField, ...] = ()
    content: tuple[tuple[str, object], ...] = ()


@dataclass(frozen=True)
class ComparisonTable:
    table_key: str
    rows: tuple[ComparisonRow, ...]


@dataclass(frozen=True)
class ComparisonCounts:
    equal: int
    changed: int
    unresolved: int
    left_only: int
    right_only: int
    unresolved_field_count: int


@dataclass(frozen=True)
class ComparisonResult:
    curriculum: service.CurriculumReference
    left_version: service.CurriculumVersionReference
    right_version: service.CurriculumVersionReference
    correspondences: tuple[CompareCorrespondence, ...]
    version_changes: tuple[FieldChange, ...]
    tables: tuple[ComparisonTable, ...]
    counts: ComparisonCounts
    content_equal: bool | None
    exclusions: tuple[str, ...]
    canonical_json: str


def _mapping_error():
    return service.CurriculumError("比较对应关系无效，请重新选择", 422,
                                   "curriculum_compare_correspondence_invalid")


@cache
def _annotations(cls):
    return tuple((name, get_args(annotation) if get_origin(annotation) is UnionType else (annotation,))
                 for name, annotation in get_type_hints(cls).items())


def _strict_record(record, cls, model):
    """Pure inputs must have projection types, never coercible floats/strings/bools."""
    for name, allowed in _annotations(cls):
        value = getattr(record, name)
        _require(type(value) in allowed)
        if type(value) is str:
            limit = getattr(model.__table__.columns[name].type, "length", None)
            _require(limit is None or len(value) <= limit)
            try:
                value.encode("utf-8")
            except UnicodeError:
                _require(False)


def _validate(sources):
    _require(type(sources) is CurriculumComparisonSources)
    for bundle in (sources.left, sources.right):
        _require(type(bundle) is CurriculumSourceBundle)
        _require(type(bundle.curriculum) is service.CurriculumReference
                 and type(bundle.version) is service.CurriculumVersionReference)
        _strict_record(bundle.curriculum, service.CurriculumReference, service.EduCurriculum)
        _strict_record(bundle.version, service.CurriculumVersionReference, service.EduCurriculumVersion)
        count = 0
        for key, model, projection in SOURCE_TABLES:
            rows = getattr(bundle, key)
            _require(type(rows) is tuple)
            count += len(rows)
            if count > COPY_SOURCE_LIMIT:
                raise service.CurriculumError("方案源内容超过单次处理上限", 409, "curriculum_copy_limit_exceeded")
            for row in rows:
                _require(type(row) is projection)
                _strict_record(row, projection, model)
        _validate_input(bundle)
    _require(sources.left.curriculum == sources.right.curriculum)
    _require(sources.left.version.id != sources.right.version.id)


def _scalar(value):
    if isinstance(value, UUID):
        return str(value)
    if type(value) is Decimal:
        return format(value, ".2f")
    if type(value) is date:
        return value.isoformat()
    return value


class _Writer:
    """Charge each encoded chunk before retaining it; never serialize a whole graph."""
    def __init__(self):
        self.parts = []
        self.size = 0
        self.encoder = json.JSONEncoder(ensure_ascii=False, separators=(",", ":"), allow_nan=False,
                                        default=_scalar)

    def raw(self, chunk):
        self.size += len(chunk.encode("utf-8"))
        if self.size > OUTPUT_LIMIT:
            raise service.CurriculumError("比较结果超过单次输出上限", 409,
                                           "curriculum_compare_output_limit_exceeded")
        self.parts.append(chunk)

    def value(self, value):
        for chunk in self.encoder.iterencode(value):
            self.raw(chunk)


def _record(record):
    return {field.name: getattr(record, field.name) for field in fields(record)}


def _row_json(row):
    value = dict(left_id=row.left_id, right_id=row.right_id, outcome=row.outcome)
    if row.changed_fields:
        value["changed_fields"] = [_record(change) for change in row.changed_fields]
    if row.unresolved_fields:
        value["unresolved_fields"] = [_record(change) for change in row.unresolved_fields]
    if row.content:
        value["content"] = dict(row.content)
    return value


def compare_curriculum_sources(sources: CurriculumComparisonSources, *, correspondences=()) -> ComparisonResult:
    """Internal pure kernel. Authorized service must reread both sources in its transaction."""
    if type(correspondences) is not tuple or len(correspondences) > CORRESPONDENCE_LIMIT:
        raise _mapping_error()
    _validate(sources)
    left, right = sources.left, sources.right
    indexes = [{key: {row.id: row for row in getattr(bundle, key)} for key, _, _ in SOURCE_TABLES}
               for bundle in (left, right)]
    forward = {key: {} for key, _, _ in SOURCE_TABLES}
    reverse = {key: {} for key, _, _ in SOURCE_TABLES}
    for pair in correspondences:
        if (type(pair) is not CompareCorrespondence or type(pair.table_key) is not str
                or pair.table_key not in forward or type(pair.left_id) is not UUID or type(pair.right_id) is not UUID):
            raise _mapping_error()
        key, a, b = pair.table_key, pair.left_id, pair.right_id
        if a not in indexes[0][key] or b not in indexes[1][key] or a in forward[key] or b in reverse[key]:
            raise _mapping_error()
        forward[key][a], reverse[key][b] = b, a
    ordered_pairs = tuple(CompareCorrespondence(key, a, b) for key, _, _ in SOURCE_TABLES
                          for a, b in sorted(forward[key].items(), key=lambda pair: (pair[0].int, pair[1].int)))
    version_changes = tuple(FieldChange(name, getattr(left.version, name), getattr(right.version, name))
                            for name in VERSION_FIELDS if getattr(left.version, name) != getattr(right.version, name))
    writer = _Writer()
    writer.raw('{"curriculum":')
    writer.value({name: getattr(left.curriculum, name) for name in CURRICULUM_FIELDS})
    for key, value in (("left_version", left.version), ("right_version", right.version)):
        writer.raw(',"' + key + '":')
        writer.value({name: getattr(value, name) for name in VERSION_HEADER_FIELDS})
    writer.raw(',"correspondences":[')
    for number, pair in enumerate(ordered_pairs):
        if number:
            writer.raw(',')
        writer.value(_record(pair))
    writer.raw('],"version_changes":')
    writer.value([_record(change) for change in version_changes])
    writer.raw(',"tables":[')
    counters = dict(equal=0, changed=0, unresolved=0, left_only=0, right_only=0, unresolved_field_count=0)
    tables = []
    for table_number, (key, _, _) in enumerate(SOURCE_TABLES):
        if table_number:
            writer.raw(',')
        writer.raw('{"table_key":')
        writer.value(key)
        writer.raw(',"rows":[')
        rows = []

        def emit(row):
            if rows:
                writer.raw(',')
            writer.value(_row_json(row))
            rows.append(row)
            counters[row.outcome] += 1
            counters["unresolved_field_count"] += len(row.unresolved_fields)

        references = dict(INTERNAL_REFERENCES[key])
        for a, b in sorted(forward[key].items(), key=lambda pair: (pair[0].int, pair[1].int)):
            changes, unresolved = [], []
            for name in CONTENT_FIELDS[key]:
                av, bv = getattr(indexes[0][key][a], name), getattr(indexes[1][key][b], name)
                if name in references and av is not None and bv is not None:
                    target = references[name]
                    if av not in forward[target] or bv not in reverse[target]:
                        unresolved.append(UnresolvedField(name, target, av, bv))
                    elif forward[target][av] != bv:
                        changes.append(FieldChange(name, av, bv))
                elif av != bv:
                    changes.append(FieldChange(name, av, bv))
            outcome = "changed" if changes else "unresolved" if unresolved else "equal"
            emit(ComparisonRow(a, b, outcome, tuple(changes), tuple(unresolved)))
        for side, mapped, outcome in ((0, forward[key], "left_only"), (1, reverse[key], "right_only")):
            for identifier in sorted(indexes[side][key].keys() - mapped.keys(), key=lambda value: value.int):
                row = indexes[side][key][identifier]
                emit(ComparisonRow(identifier if side == 0 else None, identifier if side == 1 else None,
                    outcome, content=tuple((name, getattr(row, name)) for name in CONTENT_FIELDS[key])))
        tables.append(ComparisonTable(key, tuple(rows)))
        writer.raw(']}')
    content_equal = (False if version_changes or counters["changed"] or counters["left_only"] or counters["right_only"]
                     else None if counters["unresolved_field_count"] else True)
    counts = ComparisonCounts(**counters)
    writer.raw('],"counts":')
    writer.value(counters)
    writer.raw(',"content_equal":')
    writer.value(content_equal)
    writer.raw(',"exclusions":')
    writer.value(EXCLUSIONS)
    writer.raw('}')
    return ComparisonResult(left.curriculum, left.version, right.version, ordered_pairs, version_changes,
                            tuple(tables), counts, content_equal, EXCLUSIONS, ''.join(writer.parts))
