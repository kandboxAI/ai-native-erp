"""统一巡查的全局分页、历史快照、隐患来源联查和授权范围；仅 SQLite 内存。"""
import asyncio
from datetime import date, datetime, timezone
from decimal import Decimal
from uuid import uuid4

import pytest
from pydantic import ValidationError
from sqlalchemy import Column, JSON, MetaData, Table, create_engine, event, false, update
from sqlalchemy.dialects import postgresql
from sqlalchemy.dialects.postgresql import JSONB
from sqlmodel import Session, select

from app.auth.schemas import AuthenticatedUser
from app.framework.db.list_sorting import ListSortContext, apply_list_sort, list_sort_context
from app.framework.datetime_local import LOCAL_TIMEZONE
from app.modules.patrol import inspection_repository as repo, inspection_service as service
from app.modules.patrol.elevator_cycle_models import (
    PatrolElevatorCycle as Cycle, PatrolElevatorCycleItem as Item, PatrolElevatorCycleEvent as Event,
    PatrolElevatorHazard as Hazard, PatrolElevatorHazardSource as Source,
)
from app.modules.patrol.inspection_schemas import InspectionQuery
from app.modules.patrol.list_sorting import LIST_SORT_POLICIES
from app.modules.patrol.elevator_cycle_spec import CYCLE_ITEMS
from app.modules.patrol.models import PatrolPoint as Point, PatrolRecord as Record, PatrolElevatorDaily as Daily, PatrolElevatorItem as DailyItem


class Adapter:
    def __init__(self, session): self.session = session
    async def __aenter__(self): return self
    async def __aexit__(self, *args): pass
    async def execute(self, statement): return self.session.execute(apply_list_sort(statement))
    async def scalar(self, statement): return self.session.scalar(statement)
    async def exec(self, statement): return self.session.exec(statement)


