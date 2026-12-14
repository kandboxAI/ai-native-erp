"""完整草稿复制的内部事务动作；不接受调用者图或跨事务计划。"""
from dataclasses import dataclass

from app.auth.scope_filters import resolve_effective_data_scope

from . import curriculum_service as service
from .curriculum_copy_plan import CopyIdMap, build_curriculum_copy_plan


@dataclass(frozen=True)
class CurriculumCopyResult:
    version: service.CurriculumVersionReference
    id_maps: tuple[CopyIdMap, ...]


async def _new_references(session, user, org_id, bundle):
    await service.validate_training_direction_for_new_reference(
        session, current_user=user, org_id=org_id, direction_id=bundle.curriculum.direction_id, lock=True)
    for course_id in sorted({row.course_id for row in bundle.items}, key=str):
        await service._item_course(session, user, org_id, course_id, new=True)
    # Explicit selection policies match ordinary creates; None never adds a default.
    for rows, field, validate in (
        (bundle.items, "course_nature_code", service._new_course_nature),
        (bundle.cells, "semantic_code", service._new_cell_semantic),
        (bundle.segments, "implementation_form_code", service._new_implementation_form),
        (bundle.segments, "weekly_unit_code", service._new_weekly_unit),
        (bundle.week_ranges, "week_pattern_code", service._new_week_pattern),
        (bundle.fusions, "counting_rule_code", service._new_fusion_rule),
        (bundle.fusions, "credit_counting_rule_code", service._new_fusion_credit_rule),
    ):
        for value in sorted({getattr(row, field) for row in rows if getattr(row, field) is not None}):
            await validate(session, user, value)


async def copy_curriculum_version(session, *, current_user, org_id, source_version_id,
                                  expected_source_revision, version_no):
    """全部已实现内容原子复制；成功只flush，所有失败回滚完整调用者事务。"""
    try:
        for permission in (service.READ_PERMISSION, service.CREATE_PERMISSION, service.UPDATE_PERMISSION):
            await service._authorize(current_user, permission, org_id, source_version_id,
                chapters=True, categories=True, items=True, cells=True, segments=True,
                week_ranges=True, fusions=True, choice_groups=True, choice_members=True, choice_bindings=True)
            if resolve_effective_data_scope(current_user, permission) not in {"all", "organization", "department"}:
                raise service.CurriculumError("复制完整草稿需要完整组织数据范围", 403,
                                              "curriculum_copy_scope_required")
        service._clean(session)
        number = service._text(version_no, 64)
        with session.no_autoflush:
            bundle = await service.read_curriculum_copy_source(session, current_user=current_user,
                org_id=org_id, source_version_id=source_version_id,
                expected_source_revision=expected_source_revision)
            await _new_references(session, current_user, org_id, bundle)
            plan = build_curriculum_copy_plan(bundle, version_no=number)
            await service.repository.persist_copy(session, plan, current_user.user_id)
            return CurriculumCopyResult(plan.version, plan.id_maps)
    except Exception as exc:
        await service._rollback(session, exc)
        raise
