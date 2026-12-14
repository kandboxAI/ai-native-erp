from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import desc, func, or_, select, tuple_
from sqlmodel.ext.asyncio.session import AsyncSession

from app.auth.schemas import AuthenticatedUser
from app.auth.scope_filters import table_scope_condition
from app.framework.datetime_local import local_now
from app.modules.department.models import SysDepartment
from app.modules.organization.models import SysOrg
from app.modules.user_profile.models import SysUser

from .integration import source_condition
from .models import LogRepairOrder, LogRepairProgress
from .schemas import RepairOrderListQuery


class RepairOrderRepository:
    async def reference_for_business(self, session, order_id, conditions):
        return (await session.exec(select(LogRepairOrder).where(LogRepairOrder.id == order_id, *conditions))).scalars().first()

    async def disposal_source_progress(self, session, progress_id, order_id, org_id):
        return (await session.exec(select(LogRepairProgress).where(
            LogRepairProgress.id == progress_id, LogRepairProgress.order_id == order_id,
            LogRepairProgress.org_id == org_id, LogRepairProgress.event_type_code == "scrapped",
        ))).scalars().first()

    async def next_order_no(self, session: AsyncSession) -> str:
        prefix = f"BX-{local_now().strftime('%Y%m%d')}-"
        # 同租户同日取号串行，锁在完整建单事务提交/回滚时释放。
        await session.exec(select(func.pg_advisory_xact_lock(
            func.hashtext(func.concat(func.current_schema(), ":tkt_repair_order:", prefix))
        )))
        total = int(
            (await session.exec(select(func.count()).select_from(LogRepairOrder).where(LogRepairOrder.order_no.like(f"{prefix}%")))).scalar_one()
            or 0
        )
        return f"{prefix}{total + 1:04d}"

    async def reporter_context(self, session: AsyncSession, user_id: UUID) -> tuple[SysUser | None, str | None, str | None]:
        stmt = (
            select(SysUser, SysDepartment.department_name, SysOrg.org_name)
            .outerjoin(SysDepartment, SysDepartment.id == SysUser.department_id)
            .outerjoin(SysOrg, SysOrg.id == SysUser.org_id)
            .where(SysUser.id == user_id, SysUser.deleted_at.is_(None), SysUser.is_active.is_(True))
        )
        row = (await session.exec(stmt)).first()
        return (row[0], row[1], row[2]) if row else (None, None, None)

    async def get(self, session: AsyncSession, order_id: UUID, *, for_update: bool = False) -> LogRepairOrder | None:
        stmt = select(LogRepairOrder).where(LogRepairOrder.id == order_id)
        if for_update:
            stmt = stmt.with_for_update()
        return (await session.exec(stmt)).scalars().first()

    async def linked_states(self, session, references: list[tuple[UUID, UUID]]) -> list:
        if not references:
            return []
        return list((await session.exec(select(
            LogRepairOrder.id, LogRepairOrder.order_no, LogRepairOrder.status_code,
            LogRepairOrder.handler_name, LogRepairOrder.accepted_at, LogRepairOrder.completed_at,
            LogRepairOrder.completion_note, LogRepairOrder.expected_completed_at,
        ).where(tuple_(LogRepairOrder.id, LogRepairOrder.org_id).in_(references)))).all())

    async def list(
        self,
        session: AsyncSession,
        params: RepairOrderListQuery,
        current_user: AuthenticatedUser,
        *,
        mine: bool,
    ) -> tuple[list[LogRepairOrder], int]:
        stmt = select(LogRepairOrder)
        if mine:
            stmt = stmt.where(LogRepairOrder.reporter_user_id == current_user.user_id)
        else:
            scope = table_scope_condition(LogRepairOrder, current_user, "repair_order:list")
            if scope is not None:
                stmt = stmt.where(scope)
        if params.source_key:
            stmt = stmt.where(source_condition(params.source_key))
        if params.status_code:
            stmt = stmt.where(LogRepairOrder.status_code == params.status_code)
        if params.category_code:
            stmt = stmt.where(LogRepairOrder.category_code == params.category_code)
        if params.urgency_code:
            stmt = stmt.where(LogRepairOrder.urgency_code == params.urgency_code)
        if params.processing_mode_code:
            stmt = stmt.where(LogRepairOrder.processing_mode_code == params.processing_mode_code)
        if params.overdue is not None:
            overdue_condition = (
                LogRepairOrder.expected_completed_at.is_not(None)
                & (LogRepairOrder.expected_completed_at < local_now())
                & LogRepairOrder.status_code.not_in(("completed", "cancelled", "rejected", "scrapped"))
            )
            stmt = stmt.where(overdue_condition if params.overdue else ~overdue_condition)
        if params.keyword and params.keyword.strip():
            keyword = f"%{params.keyword.strip()}%"
            stmt = stmt.where(
                or_(
                    LogRepairOrder.order_no.ilike(keyword),
                    LogRepairOrder.device_name.ilike(keyword),
                    LogRepairOrder.location_detail.ilike(keyword),
                    LogRepairOrder.reporter_name_snapshot.ilike(keyword),
                    LogRepairOrder.handler_name.ilike(keyword),
                )
            )
        total = int((await session.exec(select(func.count()).select_from(stmt.subquery()))).scalar_one() or 0)
        rows = (
            await session.exec(
                stmt.order_by(desc(LogRepairOrder.created_at))
                .offset((params.page - 1) * params.page_size)
                .limit(params.page_size)
            )
        ).scalars().all()
        return list(rows), total

    async def progress(self, session: AsyncSession, order_id: UUID) -> list[LogRepairProgress]:
        stmt = select(LogRepairProgress).where(LogRepairProgress.order_id == order_id).order_by(LogRepairProgress.created_at)
        return list((await session.exec(stmt)).scalars().all())

    async def summary(self, session: AsyncSession, current_user: AuthenticatedUser) -> dict[str, int]:
        stmt = select(LogRepairOrder)
        scope = table_scope_condition(LogRepairOrder, current_user, "repair_order:list")
        if scope is not None:
            stmt = stmt.where(scope)
        rows = list((await session.exec(stmt)).scalars().all())
        now = local_now()
        return {
            "total": len(rows),
            "pending": sum(row.status_code == "pending" for row in rows),
            "processing": sum(row.status_code in {"processing", "outsourced"} for row in rows),
            "pending_acceptance": sum(row.status_code == "pending_acceptance" for row in rows),
            "overdue": sum(
                bool(row.expected_completed_at and row.expected_completed_at < now and row.status_code not in {"completed", "cancelled", "rejected", "scrapped"})
                for row in rows
            ),
            "completed": sum(row.status_code == "completed" for row in rows),
        }

    @staticmethod
    def add(session: AsyncSession, row):
        session.add(row)
        return row


repository = RepairOrderRepository()


def touch(row: LogRepairOrder, user_id: UUID, now: datetime | None = None) -> None:
    row.version_no += 1
    row.updated_at = now or local_now()
    row.updated_by = user_id

