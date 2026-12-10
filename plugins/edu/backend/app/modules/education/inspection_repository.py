"""迎检资料数据访问：只在本层写 SQL/ORM。"""

from uuid import UUID

from sqlalchemy import func, or_
from sqlmodel import select

from .evaluation_support import parse_uuid
from .inspection_models import (
    EduInspectionIndicator,
    EduInspectionMaterial,
    EduInspectionTask,
    EduInspectionTemplate,
)


class InspectionRepository:
    async def add(self, session, row):
        session.add(row)
        await session.flush()
        return row

    # ───────── 模板 ─────────
    async def templates(self, session) -> list[EduInspectionTemplate]:
        return list(
            (
                await session.exec(
                    select(EduInspectionTemplate)
                    .where(EduInspectionTemplate.deleted_at.is_(None))
                    .order_by(EduInspectionTemplate.created_at)
                )
            ).all()
        )

    async def template(self, session, template_id: UUID, *, lock: bool = False):
        query = select(EduInspectionTemplate).where(
            EduInspectionTemplate.id == template_id,
            EduInspectionTemplate.deleted_at.is_(None),
        )
        return (await session.exec(query.with_for_update() if lock else query)).first()

    async def indicators(self, session, template_ids: list[UUID]) -> dict[UUID, list[EduInspectionIndicator]]:
        if not template_ids:
            return {}
        result: dict[UUID, list[EduInspectionIndicator]] = {item: [] for item in template_ids}
        rows = (
            await session.exec(
                select(EduInspectionIndicator)
                .where(
                    EduInspectionIndicator.template_id.in_(template_ids),
                    EduInspectionIndicator.deleted_at.is_(None),
                )
                .order_by(EduInspectionIndicator.level_no, EduInspectionIndicator.sort_no, EduInspectionIndicator.created_at)
            )
        ).all()
        for row in rows:
            result.setdefault(row.template_id, []).append(row)
        return result

    async def indicator(self, session, indicator_id: UUID):
        return await session.get(EduInspectionIndicator, indicator_id)

    async def delete_indicators(self, session, template_id: UUID) -> None:
        rows = (
            await session.exec(
                select(EduInspectionIndicator).where(EduInspectionIndicator.template_id == template_id)
            )
        ).all()
        for row in rows:
            await session.delete(row)

    # ───────── 任务 ─────────
    async def task_sequence(self, session, prefix: str) -> int:
        return int(
            (
                await session.exec(
                    select(func.count())
                    .select_from(EduInspectionTask)
                    .where(EduInspectionTask.task_no.like(f"{prefix}%"))
                )
            ).one()
        )

    async def task(self, session, task_id: UUID, *, lock: bool = False):
        query = select(EduInspectionTask).where(
            EduInspectionTask.id == task_id,
            EduInspectionTask.deleted_at.is_(None),
        )
        return (await session.exec(query.with_for_update() if lock else query)).first()

    async def list_tasks(self, session, params):
        conditions = [EduInspectionTask.deleted_at.is_(None)]
        if getattr(params, "status", None):
            conditions.append(EduInspectionTask.status_code == params.status)
        if getattr(params, "inspection_type", None):
            conditions.append(EduInspectionTask.inspection_type_code == params.inspection_type)
        keyword = (getattr(params, "keyword", None) or "").strip()
        if keyword:
            like = f"%{keyword}%"
            conditions.append(
                or_(
                    EduInspectionTask.task_no.ilike(like),
                    EduInspectionTask.name.ilike(like),
                    EduInspectionTask.issuer.ilike(like),
                    EduInspectionTask.owner_name.ilike(like),
                )
            )
        query = select(EduInspectionTask).where(*conditions)
        total = (await session.exec(select(func.count()).select_from(query.subquery()))).one()
        rows = (
            await session.exec(
                query.order_by(EduInspectionTask.created_at.desc())
                .offset((params.page - 1) * params.page_size)
                .limit(params.page_size)
            )
        ).all()
        return list(rows), int(total)

    async def task_status_counts(self, session) -> dict[str, int]:
        rows = (
            await session.exec(
                select(EduInspectionTask.status_code, func.count())
                .where(EduInspectionTask.deleted_at.is_(None))
                .group_by(EduInspectionTask.status_code)
            )
        ).all()
        return {code: int(count) for code, count in rows}

    # ───────── 材料 ─────────
    async def materials(self, session, task_ids: list[UUID]) -> dict[UUID, list[EduInspectionMaterial]]:
        if not task_ids:
            return {}
        result: dict[UUID, list[EduInspectionMaterial]] = {item: [] for item in task_ids}
        rows = (
            await session.exec(
                select(EduInspectionMaterial)
                .where(EduInspectionMaterial.task_id.in_(task_ids))
                .order_by(EduInspectionMaterial.sort_no, EduInspectionMaterial.created_at)
            )
        ).all()
        for row in rows:
            result.setdefault(row.task_id, []).append(row)
        return result

    async def material(self, session, material_id: UUID):
        return await session.get(EduInspectionMaterial, material_id)

    async def material_count(self, session, task_id: UUID) -> int:
        return int(
            (
                await session.exec(
                    select(func.count()).select_from(EduInspectionMaterial).where(EduInspectionMaterial.task_id == task_id)
                )
            ).one()
        )

    async def missing_material_count(self, session) -> int:
        return int(
            (
                await session.exec(
                    select(func.count())
                    .select_from(EduInspectionMaterial)
                    .join(EduInspectionTask, EduInspectionTask.id == EduInspectionMaterial.task_id)
                    .where(
                        EduInspectionMaterial.status_code == "missing",
                        EduInspectionTask.deleted_at.is_(None),
                        EduInspectionTask.status_code != "archived",
                    )
                )
            ).one()
        )


inspection_repository = InspectionRepository()
