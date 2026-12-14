from datetime import datetime
from uuid import UUID

from sqlalchemy import func, or_, tuple_
from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

from app.modules.department.models import SysDepartment
from app.modules.location.public import location_name_matches
from app.modules.patrol.elevator_spec import PERM_BACKFILL
from app.modules.patrol.models import PatrolElevator, PatrolElevatorDaily, PatrolPoint, PatrolRecord


def record_area_condition(area: str):
    # 已停用或软删除的地点仍保留历史打卡的归属。
    return PatrolRecord.point_id.in_(select(PatrolPoint.id).where(PatrolPoint.patrol_area_key == area))


def area_condition(model, area: str):
    return PatrolPoint.patrol_area_key == area if model is PatrolPoint else record_area_condition(area)


class PatrolRepository:
    async def location_settings(self, session, locations, *, area):
        # 调用方已按打卡权限授权这些统一位置；仅读取本业务半径和启停规则。
        # 保留删除标记用于阻止已移除的巡查点自动恢复，未关联的旧点位不参与。
        if not locations:
            return []
        return list((await session.exec(select(PatrolPoint).where(
            tuple_(PatrolPoint.location_id, PatrolPoint.org_id).in_(locations), PatrolPoint.patrol_area_key == area
        ).order_by(PatrolPoint.deleted_at.is_not(None), PatrolPoint.is_active, PatrolPoint.updated_at.desc()))).all())

    async def point_for_location(self, session, location_id, org_id, *, area, for_update=False):
        statement = select(PatrolPoint).where(
            PatrolPoint.location_id == location_id, PatrolPoint.org_id == org_id,
            PatrolPoint.patrol_area_key == area
        ).order_by(PatrolPoint.deleted_at.is_not(None), PatrolPoint.is_active, PatrolPoint.updated_at.desc()).limit(1)
        if for_update:
            statement = statement.with_for_update().execution_options(populate_existing=True)
        return (await session.exec(statement)).first()

    def add(self, session, row):
        session.add(row)

    async def point_location_exists(self, session, org_id, location_id, exclude_id=None, *, area="logistics"):
        statement = select(PatrolPoint.id).where(
            PatrolPoint.org_id == org_id, PatrolPoint.patrol_area_key == area,
            PatrolPoint.location_id == location_id, PatrolPoint.deleted_at.is_(None))
        if exclude_id:
            statement = statement.where(PatrolPoint.id != exclude_id)
        return await session.scalar(statement) is not None

    async def point(self, session: AsyncSession, point_id: UUID, conditions=(), *, for_update: bool = False):
        statement = select(PatrolPoint).where(PatrolPoint.id == point_id, *conditions)
        if for_update:
            statement = statement.with_for_update().execution_options(populate_existing=True)
        return (await session.exec(statement)).first()

    async def point_name_exists(self, session: AsyncSession, org_id: UUID, name: str, exclude_id: UUID | None = None, *, area: str = "logistics") -> bool:
        statement = select(PatrolPoint.id).where(
            PatrolPoint.org_id == org_id,
            PatrolPoint.patrol_area_key == area,
            PatrolPoint.point_name == name,
            PatrolPoint.deleted_at.is_(None),
        )
        if exclude_id:
            statement = statement.where(PatrolPoint.id != exclude_id)
        return (await session.scalar(statement)) is not None

    async def list_points(self, session: AsyncSession, query, conditions=()):
        filters = list(conditions)
        if query.keyword:
            keyword = f"%{query.keyword.strip()}%"
            filters.append(or_(
                location_name_matches(PatrolPoint.location_id, PatrolPoint.org_id, keyword),
                # 未关联的旧配置仍可按原名称找到并补关联。
                (PatrolPoint.location_id.is_(None) & PatrolPoint.point_name.ilike(keyword))))
        if query.is_active is not None:
            filters.append(PatrolPoint.is_active.is_(query.is_active))
        statement = select(PatrolPoint).where(*filters)
        total = await session.scalar(select(func.count()).select_from(PatrolPoint).where(*filters))
        rows = (
            await session.exec(
                statement.order_by(PatrolPoint.sort_no, PatrolPoint.point_name)
                .offset((query.page - 1) * query.page_size)
                .limit(query.page_size)
            )
        ).all()
        return list(rows), int(total or 0)

    async def active_points(self, session: AsyncSession, conditions=()):
        return list(
            (
                await session.exec(
                    select(PatrolPoint)
                    .where(PatrolPoint.is_active.is_(True), *conditions)
                    .order_by(PatrolPoint.sort_no, PatrolPoint.point_name)
                )
            ).all()
        )

    async def department_name(self, session: AsyncSession, department_id: UUID | None) -> str | None:
        if department_id is None:
            return None
        return await session.scalar(select(SysDepartment.department_name).where(SysDepartment.id == department_id))

    async def recent_duplicate(self, session: AsyncSession, user_id: UUID, point_id: UUID, cutoff: datetime):
        return (
            await session.exec(
                select(PatrolRecord)
                .where(
                    PatrolRecord.inspector_user_id == user_id,
                    PatrolRecord.point_id == point_id,
                    PatrolRecord.checked_at >= cutoff,
                    PatrolRecord.id.not_in(select(PatrolElevatorDaily.record_id)),
                )
                .order_by(PatrolRecord.checked_at.desc())
                .limit(1)
            )
        ).first()

    async def record(self, session: AsyncSession, record_id: UUID, conditions=()):
        return (
            await session.exec(select(PatrolRecord).where(PatrolRecord.id == record_id, *conditions))
        ).first()

    async def list_records(
        self,
        session: AsyncSession,
        query,
        conditions=(),
        *,
        inspector_user_id: UUID | None = None,
        start_at: datetime | None = None,
        end_at: datetime | None = None,
    ):
        filters = list(conditions)
        if inspector_user_id:
            filters.append(PatrolRecord.inspector_user_id == inspector_user_id)
        if query.keyword:
            keyword = f"%{query.keyword.strip()}%"
            filters.append(
                or_(
                    PatrolRecord.point_name_snapshot.ilike(keyword),
                    PatrolRecord.inspector_name_snapshot.ilike(keyword),
                    PatrolRecord.department_name_snapshot.ilike(keyword),
                    PatrolRecord.remark.ilike(keyword),
                )
            )
        if start_at:
            filters.append(PatrolRecord.checked_at >= start_at)
        if end_at:
            filters.append(PatrolRecord.checked_at < end_at)
        for field in ("point_id", "result_code", "range_status_code", "department_id"):
            value = getattr(query, field)
            if value is not None:
                filters.append(getattr(PatrolRecord, field) == value)
        total = await session.scalar(select(func.count()).select_from(PatrolRecord).where(*filters))
        rows = list(
            (
                await session.exec(
                    select(PatrolRecord)
                    .where(*filters)
                    .order_by(PatrolRecord.checked_at.desc())
                    .offset((query.page - 1) * query.page_size)
                    .limit(query.page_size)
                )
            ).all()
        )
        return rows, int(total or 0)

    async def hard_delete_record(self, session: AsyncSession, record: PatrolRecord) -> None:
        await session.delete(record)


repository = PatrolRepository()

__all__ = ["repository"]



async def _location_referenced(session, location_id):
    # 引用检查及兼容投影由数据所有者维护，保留历史关联。
    if (await session.exec(select(PatrolPoint.id).where(PatrolPoint.location_id == location_id).limit(1))).first() is not None:
        return True
    return (await session.exec(select(PatrolRecord.id).where(PatrolRecord.location_id == location_id).limit(1))).first() is not None


from app.modules.location.public import register_consumer
register_consumer("patrol", table_name="fac_patrol_point", reference=_location_referenced,
    permissions=("patrol_point:create", "patrol_point:update", "student_patrol_point:create", "student_patrol_point:update",
                 "patrol_record:create", "student_patrol_record:create"))


async def _elevator_location_referenced(session, location_id):
    return (await session.exec(select(PatrolElevator.id).where(
        PatrolElevator.location_id == location_id
    ).limit(1))).first() is not None


register_consumer("patrol_elevator", table_name="fac_patrol_elevator", reference=_elevator_location_referenced,
                  permissions=(PERM_BACKFILL,))