@pytest.fixture
def data():
    engine = create_engine("sqlite://")
    @event.listens_for(engine, "connect")
    def timezone_function(connection, _):
        def convert(zone, value):
            parsed = datetime.fromisoformat(value)
            # PostgreSQL timezone(zone,timestamptz) 返回本地墙钟 timestamp，不带偏移。
            return parsed.replace(tzinfo=timezone.utc).astimezone(LOCAL_TIMEZONE).replace(tzinfo=None).isoformat()
        connection.create_function("timezone", 2, convert)
    metadata = MetaData()
    tables = {}
    for model in (Point, Record, Daily, DailyItem, Cycle, Item, Event, Hazard, Source):
        tables[model] = Table(model.__tablename__, metadata, *[
            Column(col.name, JSON() if isinstance(col.type, JSONB) else col.type.copy(), primary_key=col.primary_key)
            for col in model.__table__.columns])
    metadata.create_all(engine)
    org, other_org, user_id, location, elevator = (uuid4() for _ in range(5))
    user = AuthenticatedUser(auth_user_id=uuid4(), tenant_id=uuid4(), tenant_no="unit", tenant_schema="t_unit",
        user_id=user_id, org_id=org, display_name="检查员", permissions=["patrol_record:list", "patrol_hazard:list"],
        permission_scopes={"patrol_record:list": "organization", "patrol_hazard:list": "self"})
    point = Point(org_id=org, patrol_area_key="logistics", point_name="教学楼", latitude=Decimal(27), longitude=Decimal(111))
    student_point = Point(org_id=org, patrol_area_key="student", point_name="学生科", latitude=Decimal(27), longitude=Decimal(111))
    def record(day, place=point, **extra):
        return Record(org_id=place.org_id, point_id=place.id, location_id=location, point_name_snapshot=place.point_name,
            inspector_user_id=user_id, inspector_name_snapshot="检查员", latitude=Decimal(27), longitude=Decimal(111), distance_m=Decimal(0),
            range_status_code="inside", result_code="normal", checked_at=datetime(2026,11,day,12,tzinfo=timezone.utc),
            created_by=user_id, **extra)
    ordinary, daily_record = record(20), record(25)
    daily = Daily(org_id=org, record_id=daily_record.id, elevator_id=elevator, inspection_date=date(2026,11,22),
        elevator_name_snapshot="教学楼电梯", equipment_no_snapshot="E1", ledger_no_snapshot="L1",
        org_name_snapshot="测试学校", manager_name_snapshot="负责人")
    def cycle(kind, day, scope_org=org, **extra):
        return Cycle(org_id=scope_org, elevator_id=elevator, inspection_type_code=kind, inspection_date=date(2026,11,day),
            period_start=date(2026,11,1),period_end=date(2026,11,30),elevator_name_snapshot="教学楼电梯",
            equipment_no_snapshot="E1", ledger_no_snapshot="L1", org_name_snapshot="测试学校", manager_name_snapshot="负责人",
            inspector_user_id=user_id,inspector_name_snapshot="检查员",created_by=user_id,
            created_at=datetime(2026,11,day,12,tzinfo=timezone.utc), **extra)
    weekly, monthly = cycle("weekly",23), cycle("monthly",24,status_code="voided")
    foreign, incomplete = cycle("weekly",25,other_org), cycle("monthly",19,status_code="draft")
    answers = [Item(org_id=row.org_id, cycle_id=row.id,item_key=key,category_snapshot="管理",
        item_name_snapshot="证书",content_snapshot="有效期",result_code="unqualified" if row==weekly else "qualified",
        issue_description="门锁有异响" if row==weekly else None)
        for row in (weekly,monthly,foreign,incomplete) for key in (CYCLE_ITEMS["monthly"] if row==monthly else ("one",))]
    events = [Event(org_id=org,cycle_id=weekly.id,status_code="recorded",note="现场登记",location_id=location,
        location_name_snapshot="原打卡地点",actor_user_id=user_id,actor_name_snapshot="检查员",
        created_at=datetime(2026,11,23,hour,tzinfo=timezone.utc)) for hour in (12,13)]
    daily_items = [DailyItem(org_id=org,daily_id=daily.id,item_key=str(i),item_name_snapshot="门锁",result_code="abnormal") for i in range(3)]
    hazards = [Hazard(org_id=org,elevator_id=elevator,elevator_name_snapshot="教学楼电梯",discovered_on=date(2026,11,22),
        description="门锁异常",risk_level_code="general",created_by=creator) for creator in (user_id, uuid4())]
    links = [Source(org_id=org,hazard_id=hazards[0].id,daily_item_id=item.id) for item in daily_items[:2]]
    links += [Source(org_id=org,hazard_id=hazards[1].id,daily_item_id=daily_items[2].id),
              Source(org_id=org,hazard_id=hazards[0].id,cycle_item_id=answers[0].id)]
    rows = [point,student_point,ordinary,daily_record,record(24,student_point),daily,weekly,monthly,foreign,incomplete,*answers,*events,*daily_items,*hazards,*links]
    with engine.begin() as connection:
        for row in rows: connection.execute(tables[type(row)].insert(),row.model_dump())
    with Session(engine) as session:
        yield dict(session=Adapter(session),user=user,ordinary=ordinary,daily=daily_record,weekly=weekly,monthly=monthly,
                   incomplete=incomplete,hazards=hazards,location=location,elevator=elevator,org=org)
    engine.dispose()


def run_page(data, **query):
    return asyncio.run(repo.page(data["session"],service.source(data["user"]),InspectionQuery(**query)))


def test_global_union_order_and_paging_with_backfilled_daily_date(data):
    rows,total=run_page(data,page_size=2)
    assert total==5
    assert [row["id"] for row in rows]==[data["monthly"].id,data["weekly"].id]
    rows,total=run_page(data,page=2,page_size=2)
    assert [row["id"] for row in rows]==[data["daily"].id,data["ordinary"].id]
    assert total==5
    row=next(row for row in rows if row["id"]==data["daily"].id)
    assert row["inspection_date"]==date(2026,11,22)


