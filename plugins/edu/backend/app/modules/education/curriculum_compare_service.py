"""真实双草稿只读比较；本事务重读，保留调用者事务及精确预算结果。"""
from . import curriculum_service as service
from .curriculum_compare_domain import CompareCorrespondence, ComparisonResult, compare_curriculum_sources


async def compare_curriculum_versions(session, *, current_user, org_id,
                                      left_version_id, expected_left_revision,
                                      right_version_id, expected_right_revision,
                                      correspondences: tuple[CompareCorrespondence, ...] = ()) -> ComparisonResult:
    """只接受版本/修订及内容对应ID；不接受外部源图或跨事务旧包。"""
    sources = await service.read_curriculum_comparison_sources(
        session, current_user=current_user, org_id=org_id,
        left_version_id=left_version_id, expected_left_revision=expected_left_revision,
        right_version_id=right_version_id, expected_right_revision=expected_right_revision)
    return compare_curriculum_sources(sources, correspondences=correspondences)
