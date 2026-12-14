"""统一巡查的只读投影；先按来源授权，再 UNION ALL、筛选、排序、分页。"""
from sqlalchemy import Date, case, func, literal, or_, union_all
from sqlmodel import select

from app.framework.datetime_local import LOCAL_TIMEZONE
from .models import PatrolElevatorDaily as Daily, PatrolElevatorItem as DailyItem, PatrolRecord as Record
from .elevator_cycle_models import (
    PatrolElevatorCycle as Cycle, PatrolElevatorCycleItem as Item, PatrolElevatorCycleEvent as Event,
    PatrolElevatorHazard as Hazard, PatrolElevatorHazardSource as Source,
)
from .elevator_cycle_spec import CYCLE_ITEMS, CYCLE_RESULTS, VALID_CYCLE_STATUSES


def _visible_hazards(hazard_conditions):
    return select(Hazard.id).where(*hazard_conditions)


def _hazard_count(kind, hazard_conditions):
    if hazard_conditions is None:
        return literal(None)
    statement = select(func.count(func.distinct(Source.hazard_id))).where(
        Source.hazard_id.in_(_visible_hazards(hazard_conditions)))
    if kind == "daily":
        statement = statement.join(DailyItem, (Source.daily_item_id == DailyItem.id) & (Source.org_id == DailyItem.org_id)).where(
            DailyItem.daily_id == Daily.id, DailyItem.org_id == Daily.org_id).correlate(Daily)
    else:
        statement = statement.join(Item, (Source.cycle_item_id == Item.id) & (Source.org_id == Item.org_id)).where(
            Item.cycle_id == Cycle.id, Item.org_id == Cycle.org_id).correlate(Cycle)
    return statement.scalar_subquery()


def inspections(record_conditions, cycle_conditions, hazard_conditions=None):
    daily_kind = case((Daily.id.is_not(None), "daily"), else_="ordinary")
    day = func.coalesce(Daily.inspection_date, func.date(func.timezone(LOCAL_TIMEZONE.key, Record.checked_at), type_=Date))
    records = select(
        Record.id.label("id"), daily_kind.label("inspection_kind"), day.label("inspection_date"),
        Record.checked_at.label("recorded_at"), Record.location_id.label("location_id"),
        Record.point_name_snapshot.label("location_name"), Daily.elevator_id.label("elevator_id"),
        Daily.elevator_name_snapshot.label("elevator_name"), Record.inspector_user_id.label("inspector_user_id"),
        Record.inspector_name_snapshot.label("inspector_name"), Record.result_code.label("result_code"),
        case((Daily.voided_at.is_not(None), "voided"), else_="recorded").label("status_code"),
        Record.remark.label("remark"),
        case((Daily.id.is_not(None), _hazard_count("daily", hazard_conditions)), else_=0).label("hazard_count"),
    ).outerjoin(Daily, (Daily.record_id == Record.id) & (Daily.org_id == Record.org_id)).where(*record_conditions)
    # 地点按现场事件快照展示，不使用可能已搬迁的电梯当前位置。
    ranked = select(Event.cycle_id, Event.org_id, Event.location_id, Event.location_name_snapshot,
        func.row_number().over(partition_by=(Event.cycle_id, Event.org_id), order_by=(Event.created_at, Event.id)).label("ordinal")
    ).where(Event.location_id.is_not(None)).subquery()
    abnormal = select(Item.id).where(Item.cycle_id == Cycle.id, Item.org_id == Cycle.org_id, Item.result_code == "unqualified").exists()
    unanswered = select(Item.id).where(Item.cycle_id == Cycle.id, Item.org_id == Cycle.org_id, Item.result_code.is_(None)).exists()
    answer_count = select(func.count(Item.id)).where(Item.cycle_id == Cycle.id, Item.org_id == Cycle.org_id,
        Item.result_code.in_(CYCLE_RESULTS)).correlate(Cycle).scalar_subquery()
    expected_count = case((Cycle.inspection_type_code == "weekly", len(CYCLE_ITEMS["weekly"])), else_=len(CYCLE_ITEMS["monthly"]))
    first_issue = select(Item.issue_description).where(Item.cycle_id == Cycle.id, Item.org_id == Cycle.org_id,
        Item.issue_description.is_not(None), Item.issue_description != "").order_by(Item.item_key).limit(1).correlate(Cycle).scalar_subquery()
    cycles = select(
        Cycle.id.label("id"), Cycle.inspection_type_code.label("inspection_kind"), Cycle.inspection_date.label("inspection_date"),
        func.coalesce(Cycle.submitted_at, Cycle.created_at).label("recorded_at"), ranked.c.location_id.label("location_id"),
        ranked.c.location_name_snapshot.label("location_name"), Cycle.elevator_id.label("elevator_id"),
        Cycle.elevator_name_snapshot.label("elevator_name"), Cycle.inspector_user_id.label("inspector_user_id"),
        Cycle.inspector_name_snapshot.label("inspector_name"),
        case((abnormal, "abnormal"), (Cycle.status_code.in_(("draft", "returned")) | unanswered | (answer_count != expected_count), "pending"), else_="normal").label("result_code"),
        case((Cycle.status_code.in_(VALID_CYCLE_STATUSES), "recorded"),
             (Cycle.status_code.in_(("draft", "returned")), "incomplete"), else_=Cycle.status_code).label("status_code"),
        first_issue.label("remark"), _hazard_count("cycle", hazard_conditions).label("hazard_count"),
    ).outerjoin(ranked, (ranked.c.cycle_id == Cycle.id) & (ranked.c.org_id == Cycle.org_id) & (ranked.c.ordinal == 1)).where(*cycle_conditions)
    return union_all(records, cycles).subquery("inspection")


