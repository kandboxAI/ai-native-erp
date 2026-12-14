from uuid import UUID

from sqlalchemy import func, or_
from sqlmodel import select

from app.auth.scope_filters import scoped_conditions
from app.modules.department.models import SysDepartment
from app.modules.user_profile.models import SysUser

from .models import AssetDisposal


class AssetDisposalRepository:
    async def actor_context(self, session, user_id):
        return (await session.exec(select(SysUser, SysDepartment.department_name).join(SysDepartment, SysDepartment.id == SysUser.department_id, isouter=True).where(SysUser.id == user_id, SysUser.deleted_at.is_(None), SysUser.is_active.is_(True)))).first()

    async def add(self, session, row):
        session.add(row); await session.flush(); return row

    async def save(self, session, row):
        session.add(row); await session.flush(); return row

    async def get(self, session, row_id: UUID, user, permission: str, lock=False):
        query = select(AssetDisposal).where(AssetDisposal.id == row_id, *scoped_conditions(AssetDisposal, user, permission))
        return (await session.exec(query.with_for_update() if lock else query)).first()

    async def by_repair(self, session, repair_id: UUID, *, active_only=False):
        statement = select(AssetDisposal).where(AssetDisposal.source_repair_order_id == repair_id)
        if active_only:
            statement = statement.where(AssetDisposal.status_code != "voided")
        return (await session.exec(statement.order_by(AssetDisposal.created_at.desc(), AssetDisposal.id.desc()).limit(1))).first()

    async def history_by_repair(self, session, repair_id: UUID):
        return (await session.exec(select(AssetDisposal).where(AssetDisposal.source_repair_order_id == repair_id)
            .order_by(AssetDisposal.created_at, AssetDisposal.id))).all()

    async def list(self, session, params, user):
        conditions = list(scoped_conditions(AssetDisposal, user, "asset_disposal:list"))
        if params.status_code: conditions.append(AssetDisposal.status_code == params.status_code)
        if params.category_code: conditions.append(AssetDisposal.category_code == params.category_code)
        if params.created_date_start: conditions.append(func.date(AssetDisposal.created_at) >= params.created_date_start)
        if params.created_date_end: conditions.append(func.date(AssetDisposal.created_at) <= params.created_date_end)
        if params.keyword:
            word = f"%{params.keyword.strip()}%"
            conditions.append(or_(AssetDisposal.disposal_no.ilike(word), AssetDisposal.source_repair_order_no_snapshot.ilike(word), AssetDisposal.device_name_snapshot.ilike(word), AssetDisposal.asset_no_snapshot.ilike(word), AssetDisposal.location_snapshot.ilike(word)))
        query = select(AssetDisposal).where(*conditions)
        total = (await session.exec(select(func.count()).select_from(query.subquery()))).one()
        rows = (await session.exec(query.order_by(AssetDisposal.created_at.desc()).offset((params.page-1)*params.page_size).limit(params.page_size))).all()
        return list(rows), int(total)

    async def summary(self, session, user):
        rows = (await session.exec(select(AssetDisposal.status_code, func.count()).where(*scoped_conditions(AssetDisposal, user, "asset_disposal:list")).group_by(AssetDisposal.status_code))).all()
        result = {"total": 0, "pending_disposal": 0, "disposed": 0, "voided": 0}
        for code, count in rows: result[code] = int(count); result["total"] += int(count)
        return result


repository = AssetDisposalRepository()
