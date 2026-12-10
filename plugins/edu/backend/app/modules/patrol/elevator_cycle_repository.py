"""周期检查与隐患的 SQL 查询，所有入口由 Service 传入授权范围。"""
from sqlalchemy import func, tuple_, text
from sqlmodel import select

from .models import PatrolElevatorDaily, PatrolElevatorItem, PatrolRecord
from .elevator_cycle_spec import VALID_CYCLE_STATUSES
from .elevator_cycle_models import (
    PatrolElevatorCycle as Cycle, PatrolElevatorCycleItem as Item, PatrolElevatorCycleEvent as Event,
    PatrolElevatorHazard as Hazard, PatrolElevatorHazardSource as Source, PatrolElevatorHazardEvent as HazardEvent,
)


async def begin_report(session):
    # 同一记录本中的单据、来源、隐患状态和时间线使用一致快照。
    await session.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"))


async def get(session, model, row_id, conditions=(), *, lock=False):
    statement = select(model).where(model.id == row_id, *conditions)
    if lock:
        statement = statement.with_for_update().execution_options(populate_existing=True)
    return (await session.exec(statement)).first()


async def page(session, model, conditions, page_no, page_size):
    total = await session.scalar(select(func.count()).select_from(model).where(*conditions))
    rows = (await session.exec(select(model).where(*conditions).order_by(model.created_at.desc(), model.id.desc())
                              .offset((page_no - 1) * page_size).limit(page_size))).all()
    return rows, int(total or 0)


async def items(session, cycle):
    return (await session.exec(select(Item).where(Item.cycle_id == cycle.id, Item.org_id == cycle.org_id)
                               .order_by(Item.item_key))).all()


async def events(session, model, parent_column, parent):
    return (await session.exec(select(model).where(parent_column == parent.id, model.org_id == parent.org_id)
                               .order_by(model.created_at, model.id))).all()


async def occupied(session, elevator_id, kind, start):
    return await session.scalar(select(Cycle.id).where(Cycle.elevator_id == elevator_id,
        Cycle.inspection_type_code == kind, Cycle.period_start == start, Cycle.status_code != "voided"))


def _daily_source():
    return select(PatrolElevatorItem, PatrolElevatorDaily, PatrolRecord).join(
        PatrolElevatorDaily, (PatrolElevatorItem.daily_id == PatrolElevatorDaily.id)
        & (PatrolElevatorItem.org_id == PatrolElevatorDaily.org_id),
    ).join(PatrolRecord, (PatrolRecord.id == PatrolElevatorDaily.record_id)
           & (PatrolRecord.org_id == PatrolElevatorDaily.org_id))


def _cycle_source():
    return select(Item, Cycle).join(Cycle, (Item.cycle_id == Cycle.id) & (Item.org_id == Cycle.org_id))


async def source(session, payload, daily_conditions, cycle_conditions, *, lock=False):
    if payload.daily_item_id:
        statement = _daily_source().where(PatrolElevatorItem.id == payload.daily_item_id,
            PatrolElevatorDaily.voided_at.is_(None), PatrolElevatorItem.result_code != "normal", *daily_conditions)
        if lock:
            statement = statement.with_for_update(of=PatrolElevatorItem)
        row = (await session.exec(statement)).first()
        return (row[0], row[1]) if row else None
    statement = _cycle_source().where(Item.id == payload.cycle_item_id,
        Item.result_code == "unqualified", Cycle.status_code.in_(VALID_CYCLE_STATUSES), *cycle_conditions)
    if lock:
        statement = statement.with_for_update(of=Item)
    return (await session.exec(statement)).first()


async def source_hazard_id(session, payload, org_id):
    condition = Source.daily_item_id == payload.daily_item_id if payload.daily_item_id else Source.cycle_item_id == payload.cycle_item_id
    return await session.scalar(select(Source.hazard_id).where(Source.org_id == org_id, condition))