@pytest.mark.parametrize("filters,expected", [
    ({"inspection_kind":"weekly"},["weekly"]),
    ({"date_from":"2026-11-22","date_to":"2026-11-23"},["weekly","daily"]),
    ({"result_code":"abnormal"},["weekly"]),
    ({"status_code":"voided"},["monthly"]),
    ({"result_code":"pending"},["incomplete"]),
    ({"keyword":"原打卡地点"},["weekly"]),
    ({"keyword":"门锁有异响"},["weekly"]),
    ({"keyword":"%"},[]),
    ({"inspector_name":"其他人"},[]),
])
def test_same_filters_apply_to_all_sources(data,filters,expected):
    rows,total=run_page(data,**filters)
    assert total==len(expected)
    assert [row["id"] for row in rows]==[data[key].id for key in expected]


def test_scoped_distinct_hazard_counts_and_snapshot_location(data):
    rows,_=run_page(data)
    by_id={row["id"]:row for row in rows}
    assert by_id[data["daily"].id]["hazard_count"]==1  # 两检查项关联同一隐患只计一次，另一人隐患不泄漏。
    assert by_id[data["weekly"].id]["hazard_count"]==1
    assert by_id[data["weekly"].id]["location_name"]=="原打卡地点"
    assert by_id[data["ordinary"].id]["hazard_count"]==0
    data["user"].permissions.remove("patrol_hazard:list")
    rows,_=run_page(data,inspection_kind="daily")
    assert rows[0]["hazard_count"] is None


def test_filters_options_only_include_authorized_historical_records(data):
    locations,elevators=asyncio.run(repo.options(data["session"],service.source(data["user"],counts=False)))
    assert {str(row[0]) for row in locations}=={str(data["location"])}
    assert service.unique_options(elevators)==[{"id":str(data["elevator"]),"name":"教学楼电梯"}]


def test_table_sort_is_global_before_paging(data):
    context=ListSortContext(LIST_SORT_POLICIES[0],"inspection_date","asc")
    token=list_sort_context.set(context)
    try:
        rows,total=run_page(data,page_size=2)
        assert total==5 and context.applied
        assert [row["id"] for row in rows]==[data["incomplete"].id,data["ordinary"].id]
    finally: list_sort_context.reset(token)


def test_source_filter_deduplicates_hazards_and_checks_original_scope(data):
    daily_scope,cycle_scope=service.source_scopes(data["user"])
    for kind,key in (("daily","daily"),("weekly","weekly")):
        condition=repo.hazard_source_condition(daily_scope,cycle_scope,kind,data[key].id)
        rows=asyncio.run(data["session"].execute(select(Hazard.id).where(condition)))
        assert data["hazards"][0].id in rows.scalars().all()
    condition=repo.hazard_source_condition([false()],[false()],"daily",data["daily"].id)
    assert asyncio.run(data["session"].execute(select(Hazard.id).where(condition))).all()==[]


def test_contract_and_postgresql_sql(data):
    with pytest.raises(ValidationError): InspectionQuery(date_from="2026-11-25",date_to="2026-11-01")
    with pytest.raises(ValidationError): InspectionQuery(inspection_kind="unknown")
    statement=select(*service.source(data["user"]).c)
    sql=str(statement.compile(dialect=postgresql.dialect()))
    assert "UNION ALL" in sql and "timezone(" in sql and "row_number()" in sql
    assert "t_edu" not in sql


def test_ordinary_local_date_uses_timezone_instead_of_utc_day(data):
    session=data["session"].session
    session.execute(update(Record).where(Record.id==data["ordinary"].id).values(
        checked_at=datetime(2026,11,20,19,tzinfo=timezone.utc)))
    rows,total=run_page(data,inspection_kind="ordinary",date_from="2026-11-21",date_to="2026-11-21")
    assert total==1 and rows[0]["inspection_date"]==date(2026,11,21)


