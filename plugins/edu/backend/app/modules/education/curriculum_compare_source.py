"""同事务受控读取同方案双草稿；不写入或清理调用者事务。"""
from dataclasses import dataclass

from app.auth.scope_filters import resolve_effective_data_scope

from . import curriculum_service as service
from .curriculum_copy_source import read_curriculum_copy_source
from .curriculum_copy_types import CurriculumSourceBundle


@dataclass(frozen=True)
class CurriculumComparisonSources:
    """左右保持请求顺序；仅在本次读取事务内供受控比较使用。"""
    left: CurriculumSourceBundle
    right: CurriculumSourceBundle


async def read_curriculum_comparison_sources(session, *, current_user, org_id,
                                             left_version_id, expected_left_revision,
                                             right_version_id, expected_right_revision):
    """共同方案锁→UUID升序双版本锁→完整源读→双头/共同身份重验。"""
    for identifier in (left_version_id, right_version_id):
        await service._authorize(current_user, service.READ_PERMISSION, org_id, identifier)
    if (left_version_id == right_version_id
            or any(type(value) is not int or value < 1
                   for value in (expected_left_revision, expected_right_revision))):
        raise service._invalid()
    if resolve_effective_data_scope(current_user, service.READ_PERMISSION) not in {
            "all", "organization", "department"}:
        raise service.CurriculumError("读取完整源内容需要完整组织数据范围", 403,
                                      "curriculum_copy_scope_required")
    await service._authorize(current_user, service.READ_PERMISSION, org_id, left_version_id,
        chapters=True, categories=True, items=True, cells=True, segments=True, week_ranges=True,
        fusions=True, choice_groups=True, choice_members=True, choice_bindings=True)
    service._clean(session)
    expected = {left_version_id: expected_left_revision, right_version_id: expected_right_revision}
    ordered = sorted(expected, key=lambda identifier: identifier.int)
    with session.no_autoflush:
        initial = {}
        for identifier in ordered:
            row = await service.repository.version(
                session, current_user, service.READ_PERMISSION, org_id, identifier)
            if row is None:
                raise service._unavailable()
            initial[identifier] = row
        curriculum_id = initial[ordered[0]].curriculum_id
        if initial[ordered[1]].curriculum_id != curriculum_id:
            raise service._unavailable()
        parent = await service._curriculum(
            session, current_user, service.READ_PERMISSION, org_id, curriculum_id, lock=True)
        locked = {}
        for identifier in ordered:
            row = await service.repository.version(
                session, current_user, service.READ_PERMISSION, org_id, identifier, lock=True)
            if row is None:
                raise service._unavailable()
            if row.curriculum_id != parent.id or row.org_id != org_id:
                raise service._conflict()
            if row.status_code != "draft":
                raise service.CurriculumError("方案比较仅支持草稿版本", 409, "curriculum_version_locked")
            if row.revision != expected[identifier]:
                raise service._conflict()
            locked[identifier] = row
        bundles = {}
        for identifier in ordered:
            bundle = await read_curriculum_copy_source(
                session, current_user=current_user, org_id=org_id, source_version_id=identifier,
                expected_source_revision=expected[identifier])
            if (bundle.curriculum != parent
                    or bundle.version != service.CurriculumVersionReference(*locked[identifier])):
                raise service._conflict()
            bundles[identifier] = bundle
        for identifier in ordered:
            final = await service.repository.version(
                session, current_user, service.READ_PERMISSION, org_id, identifier, lock=True)
            if final is None or final != locked[identifier]:
                raise service._conflict()
        final_parent = await service._curriculum(
            session, current_user, service.READ_PERMISSION, org_id, curriculum_id, lock=True)
        if final_parent != parent:
            raise service._conflict()
        return CurriculumComparisonSources(bundles[left_version_id], bundles[right_version_id])