async def source_options(session, elevator_id, kind, conditions, page_no, page_size):
    if kind == "daily":
        statement = _daily_source().where(PatrolElevatorDaily.elevator_id == elevator_id,
            PatrolElevatorDaily.voided_at.is_(None), PatrolElevatorItem.result_code != "normal", *conditions)
        order = (PatrolElevatorDaily.inspection_date.desc(), PatrolElevatorItem.item_key)
    else:
        statement = _cycle_source().where(Cycle.elevator_id == elevator_id, Cycle.inspection_type_code == kind,
            Cycle.status_code.in_(VALID_CYCLE_STATUSES), Item.result_code == "unqualified", *conditions)
        order = (Cycle.inspection_date.desc(), Item.item_key)
    total = await session.scalar(select(func.count()).select_from(statement.subquery()))
    rows = (await session.exec(statement.order_by(*order).offset((page_no - 1) * page_size).limit(page_size))).all()
    return rows, int(total or 0)


async def source_link(session, hazard, payload):
    condition = Source.daily_item_id == payload.daily_item_id if payload.daily_item_id else Source.cycle_item_id == payload.cycle_item_id
    return await session.scalar(select(Source.id).where(Source.hazard_id == hazard.id,
        Source.org_id == hazard.org_id, condition))


async def sources(session, hazard):
    return (await session.exec(select(Source).where(Source.hazard_id == hazard.id, Source.org_id == hazard.org_id))).all()


async def source_history(session, source):
    """调用方已授权隐患；只读取其确定来源，保留作废检查的历史证据。"""
    if source.daily_item_id:
        row = (await session.exec(_daily_source().where(PatrolElevatorItem.id == source.daily_item_id,
            PatrolElevatorDaily.org_id == source.org_id))).first()
        return (row[0], row[1], row[2]) if row else None
    row = (await session.exec(_cycle_source().where(Item.id == source.cycle_item_id,
        Cycle.org_id == source.org_id))).first()
    return (row[0], row[1], None) if row else None


async def cycle_hazard_links(session, cycle):
    """由已授权检查单读取其来源关联，不返回隐患内容。"""
    rows = (await session.exec(select(Source.cycle_item_id, Source.hazard_id).join(
        Item, (Source.cycle_item_id == Item.id) & (Source.org_id == Item.org_id),
    ).where(Item.cycle_id == cycle.id, Item.org_id == cycle.org_id))).all()
    return dict(rows)


async def report_cycles(session, elevator_id, start, end, conditions):
    return (await session.exec(select(Cycle).where(Cycle.elevator_id == elevator_id,
        Cycle.inspection_date >= start, Cycle.inspection_date < end, *conditions)
        .order_by(Cycle.inspection_date, Cycle.inspection_type_code, Cycle.id))).all()


async def report_devices(session, conditions):
    # 历史快照允许包含已停用、已软删除电梯。
    from .models import PatrolElevator
    visible = select(Cycle.elevator_id, Cycle.org_id).where(*conditions)
    return (await session.exec(select(PatrolElevator).where(tuple_(PatrolElevator.id, PatrolElevator.org_id).in_(visible))
                              .order_by(PatrolElevator.elevator_name, PatrolElevator.id))).all()


async def latest_identity(session, elevator_id, conditions):
    return (await session.exec(select(Cycle).where(Cycle.elevator_id == elevator_id, *conditions)
                              .order_by(Cycle.inspection_date.desc(), Cycle.created_at.desc()).limit(1))).first()


async def report_hazards(session, elevator_id, conditions):
    return (await session.exec(select(Hazard).where(Hazard.elevator_id == elevator_id, *conditions)
                              .order_by(Hazard.discovered_on, Hazard.id))).all()


