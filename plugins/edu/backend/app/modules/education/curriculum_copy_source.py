"""完整草稿源读取；SQL归Repository，当前入口无目标写入/提交/回滚。"""
from uuid import UUID

from app.auth.scope_filters import resolve_effective_data_scope

from . import curriculum_service as service
from .curriculum_copy_types import CurriculumSourceBundle, SOURCE_TABLES

COPY_SOURCE_LIMIT = 10000


def _structure():
    return service.CurriculumError("方案源内容关联或结构不一致，请先修订源草稿", 409,
                                   "curriculum_copy_structure_conflict")


def _require(condition):
    if not condition:
        raise _structure()


def _extension(value):
    if type(value) is not dict or value != {}:
        raise service.CurriculumError("方案源含尚不支持复制的扩展内容", 409,
                                      "curriculum_copy_extension_unsupported")


def _unique(rows, *fields):
    keys = [tuple(getattr(row, field) for field in fields) for row in rows]
    _require(len(keys) == len(set(keys)))


def _acyclic(graph):
    """迭代拓扑检查，支持深链/多承载边，不依赖Python递归深度。"""
    indegree = dict.fromkeys(graph, 0)
    for targets in graph.values():
        for target in targets:
            _require(target in graph)
            indegree[target] += 1
    ready = [node for node, count in indegree.items() if count == 0]
    visited = 0
    while ready:
        node = ready.pop()
        visited += 1
        for target in graph[node]:
            indegree[target] -= 1
            if indegree[target] == 0:
                ready.append(target)
    _require(visited == len(graph))


def validate_source_structure(bundle):
    """纯结构校验；不提供权限或外部引用启用保证，供后续纯计划复用。"""
    v = bundle.version
    indexes = {}
    for key, _, _ in SOURCE_TABLES:
        rows = getattr(bundle, key)
        _unique(rows, "id")
        for row in rows:
            _require(isinstance(row.id, UUID) and row.org_id == v.org_id and row.version_id == v.id)
        indexes[key] = {row.id: row for row in rows}
    _require(v.curriculum_id == bundle.curriculum.id and v.org_id == bundle.curriculum.org_id)
    try:
        service._header(v.title, v.semester_count, v.duration_years, v.formulation_date)
        service._text(v.direction_name_snapshot, 128)
        for row in bundle.chapters:
            service._text(row.chapter_no, 64)
            _require(row.section_key in service.CHAPTER_SECTIONS)
            service._chapter_values(row.title, row.body_text, row.sort_no)
        for row in bundle.categories:
            service._text(row.category_no, 64)
            service._category_values(row.category_name, row.sort_no)
            _require(row.parent_id is None or row.parent_id in indexes["categories"])
        _acyclic({row.id: (() if row.parent_id is None else (row.parent_id,)) for row in bundle.categories})
        for row in bundle.items:
            service._text(row.item_no, 64)
            service._text(row.course_name_snapshot, 128)
            _require(isinstance(row.course_id, UUID))
            _require(row.category_id is None or row.category_id in indexes["categories"])
            service._item_values(row.total_hours, row.credits, row.sort_no, row.theory_hours, row.practice_hours)
            service._item_requirements(row.course_nature_code, row.content_text, row.assessment_text)
        for row in bundle.cells:
            _require(row.item_id in indexes["items"] and row.semester_limit == v.semester_count
                     and type(row.semester_no) is int and 1 <= row.semester_no <= v.semester_count)
            service._cell_values(row.semantic_code, row.annotation_text)
        for row in bundle.segments:
            cell = indexes["cells"].get(row.cell_id)
            _require(cell is not None and cell.semantic_code == row.cell_semantic_code == "value")
            service._text(row.segment_no, 64)
            service._segment_values(row.planned_total_hours, row.sort_no, row.implementation_form_code,
                                    row.weekly_quantity, row.weekly_unit_code, row.practice_weeks,
                                    row.practice_hours_per_week)
        for row in bundle.week_ranges:
            segment = indexes["segments"].get(row.segment_id)
            _require(segment is not None and segment.implementation_form_code == row.segment_form_code
                     and row.segment_form_code in {"weekly", "concentrated_practice"})
            service._week_range_values(row.start_week, row.end_week)
            service._week_pattern(row.week_pattern_code)
        graph = {row.id: set() for row in bundle.items}
        for row in bundle.fusions:
            segment = indexes["segments"].get(row.segment_id)
            _require(segment is not None and segment.implementation_form_code == row.segment_form_code == "activity_fusion")
            service._fusion_values(row.carrier_item_id, row.counting_rule_code,
                                   row.credit_counting_rule_code, row.activity_requirements_text)
            if row.carrier_item_id is not None:
                _require(row.carrier_item_id in indexes["items"])
                graph[indexes["cells"][segment.cell_id].item_id].add(row.carrier_item_id)
        _acyclic(graph)
        for row in bundle.choice_groups:
            service._text(row.group_no, 64)
            service._choice_group_values(row.group_name, row.min_item_count, row.min_hours,
                                        row.min_credits, row.arrangement_text, row.sort_no)
        for row in bundle.choice_members:
            _require(row.group_id in indexes["choice_groups"] and row.item_id in indexes["items"])
            service._choice_member_values(row.is_active, row.sort_no)
        for row in bundle.choice_bindings:
            segment = indexes["segments"].get(row.segment_id)
            _require(segment is not None and segment.implementation_form_code == row.segment_form_code == "choice")
            _require(row.group_id is None or row.group_id in indexes["choice_groups"])
        for key, fields in (
            ("chapters", ("chapter_no",)), ("categories", ("category_no",)),
            ("items", ("item_no",)), ("cells", ("item_id", "semester_no")),
            ("segments", ("segment_no",)), ("week_ranges", ("segment_id",)),
            ("fusions", ("segment_id",)), ("choice_groups", ("group_no",)),
            ("choice_members", ("group_id", "item_id")), ("choice_bindings", ("segment_id",)),
        ):
            _unique(getattr(bundle, key), *fields)
    except service.CurriculumError as exc:
        if exc.reason_key == "curriculum_copy_structure_conflict":
            raise
        raise _structure() from exc


