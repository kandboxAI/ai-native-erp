from sqlalchemy import func, tuple_
from sqlmodel import select

from app.auth.scope_filters import alive_condition
from app.modules.organization.models import SysOrg
from app.modules.patrol.models import PatrolElevator, PatrolElevatorDaily, PatrolElevatorItem, PatrolRecord


def ordinary_record_condition():
    return PatrolRecord.id.not_in(select(PatrolElevatorDaily.record_id))


async def list_devices(session, conditions, page, page_size):
    conditions = [alive_condition(PatrolElevator), *conditions]
    total = await session.scalar(select(func.count()).select_from(PatrolElevator).where(*conditions))
    rows = await session.exec(
        select(PatrolElevator).where(*conditions)
        .order_by(PatrolElevator.elevator_name, PatrolElevator.id)
        .offset((page - 1) * page_size).limit(page_size)
    )
    return list(rows.all()), int(total or 0)


async def device(session, elevator_id, conditions=(), *, for_update=False):
    statement = select(PatrolElevator).where(
        PatrolElevator.id == elevator_id, alive_condition(PatrolElevator), *conditions,
    )
    if for_update:
        statement = statement.with_for_update().execution_options(populate_existing=True)
    return (await session.exec(statement)).first()


async def active_devices(session, locations):
    if not locations:
        return []
    return (await session.exec(
        select(PatrolElevator).where(
            PatrolElevator.is_active.is_(True),
            alive_condition(PatrolElevator),
            tuple_(PatrolElevator.location_id, PatrolElevator.org_id).in_(locations),
        ).order_by(PatrolElevator.elevator_name, PatrolElevator.id)
    )).all()


async def org_name(session, org_id):
    return await session.scalar(select(SysOrg.org_name).where(SysOrg.id == org_id))


async def valid_daily_exists(session, elevator_id, inspection_date):
    return await session.scalar(select(PatrolElevatorDaily.id).where(
        PatrolElevatorDaily.elevator_id == elevator_id,
        PatrolElevatorDaily.inspection_date == inspection_date,
        PatrolElevatorDaily.voided_at.is_(None),
    )) is not None


async def daily_by_record(session, records):
    if not records:
        return {}
    rows = await session.exec(select(PatrolElevatorDaily).where(
        tuple_(PatrolElevatorDaily.record_id, PatrolElevatorDaily.org_id).in_(
            [(record.id, record.org_id) for record in records]
        ),
    ))
    return {row.record_id: row for row in rows.all()}


async def daily_for_void(session, record_id, conditions):
    return (await session.exec(
        _report().where(PatrolRecord.id == record_id, *conditions)
        .with_for_update(of=PatrolElevatorDaily).execution_options(populate_existing=True)
    )).first()


async def items_by_daily(session, days):
    if not days:
        return {}
    rows = await session.exec(select(PatrolElevatorItem).where(
        tuple_(PatrolElevatorItem.daily_id, PatrolElevatorItem.org_id).in_(
            [(day.id, day.org_id) for day in days]
        ),
    ))
    result = {}
    for row in rows.all():
        result.setdefault(row.daily_id, {})[row.item_key] = row
    return result


def _report():
    return select(PatrolElevatorDaily, PatrolRecord).join(
        PatrolRecord,
        (PatrolRecord.id == PatrolElevatorDaily.record_id) & (PatrolRecord.org_id == PatrolElevatorDaily.org_id),
    )


async def report_devices(session, conditions):
    scoped = _report().with_only_columns(
        PatrolElevatorDaily.elevator_id, PatrolElevatorDaily.org_id
    ).where(*conditions)
    return (await session.exec(
        select(PatrolElevator).where(
            tuple_(PatrolElevator.id, PatrolElevator.org_id).in_(scoped)
        ).order_by(PatrolElevator.elevator_name, PatrolElevator.id)
    )).all()


async def report_days(session, elevator_id, start, end, conditions):
    return (await session.exec(_report().where(
        PatrolElevatorDaily.elevator_id == elevator_id,
        PatrolElevatorDaily.inspection_date >= start,
        PatrolElevatorDaily.inspection_date < end,
        PatrolElevatorDaily.voided_at.is_(None),
        *conditions,
    ).order_by(PatrolElevatorDaily.inspection_date))).all()


async def report_identity(session, elevator_id, conditions):
    return (await session.exec(_report().where(
        PatrolElevatorDaily.elevator_id == elevator_id, *conditions
    ).order_by(PatrolElevatorDaily.inspection_date.desc(), PatrolElevatorDaily.created_at.desc()).limit(1))).first()