async def hazard_inspector_names(session, hazard_ids, daily_conditions, cycle_conditions):
    """已授权隐患缺少发现人快照时，仅读取首次来源巡查的检查人姓名。

    先确定首次来源，再按巡查导出范围读取；不拿后续关联人、登记管理员或历史整改负责人代替。
    """
    if not hazard_ids:
        return {}
    ranked = select(Source.id, func.row_number().over(
        partition_by=Source.hazard_id, order_by=(Source.created_at, Source.id),
    ).label("ordinal")).where(Source.hazard_id.in_(hazard_ids)).subquery()
    first = select(ranked.c.id).where(ranked.c.ordinal == 1)
    daily = (await session.exec(select(Source.hazard_id, PatrolRecord.inspector_name_snapshot).join(
        PatrolElevatorItem, (Source.daily_item_id == PatrolElevatorItem.id) & (Source.org_id == PatrolElevatorItem.org_id),
    ).join(PatrolElevatorDaily, (PatrolElevatorItem.daily_id == PatrolElevatorDaily.id)
           & (PatrolElevatorItem.org_id == PatrolElevatorDaily.org_id)).join(
        PatrolRecord, (PatrolRecord.id == PatrolElevatorDaily.record_id) & (PatrolRecord.org_id == PatrolElevatorDaily.org_id),
    ).where(Source.id.in_(first), *daily_conditions))).all()
    cycles = (await session.exec(select(Source.hazard_id, Cycle.inspector_name_snapshot).join(
        Item, (Source.cycle_item_id == Item.id) & (Source.org_id == Item.org_id),
    ).join(Cycle, (Cycle.id == Item.cycle_id) & (Cycle.org_id == Item.org_id))
    .where(Source.id.in_(first), *cycle_conditions))).all()
    return dict([*daily, *cycles])


async def report_sources(session, elevator_id, daily_conditions, cycle_conditions):
    daily = (await session.exec(select(Source, PatrolElevatorDaily.id).join(
        PatrolElevatorItem, Source.daily_item_id == PatrolElevatorItem.id,
    ).join(PatrolElevatorDaily, (PatrolElevatorItem.daily_id == PatrolElevatorDaily.id)
           & (PatrolElevatorItem.org_id == PatrolElevatorDaily.org_id)).join(
        PatrolRecord, (PatrolRecord.id == PatrolElevatorDaily.record_id) & (PatrolRecord.org_id == PatrolElevatorDaily.org_id),
    ).where(Source.org_id == PatrolElevatorDaily.org_id, PatrolElevatorDaily.elevator_id == elevator_id,
            *daily_conditions))).all()
    cycles = (await session.exec(select(Source, Cycle.id).join(Item, Source.cycle_item_id == Item.id).join(
        Cycle, (Cycle.id == Item.cycle_id) & (Cycle.org_id == Item.org_id),
    ).where(Source.org_id == Cycle.org_id, Cycle.elevator_id == elevator_id,
            *cycle_conditions))).all()
    return daily, cycles


async def missing_hazard_sources(session, kind, start, end, conditions, *, elevator_id=None, after_id=None, limit=200, lock=False):
    """仅授权范围内的有效异常项；来源唯一关系去重；写入前锁定来源和检查记录。"""
    if kind == "daily":
        item, parent = PatrolElevatorItem, PatrolElevatorDaily
        linked = select(Source.id).where(Source.daily_item_id == item.id, Source.org_id == item.org_id).exists()
        statement = _daily_source().where(parent.voided_at.is_(None), item.result_code != "normal", ~linked)
        locked = (PatrolElevatorItem, PatrolElevatorDaily, PatrolRecord)
    else:
        item, parent = Item, Cycle
        linked = select(Source.id).where(Source.cycle_item_id == item.id, Source.org_id == item.org_id).exists()
        statement = _cycle_source().where(parent.status_code.in_(VALID_CYCLE_STATUSES),
            parent.inspection_type_code == kind, item.result_code == "unqualified", ~linked)
        locked = (Item, Cycle)
    statement = statement.where(parent.inspection_date >= start, parent.inspection_date <= end, *conditions)
    if elevator_id:
        statement = statement.where(parent.elevator_id == elevator_id)
    if after_id:
        statement = statement.where(item.id > after_id)
    statement = statement.order_by(item.id).limit(limit)
    if lock:
        statement = statement.with_for_update(of=locked)
    return (await session.exec(statement)).all()