def test_service_serializes_unified_rows_without_changing_records(data,monkeypatch):
    monkeypatch.setattr(service,"get_session_context",lambda:data["session"])
    result=asyncio.run(service.list_records(data["user"],InspectionQuery(inspection_kind="daily")))
    assert result["total"]==1
    row=result["list"][0]
    assert row["inspection_type_label"]=="日管控" and row["inspection_date"]=="2026-11-22"
    assert row["id"]==str(data["daily"].id)
    assert row["hazard_count"]==1 and row["status_label"]=="有效"


def test_hazard_list_source_filter_and_summary_obey_both_scopes(data,monkeypatch):
    from app.modules.patrol import elevator_cycle_service
    from app.modules.patrol.elevator_cycle_schemas import HazardQuery
    monkeypatch.setattr(elevator_cycle_service,"get_session_context",lambda:data["session"])
    result=asyncio.run(elevator_cycle_service.list_hazards(data["user"],HazardQuery(
        source_record_id=data["daily"].id,inspection_kind="daily")))
    assert result["total"]==1
    row=result["list"][0]
    assert row["responsible_name"]=="检查员"
    assert {item["inspection_type_code"] for item in row["sources"]}=={"daily","weekly"}
    data["user"].permissions.remove("patrol_record:list")
    result=asyncio.run(elevator_cycle_service.list_hazards(data["user"],HazardQuery()))
    assert result["total"]==1 and result["list"][0]["sources"]==[]
    assert result["list"][0]["responsible_name"] is None
    filtered=asyncio.run(elevator_cycle_service.list_hazards(data["user"],HazardQuery(source_record_id=data["daily"].id)))
    assert filtered["total"]==0


def test_new_list_api_keeps_permission_and_query_validation(monkeypatch):
    from fastapi import FastAPI
    from fastapi.responses import JSONResponse
    from fastapi.testclient import TestClient
    from unittest.mock import AsyncMock
    from app.auth.dependencies import get_current_user
    from app.core.exceptions import AppException
    from app.modules.patrol.api import router
    user=AuthenticatedUser(auth_user_id=uuid4(),tenant_id=uuid4(),tenant_no="unit",tenant_schema="t_unit",
        user_id=uuid4(),org_id=uuid4(),permissions=[])
    app=FastAPI();app.include_router(router)
    app.dependency_overrides[get_current_user]=lambda:user
    @app.exception_handler(AppException)
    async def handle_error(request,exc): return JSONResponse(status_code=exc.status_code,content={"message":str(exc)})
    load=AsyncMock(return_value={"list":[],"total":0,"page":1,"page_size":20})
    monkeypatch.setattr(service,"list_records",load)
    with TestClient(app) as client:
        assert client.post("/api/patrol/inspection-records/list",json={}).status_code==403
        user.permissions.append("patrol_record:list")
        assert client.post("/api/patrol/inspection-records/list",json={"inspection_kind":"unknown"}).status_code==422
        assert client.post("/api/patrol/inspection-records/list",json={}).json()["data"]["total"]==0
    load.assert_awaited_once()


def test_independent_hazard_menu_keeps_old_record_route():
    from app.framework.catalog import collect_catalog
    menus={item.key:item for item in collect_catalog().menus}
    records,hazards=menus["LogisticsPatrolRecords"],menus["LogisticsElevatorHazards"]
    assert records.path=="/logistics/patrol-records"
    assert hazards.parent_key==records.parent_key=="LogisticsPatrolManagement"
    assert hazards.permission_key=="patrol_hazard:list"
    assert records.flex_form["route"]["meta"]["menuGroup"]==hazards.flex_form["route"]["meta"]["menuGroup"]