async def read_curriculum_copy_source(session, *, current_user, org_id, source_version_id,
                                      expected_source_revision):
    """固定list权限的完整源读包；不把可见子集当全量，不授予复制写权限。"""
    await service._authorize(current_user, service.READ_PERMISSION, org_id, source_version_id)
    if resolve_effective_data_scope(current_user, service.READ_PERMISSION) not in {"all", "organization", "department"}:
        raise service.CurriculumError("读取完整源内容需要完整组织数据范围", 403,
                                      "curriculum_copy_scope_required")
    await service._authorize(current_user, service.READ_PERMISSION, org_id, source_version_id,
        chapters=True, categories=True, items=True, cells=True, segments=True, week_ranges=True,
        fusions=True, choice_groups=True, choice_members=True, choice_bindings=True)
    service._clean(session)
    if type(expected_source_revision) is not int or expected_source_revision < 1:
        raise service._invalid()
    with session.no_autoflush:
        old = await service.repository.version(session, current_user, service.READ_PERMISSION, org_id, source_version_id)
        if old is None:
            raise service._unavailable()
        parent = await service._curriculum(session, current_user, service.READ_PERMISSION, org_id,
                                           old.curriculum_id, lock=True)
        locked = await service.repository.version(session, current_user, service.READ_PERMISSION, org_id,
                                                   source_version_id, lock=True)
        if locked is None:
            raise service._unavailable()
        if locked.curriculum_id != parent.id:
            raise service._conflict()
        if locked.status_code != "draft":
            raise service.CurriculumError("此方案版本不可复制，请选择草稿", 409, "curriculum_version_locked")
        if locked.revision != expected_source_revision:
            raise service._conflict()
        extension = await service.repository.copy_source_extension(
            session, current_user, service.READ_PERMISSION, org_id, source_version_id)
        if extension is None:
            raise service._unavailable()
        _extension(extension.flex_form)
        contents = {}
        count = 0
        for key, _, projection in SOURCE_TABLES:
            rows = await service.repository.copy_source_rows(session, current_user, service.READ_PERMISSION,
                org_id, source_version_id, key, limit=COPY_SOURCE_LIMIT - count + 1)
            count += len(rows)
            if count > COPY_SOURCE_LIMIT:
                raise service.CurriculumError("方案源内容超过单次处理上限", 409, "curriculum_copy_limit_exceeded")
            for row in rows:
                _extension(row.flex_form)
            contents[key] = tuple(projection(**{field: getattr(row, field) for field in projection._fields})
                                  for row in rows)
        bundle = CurriculumSourceBundle(parent, service.CurriculumVersionReference(*locked), **contents)
        validate_source_structure(bundle)
        for course_id in sorted({row.course_id for row in bundle.items}, key=str):
            await service._item_course(session, current_user, org_id, course_id)
        final = await service.repository.version(session, current_user, service.READ_PERMISSION, org_id,
                                                  source_version_id, lock=True)
        if final is None or final != locked:
            raise service._conflict()
        return bundle
