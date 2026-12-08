"""当前权限可见的有界选择列表；不代表完整方案或跨请求快照。"""

from dataclasses import dataclass
from typing import Generic, TypeVar
from uuid import UUID

from . import curriculum_service as curricula
from . import training_direction_service as directions
from .curriculum_query_repository import repository

T = TypeVar("T")


@dataclass(frozen=True)
class CurriculumSelectionPage(Generic[T]):
    """仅当前权限过滤后的分页；items也是不可变最小投影。"""
    items: tuple[T, ...]
    total: int
    page: int
    page_size: int


def _parameters(page, page_size, q, invalid):
    if (type(page) is not int or page < 1 or type(page_size) is not int or not 1 <= page_size <= 100
            or (page - 1) * page_size > 9223372036854775807):
        raise invalid()
    if q is not None:
        if not isinstance(q, str) or len(q) > 100 or "\x00" in q:
            raise invalid()
        try:
            q.encode("utf-8")
        except UnicodeEncodeError:
            raise invalid() from None


async def list_training_directions(session, *, current_user, org_id: UUID, major_id: UUID,
                                   page=1, page_size=20, q=None, is_active=None
                                   ) -> CurriculumSelectionPage[directions.TrainingDirectionReference]:
    _parameters(page, page_size, q, directions._invalid)
    if is_active is not None and type(is_active) is not bool:
        raise directions._invalid()
    await directions._authorize(current_user, directions.READ_PERMISSION, org_id, major_id)
    with session.no_autoflush:
        major = await directions._major(session, current_user, directions.READ_PERMISSION, org_id, major_id)
        rows, total = await repository.directions(
            session, current_user, directions.READ_PERMISSION, org_id, major_id,
            page=page, page_size=page_size, q=q, is_active=is_active)
        return CurriculumSelectionPage(tuple(directions.TrainingDirectionReference(*row, major.is_active)
                                             for row in rows), total, page, page_size)


async def list_curricula(session, *, current_user, org_id: UUID, direction_id: UUID,
                         page=1, page_size=20, q=None
                         ) -> CurriculumSelectionPage[curricula.CurriculumReference]:
    _parameters(page, page_size, q, curricula._invalid)
    await curricula._authorize(current_user, curricula.READ_PERMISSION, org_id, direction_id)
    with session.no_autoflush:
        await directions.read_training_direction(session, current_user=current_user, org_id=org_id,
                                                  direction_id=direction_id)
        rows, total = await repository.curricula(session, current_user, curricula.READ_PERMISSION,
                                                org_id, direction_id, page=page, page_size=page_size, q=q)
        return CurriculumSelectionPage(tuple(curricula.CurriculumReference(*row) for row in rows),
                                       total, page, page_size)


async def list_curriculum_versions(session, *, current_user, org_id: UUID, curriculum_id: UUID,
                                   page=1, page_size=20, q=None
                                   ) -> CurriculumSelectionPage[curricula.CurriculumVersionReference]:
    _parameters(page, page_size, q, curricula._invalid)
    with session.no_autoflush:
        await curricula.read_curriculum(session, current_user=current_user, org_id=org_id,
                                        curriculum_id=curriculum_id)
        rows, total = await repository.versions(session, current_user, curricula.READ_PERMISSION,
                                               org_id, curriculum_id, page=page, page_size=page_size, q=q)
        return CurriculumSelectionPage(tuple(curricula.CurriculumVersionReference(*row) for row in rows),
                                       total, page, page_size)