def filtered(source, query):
    conditions = []
    for key in ("inspection_kind", "location_id", "elevator_id", "result_code", "status_code"):
        value = getattr(query, key)
        if value is not None:
            conditions.append(source.c[key] == value)
    if query.date_from:
        conditions.append(source.c.inspection_date >= query.date_from)
    if query.date_to:
        conditions.append(source.c.inspection_date <= query.date_to)
    if query.inspector_name:
        conditions.append(source.c.inspector_name.contains(query.inspector_name, autoescape=True))
    if query.keyword:
        cycle_notes = select(Item.id).where(Item.cycle_id == source.c.id, or_(
            Item.issue_description.contains(query.keyword, autoescape=True), Item.remark.contains(query.keyword, autoescape=True))).exists()
        conditions.append(or_(*(source.c[key].contains(query.keyword, autoescape=True)
                               for key in ("location_name", "elevator_name", "inspector_name", "remark")),
                              source.c.inspection_kind.in_(("weekly", "monthly")) & cycle_notes))
    return conditions


async def page(session, source, query):
    conditions = filtered(source, query)
    total = await session.scalar(select(func.count()).select_from(source).where(*conditions))
    statement = select(*source.c).where(*conditions).order_by(
        source.c.inspection_date.desc(), source.c.recorded_at.desc(), source.c.id.desc(), source.c.inspection_kind
    ).offset((query.page - 1) * query.page_size).limit(query.page_size)
    rows = (await session.execute(statement)).mappings().all()
    return rows, int(total or 0)


async def options(session, source):
    locations = (await session.execute(select(source.c.location_id, source.c.location_name).where(
        source.c.location_id.is_not(None), source.c.location_name.is_not(None)).group_by(source.c.location_id, source.c.location_name)
        .order_by(func.max(source.c.recorded_at).desc(), source.c.location_name))).all()
    elevators = (await session.execute(select(source.c.elevator_id, source.c.elevator_name).where(
        source.c.elevator_id.is_not(None)).group_by(source.c.elevator_id, source.c.elevator_name)
        .order_by(func.max(source.c.recorded_at).desc(), source.c.elevator_name))).all()
    # 最近快照优先，不需要查询主数据权限。
    return locations, elevators


def hazard_source_condition(daily_conditions, cycle_conditions, kind=None, record_id=None):
    daily = select(Source.id).join(DailyItem, (Source.daily_item_id == DailyItem.id) & (Source.org_id == DailyItem.org_id)
    ).join(Daily, (Daily.id == DailyItem.daily_id) & (Daily.org_id == DailyItem.org_id)
    ).join(Record, (Record.id == Daily.record_id) & (Record.org_id == Daily.org_id)).where(
        Source.hazard_id == Hazard.id, Source.org_id == Hazard.org_id, *daily_conditions)
    cycle = select(Source.id).join(Item, (Source.cycle_item_id == Item.id) & (Source.org_id == Item.org_id)
    ).join(Cycle, (Cycle.id == Item.cycle_id) & (Cycle.org_id == Item.org_id)).where(
        Source.hazard_id == Hazard.id, Source.org_id == Hazard.org_id, *cycle_conditions)
    if record_id:
        daily = daily.where(Record.id == record_id)
        cycle = cycle.where(Cycle.id == record_id)
    if kind == "daily":
        return daily.exists()
    if kind in {"weekly", "monthly"}:
        return cycle.where(Cycle.inspection_type_code == kind).exists()
    return daily.exists() | cycle.exists()


async def hazard_sources(session, hazard_ids, daily_conditions, cycle_conditions):
    daily = select(Source.hazard_id, literal("daily").label("inspection_kind"), Daily.inspection_date,
        DailyItem.item_name_snapshot.label("item_name"), Record.id.label("record_id")
    ).join(DailyItem, (Source.daily_item_id == DailyItem.id) & (Source.org_id == DailyItem.org_id)
    ).join(Daily, (Daily.id == DailyItem.daily_id) & (Daily.org_id == DailyItem.org_id)
    ).join(Record, (Record.id == Daily.record_id) & (Record.org_id == Daily.org_id)).where(Source.hazard_id.in_(hazard_ids), *daily_conditions)
    cycle = select(Source.hazard_id, Cycle.inspection_type_code.label("inspection_kind"), Cycle.inspection_date,
        Item.item_name_snapshot.label("item_name"), Cycle.id.label("record_id")
    ).join(Item, (Source.cycle_item_id == Item.id) & (Source.org_id == Item.org_id)
    ).join(Cycle, (Cycle.id == Item.cycle_id) & (Cycle.org_id == Item.org_id)).where(Source.hazard_id.in_(hazard_ids), *cycle_conditions)
    return (await session.execute(union_all(daily, cycle).order_by("inspection_date", "record_id", "item_name"))).mappings().all()


async def hazard_options(session, conditions):
    return (await session.exec(select(Hazard.elevator_id, Hazard.elevator_name_snapshot).where(*conditions).distinct()
                               .order_by(Hazard.elevator_name_snapshot))).all()
