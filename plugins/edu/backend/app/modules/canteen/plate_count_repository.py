from datetime import date

from sqlalchemy import case, func
from sqlmodel import select

from app.auth.scope_filters import scoped_conditions
from app.modules.organization.models import SysOrg

from .plate_count_models import CanteenPlateCount


class PlateCountRepository:
    async def report(self, session, current_user, date_from, date_to, *, page=1, page_size=20, exporting=False):
        # 跨模块只读取组织名称；组织来自已授权点盘记录，且排除已删除组织。
        conditions = scoped_conditions(CanteenPlateCount, current_user, "canteen_plate_count:list")
        if exporting:
            conditions += scoped_conditions(CanteenPlateCount, current_user, "canteen_plate_count:export")
        statement = select(
            CanteenPlateCount.org_id,
            CanteenPlateCount.service_date,
            SysOrg.org_name,
            *[func.max(case(
                (CanteenPlateCount.meal_type_code == meal, CanteenPlateCount.plate_count),
                else_=None,
            )).label(meal + "_count") for meal in ("breakfast", "lunch", "dinner")],
            func.sum(CanteenPlateCount.plate_count).label("total_count"),
            func.count(CanteenPlateCount.id).label("reported_meals"),
        ).join(SysOrg, SysOrg.id == CanteenPlateCount.org_id).where(
            *conditions, SysOrg.deleted_at.is_(None),
            CanteenPlateCount.service_date >= date_from,
            CanteenPlateCount.service_date <= date_to,
        ).group_by(CanteenPlateCount.org_id, CanteenPlateCount.service_date, SysOrg.org_name)
        total = int((await session.exec(select(func.count()).select_from(statement.subquery()))).one())
        rows = (await session.exec(statement.order_by(
            CanteenPlateCount.service_date.desc(), CanteenPlateCount.org_id,
        ).offset((page - 1) * page_size).limit(page_size))).all()
        return [dict(row._mapping) for row in rows], total

    async def records(self, session, current_user, org_id, date_from: date, date_to: date):
        statement = select(CanteenPlateCount).where(
            *scoped_conditions(CanteenPlateCount, current_user, "canteen_plate_count:list"),
            CanteenPlateCount.org_id == org_id,
            CanteenPlateCount.service_date >= date_from,
            CanteenPlateCount.service_date <= date_to,
        ).order_by(CanteenPlateCount.service_date.desc(), CanteenPlateCount.meal_type_code)
        return list((await session.exec(statement)).all())

    async def writable_record(self, session, current_user, org_id, day, meal):
        statement = select(CanteenPlateCount).where(
            *scoped_conditions(CanteenPlateCount, current_user, "canteen_plate_count:list"),
            *scoped_conditions(CanteenPlateCount, current_user, "canteen_plate_count:update"),
            CanteenPlateCount.org_id == org_id,
            CanteenPlateCount.service_date == day,
            CanteenPlateCount.meal_type_code == meal,
        ).with_for_update()
        return (await session.exec(statement)).first()

    async def save(self, session, row):
        session.add(row)
        await session.flush()
        return row


repository = PlateCountRepository()
