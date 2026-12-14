"""完整草稿的纯复制计划；不提供授权、外部引用许可或持久化保证。"""
from dataclasses import dataclass, replace
from uuid import UUID

from app.framework.db.ids import uuid7

from . import curriculum_service as service
from .curriculum_copy_source import COPY_SOURCE_LIMIT, _require, _structure, validate_source_structure
from .curriculum_copy_types import CurriculumSourceBundle, SOURCE_TABLES


@dataclass(frozen=True)
class CopyIdMap:
    table_key: str
    pairs: tuple[tuple[UUID, UUID], ...]


@dataclass(frozen=True)
class CopyBatch:
    """一次可串行flush的同表子内容；分类可有多个父先子后批次。"""
    table_key: str
    rows: tuple


@dataclass(frozen=True)
class CurriculumCopyPlan:
    source_version_id: UUID
    source_revision: int
    curriculum: service.CurriculumReference
    version: service.CurriculumVersionReference
    id_maps: tuple[CopyIdMap, ...]
    batches: tuple[CopyBatch, ...]


# Explicit internal references only. External course/direction/curriculum IDs are retained.
INTERNAL_REFERENCES = {
    "chapters": (),
    "categories": (("parent_id", "categories"),),
    "items": (("category_id", "categories"),),
    "cells": (("item_id", "items"),),
    "segments": (("cell_id", "cells"),),
    "week_ranges": (("segment_id", "segments"),),
    "fusions": (("segment_id", "segments"), ("carrier_item_id", "items")),
    "choice_groups": (),
    "choice_members": (("group_id", "choice_groups"), ("item_id", "items")),
    "choice_bindings": (("segment_id", "segments"), ("group_id", "choice_groups")),
}


def _validate_input(bundle):
    _require(type(bundle) is CurriculumSourceBundle)
    _require(type(bundle.curriculum) is service.CurriculumReference
             and type(bundle.version) is service.CurriculumVersionReference)
    v, c = bundle.version, bundle.curriculum
    _require(all(isinstance(value, UUID) for value in (v.id, v.org_id, v.curriculum_id,
                                                      c.id, c.org_id, c.direction_id)))
    _require(type(v.revision) is int and v.revision > 0)
    if v.status_code != "draft":
        raise service.CurriculumError("此方案版本不可复制，请选择草稿", 409, "curriculum_version_locked")
    total = 0
    for key, _, projection in SOURCE_TABLES:
        rows = getattr(bundle, key)
        _require(type(rows) is tuple)
        total += len(rows)
        if total > COPY_SOURCE_LIMIT:
            raise service.CurriculumError("方案源内容超过单次处理上限", 409, "curriculum_copy_limit_exceeded")
        _require(all(type(row) is projection for row in rows))
    validate_source_structure(bundle)


def _category_batches(rows):
    """O(n)分层拓扑，反序输入/深链均可，父批次必须先flush。"""
    children = {}
    ready = []
    for row in rows:
        if row.parent_id is None:
            ready.append(row)
        else:
            children.setdefault(row.parent_id, []).append(row)
    while ready:
        yield CopyBatch("categories", tuple(ready))
        ready = [child for parent in ready for child in children.get(parent.id, ())]


def build_curriculum_copy_plan(bundle: CurriculumSourceBundle, *, version_no: str) -> CurriculumCopyPlan:
    """纯计划，调用者不得据此跳过同事务重新读源/权限/引用锁重验。"""
    version_no = service._text(version_no, 64)
    _validate_input(bundle)
    source = bundle.version
    # Protect known external identities too; ID generation never changes their meaning.
    reserved = {source.id, source.org_id, source.curriculum_id, bundle.curriculum.direction_id}
    reserved.update(row.id for key, _, _ in SOURCE_TABLES for row in getattr(bundle, key))
    reserved.update(row.course_id for row in bundle.items)

    def allocate():
        value = uuid7()
        if not isinstance(value, UUID) or value.version != 7 or value in reserved:
            raise _structure()
        reserved.add(value)
        return value

    target_id = allocate()
    maps = {"version": {source.id: target_id}}
    for key, _, _ in SOURCE_TABLES:
        maps[key] = {row.id: allocate() for row in getattr(bundle, key)}
    target = replace(source, id=target_id, version_no=version_no, revision=1,
                     status_code="draft", is_internal_demo=True)
    contents = {}
    for key, _, _ in SOURCE_TABLES:
        converted = []
        for row in getattr(bundle, key):
            values = dict(id=maps[key][row.id], version_id=target_id)
            for field, referenced_key in INTERNAL_REFERENCES[key]:
                old_id = getattr(row, field)
                values[field] = None if old_id is None else maps[referenced_key][old_id]
            converted.append(row._replace(**values))
        contents[key] = tuple(converted)
    # Revalidate all composite-reference consistency after remapping.
    validate_source_structure(CurriculumSourceBundle(bundle.curriculum, target, **contents))
    batches = []
    for key in ("chapters", "choice_groups", "categories", "items", "cells", "segments",
                "week_ranges", "fusions", "choice_members", "choice_bindings"):
        if key == "categories":
            batches.extend(_category_batches(contents[key]))
        elif contents[key]:
            batches.append(CopyBatch(key, contents[key]))
    return CurriculumCopyPlan(source.id, source.revision, bundle.curriculum, target,
                              tuple(CopyIdMap(key, tuple(mapping.items())) for key, mapping in maps.items()),
                              tuple(batches))
