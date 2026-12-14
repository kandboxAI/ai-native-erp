"""二期安全检查的周期边界、授权、现场隐患登记和线下整改模板对账；仅内存数据。"""
import asyncio
from datetime import date
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from openpyxl import load_workbook
from pydantic import ValidationError
from sqlalchemy import Column, JSON, MetaData, Table, create_engine
from sqlalchemy.dialects import postgresql
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.schema import CreateIndex, CreateTable
from sqlmodel import Session, select

from app.auth.schemas import AuthenticatedUser
from app.core.exceptions import AppException
from app.framework.datetime_local import local_now
from app.modules.patrol import elevator_cycle_service as service, elevator_cycle_repository as repo
from app.modules.patrol import elevator_safety_report as report
from app.modules.patrol.elevator_cycle_models import (
    PatrolElevatorCycle as Cycle, PatrolElevatorCycleItem as Item, PatrolElevatorCycleEvent as Event,
    PatrolElevatorHazard as Hazard, PatrolElevatorHazardSource as Source, PatrolElevatorHazardEvent as HazardEvent,
)
from app.modules.patrol.elevator_cycle_schemas import CycleAction, CycleWrite, HazardAction, HazardSourceWrite
from app.modules.patrol.elevator_cycle_spec import CYCLE_ITEMS, PERM_HAZARD_LIST, PERM_HAZARD_CREATE
from app.modules.patrol.elevator_excel import TEMPLATE, build_safety_workbook
from app.modules.patrol.elevator_spec import DAILY_ITEMS
from app.modules.patrol.models import PatrolElevatorDaily, PatrolElevatorItem, PatrolRecord
from app.modules.patrol.schemas import PatrolElevatorExport


def actor(*permissions):
    return AuthenticatedUser(auth_user_id=uuid4(), tenant_id=uuid4(), tenant_no="unit", tenant_schema="t_unit",
        user_id=uuid4(), org_id=uuid4(), display_name="复核员", permissions=list(permissions),
        permission_scopes={permission: "organization" for permission in permissions})


def cycle(**kwargs):
    day = date(2026, 11, 25)
    values = dict(org_id=uuid4(), elevator_id=uuid4(), inspection_type_code="weekly", inspection_date=day,
        period_start=date(2026, 11, 23), period_end=date(2026, 11, 29), elevator_name_snapshot="教学楼电梯",
        equipment_no_snapshot="EL-01", ledger_no_snapshot="T-01", org_name_snapshot="测试学校",
        manager_name_snapshot="责任人", inspector_user_id=uuid4(), inspector_name_snapshot="检查员",
        created_by=uuid4(), status_code="recorded")
    return Cycle(**(values | kwargs))


def hazard(**kwargs):
    values = dict(org_id=uuid4(), elevator_id=uuid4(), elevator_name_snapshot="教学楼电梯", discovered_on=date(2026, 11, 25),
        description="门锁故障", risk_level_code="general", measures="安排维修", assignee_user_id=uuid4(),
        assignee_name_snapshot="责任人", deadline=date(2026, 11, 30), created_by=uuid4())
    return Hazard(**(values | kwargs))


def items(row, result="qualified"):
    return [Item(org_id=row.org_id, cycle_id=row.id, item_key=key, category_snapshot=category,
        item_name_snapshot=name, content_snapshot=content, result_code=result)
        for key, (category, name, content) in CYCLE_ITEMS[row.inspection_type_code].items()]


@pytest.mark.parametrize("kind,day,start,end", [
    ("weekly", date(2027, 1, 1), date(2026, 12, 28), date(2027, 1, 3)),
    ("weekly", date(2026, 11, 29), date(2026, 11, 23), date(2026, 11, 29)),
    ("monthly", date(2028, 2, 29), date(2028, 2, 1), date(2028, 2, 29)),
    ("monthly", date(2026, 12, 31), date(2026, 12, 1), date(2026, 12, 31)),
])
def test_period_is_calendar_and_iso_week(kind, day, start, end):
    assert service.period(kind, day) == (start, end)


def test_template_spec_matches_all_20_and_25_items():
    template = load_workbook(TEMPLATE)
    for kind, sheet, count in (("weekly", template.worksheets[2], 20), ("monthly", template.worksheets[3], 25)):
        assert len(CYCLE_ITEMS[kind]) == count
        assert list(CYCLE_ITEMS[kind].values()) == [tuple(sheet.cell(row, col).value for col in (2, 3, 4)) for row in range(4, count + 4)]


def test_inline_hazard_only_accepts_unique_abnormal_items():
    from app.modules.patrol.schemas import PatrolElevatorCheckin
    base = dict(elevator_id=uuid4(),results={key:"normal" for key in DAILY_ITEMS})
    intent = dict(item_key=next(iter(DAILY_ITEMS)), description="门锁异常", risk_level_code="major")
    with pytest.raises(ValidationError): PatrolElevatorCheckin(**base,hazards=[intent])
    base["results"][intent["item_key"]]="abnormal"
    assert PatrolElevatorCheckin(**base,hazards=[intent]).hazards[0].description == "门锁异常"
    with pytest.raises(ValidationError): PatrolElevatorCheckin(**base,hazards=[intent,intent])
    with pytest.raises(ValidationError): PatrolElevatorCheckin(**base,hazards=[{**intent,"item_key":"unknown"}])
    with pytest.raises(ValidationError):
        CycleWrite(elevator_id=uuid4(),inspection_type_code="weekly",inspection_date="2026-11-25",
                   items=[dict(item_key="weekly_01",result_code="qualified",hazard={})])


def test_database_uniqueness_void_exemption_and_one_source():
    index = next(index for index in Cycle.__table__.indexes if index.unique)
    sql = str(CreateIndex(index).compile(dialect=postgresql.dialect()))
    assert "(elevator_id, inspection_type_code, period_start) WHERE status_code <> 'voided'" in sql
    from app.framework.db.registry import import_all_models
    import_all_models()
    sql = str(CreateTable(Source.__table__).compile(dialect=postgresql.dialect()))
    assert "(daily_item_id IS NOT NULL) <> (cycle_item_id IS NOT NULL)" in sql
    assert "UNIQUE (daily_item_id)" in sql and "UNIQUE (cycle_item_id)" in sql
    assert all(Hazard.__table__.c[key].nullable for key in (
        "measures", "assignee_user_id", "assignee_name_snapshot", "deadline", "discoverer_user_id", "discoverer_name_snapshot"))
    assert next(iter(Hazard.__table__.c.discoverer_user_id.foreign_keys)).target_fullname == "sys_user.id"
    for model in (Cycle, Item, Event, Hazard, Source, HazardEvent):
        assert model.__table__.comment
        assert all(column.comment for column in model.__table__.columns)
        assert model.__table__.schema is None


def test_direct_registration_requires_complete_answers_evidence_and_server_identity():
    payload = dict(elevator_id=uuid4(), inspection_type_code="weekly", inspection_date="2026-11-25",
                   latitude=27, longitude=111, photo_ids=[uuid4()])
    answers = [{"item_key":key,"result_code":"qualified"} for key in CYCLE_ITEMS["weekly"]]
    assert len(CycleWrite(**payload, items=answers).items) == 20
    for incomplete in ([], answers[:-1], [{"item_key":"monthly_01","result_code":"qualified"}]*20):
        with pytest.raises(ValidationError): CycleWrite(**payload,items=incomplete)
    for injection in (dict(inspector_user_id=uuid4()),dict(reviewer_user_id=uuid4()),dict(status_code="draft")):
        with pytest.raises(ValidationError): CycleWrite(**payload,items=answers,**injection)
    with pytest.raises(ValidationError): CycleWrite(**{**payload,"photo_ids":[]},items=answers)


@pytest.mark.parametrize("change", ["missing", "unanswered", "no_issue"])
def test_submit_requires_all_answers_and_unqualified_details(change):
    row = cycle(); answers = items(row)
    if change == "missing": answers.pop()
    elif change == "unanswered": answers[0].result_code = None
    else:
        answers[0].result_code = "unqualified"
        answers[0].issue_description = "问题" if change != "no_issue" else None
        answers[0].action_taken = "处理" if change != "no_measure" else None
    with pytest.raises(AppException): service.validate_complete(answers, "weekly")


def test_cycle_has_no_approve_or_return_actions():
    for action in ("approve","return"):
        with pytest.raises(ValidationError): CycleAction(version_no=1,action=action,note="说明")
    row=cycle()
    with pytest.raises(AppException,match="无需线上复核"):
        service.apply_cycle_action(row,SimpleNamespace(version_no=1,action="approve"),actor())
    assert row.status_code=="recorded" and row.reviewer_user_id is None


def test_void_preserves_record_and_requires_current_version():
    user=actor("patrol_record:delete");row=cycle()
    with pytest.raises(AppException,match="刷新"):
        service.apply_cycle_action(row,CycleAction(version_no=2,action="void",note="重复记录"),user)
    service.apply_cycle_action(row,CycleAction(version_no=1,action="void",note="重复记录"),user)
    assert row.status_code=="voided" and row.equipment_no_snapshot=="EL-01" and row.version_no==2


@pytest.mark.parametrize("action", ["start", "rectify", "pass", "fail", "repair"])
def test_online_hazard_actions_are_disabled_even_with_legacy_permissions(monkeypatch, action):
    user=actor(PERM_HAZARD_LIST,"patrol_hazard:rectify","patrol_hazard:recheck")
    session=FakeSession()
    monkeypatch.setattr(service,"get_session_context",lambda:session)
    row=hazard(status_code="passed",measures="保留历史整改措施")
    with pytest.raises(AppException) as error:
        asyncio.run(service.act_hazard(user,row.id,SimpleNamespace(action=action)))
    assert error.value.status_code==410
    assert row.status_code=="passed" and row.measures=="保留历史整改措施" and not session.added
    session.commit.assert_not_awaited()


def test_exactly_one_source_required():
    for data in ({}, {"daily_item_id": uuid4(), "cycle_item_id": uuid4()}):
        with pytest.raises(ValidationError): HazardSourceWrite(**data)


class MemoryAdapter:
    def __init__(self, session): self.session = session
    async def exec(self, statement): return self.session.exec(statement)
    async def scalar(self, statement): return self.session.scalar(statement)


def test_repository_filters_cross_org_and_mine_in_memory():
    engine = create_engine("sqlite://")
    metadata = MetaData()
    table = Table(Cycle.__tablename__, metadata, *[Column(column.name, JSON() if isinstance(column.type, JSONB) else column.type.copy(), primary_key=column.primary_key)
        for column in Cycle.__table__.columns])
    metadata.create_all(engine)
    user = actor("patrol_record:list")
    own = cycle(org_id=user.org_id, created_by=user.user_id)
    other_org = cycle(); other_person = cycle(org_id=user.org_id)
    with engine.begin() as connection: connection.execute(table.insert(), [row.model_dump() for row in (own, other_org, other_person)])
    with Session(engine) as session:
        adapter = MemoryAdapter(session)
        conditions = service.scope(Cycle, user, "patrol_record:list")
        rows, total = asyncio.run(repo.page(adapter, Cycle, conditions, 1, 20))
        assert total == 2 and {row.id for row in rows} == {own.id, other_person.id}
        user.permission_scopes["patrol_record:list"] = "self"
        rows, total = asyncio.run(repo.page(adapter, Cycle, service.scope(Cycle, user, "patrol_record:list"), 1, 20))
        assert total == 1 and rows[0].id == own.id


@pytest.mark.parametrize("status", ["recorded", "pending", "archived"])
def test_report_six_forms_expands_rows_preserves_text_and_counts(status):
    row = cycle(status_code=status, reviewer_name_snapshot="旧线上复核人")
    answers = items(row); answers[0].result_code = "not_applicable"; answers[1].result_code = "unqualified"
    answers[1].issue_description = "=CMD危险公式" + "长问题" * 300
    answers[1].action_taken = "已安排整改"
    month = cycle(id=uuid4(), inspection_type_code="monthly", period_start=date(2026,11,1), period_end=date(2026,11,30), status_code="archived")
    pending = cycle(id=uuid4(), inspection_date=date(2026,11,18),status_code="draft")
    hazards = [hazard(id=uuid4(), elevator_id=row.elevator_id, status_code="passed" if index == 0 else "rectified") for index in range(35)]
    links = [(SimpleNamespace(hazard_id=h.id), row.id) for h in hazards]
    book = load_workbook(BytesIO(build_safety_workbook(date(2026,11,1),date(2026,11,30),row,[],{},[row,month,pending],
        {row.id:answers,month.id:items(month)},hazards,[],links,{},local_now())))
    assert "周排查_2026W48" in book.sheetnames and "月调度_202611" in book.sheetnames
    summary = book["检查汇总统计表"]
    assert [summary.cell(3,col).value for col in (4,5,6,7,8)] == [20,18,1,35,None]
    assert summary["K3"].value == "无此项 1 项"
    assert summary["I3"].value == row.inspector_name_snapshot and summary["J3"].value is None
    assert "旧线上复核人" not in book["周排查_2026W48"]["A2"].value
    assert row.reviewer_name_snapshot == "旧线上复核人"  # 历史审计保留，导出复核栏留空。
    assert summary["H4"].value is None and "历史未完成" in summary["K5"].value
    assert book["隐患整改闭环台账"]["A37"].value == 35
    assert all(book["隐患整改闭环台账"].cell(row,col).value is None for row in range(3,38) for col in range(6,11))
    assert all(book["周排查_2026W48"].cell(row,7).value is None for row in range(4,24))
    assert hazards[0].measures == "安排维修" and hazards[0].status_code == "passed"
    assert book["隐患整改闭环台账"].print_title_rows == "$1:$2"
    detail = book["补充明细"]
    recovered = "".join(str(detail.cell(index,5).value or "") for index in range(2,detail.max_row+1) if detail.cell(index,1).value==1)
    assert recovered == answers[1].issue_description
    assert all(cell.data_type != "f" for sheet in book for row_cells in sheet for cell in row_cells)
    assert book["电梯日常巡查记录表"]["A19"].value == "巡查值班人员"


def test_query_uses_effective_records_and_normalizes_legacy_states_without_rewriting(monkeypatch):
    from app.modules.patrol.elevator_cycle_schemas import CycleQuery
    engine=create_engine("sqlite://");metadata=MetaData()
    table=Table(Cycle.__tablename__,metadata,*[
        Column(col.name,JSON() if isinstance(col.type,JSONB) else col.type.copy(),primary_key=col.primary_key)
        for col in Cycle.__table__.columns])
    metadata.create_all(engine)
    user=actor("patrol_record:list")
    rows=[cycle(org_id=user.org_id,status_code=code,reviewer_name_snapshot="历史复核审计")
          for code in ("recorded","pending","archived","draft","returned","voided")]
    with engine.begin() as connection:
        connection.execute(table.insert(),[row.model_dump() for row in rows])
    class Context(MemoryAdapter):
        async def __aenter__(self): return self
        async def __aexit__(self,*args): pass
    with Session(engine) as sync:
        monkeypatch.setattr(service,"get_session_context",lambda:Context(sync))
        for status,total in (("recorded",3),("incomplete",2),("voided",1)):
            result=asyncio.run(service.list_cycles(user,CycleQuery(status_code=status)))
            assert result["total"]==total
            assert all(row["status_code"]==status and row["reviewer_name"] is None for row in result["list"])
        assert sync.get(Cycle,rows[2].id).status_code=="archived"
        assert sync.get(Cycle,rows[2].id).reviewer_name_snapshot=="历史复核审计"
    engine.dispose()


def test_empty_future_short_month_exports_without_fake_counts():
    row = cycle()
    book = load_workbook(BytesIO(build_safety_workbook(date(2028,2,1),date(2028,2,29),row,[],{},[],{},[],[],[],{},local_now())))
    assert len(book.sheetnames) == 6
    assert "无有效" in book["周排查检查表"]["A2"].value
    assert book["检查汇总统计表"]["D3"].value is None


@pytest.mark.parametrize("snapshot,fallback,expected", [
    ("来源巡查账号姓名", "其他取值", "来源巡查账号姓名"),
    (None, "历史首次巡查人", "历史首次巡查人"),
    (None, None, None),
])
def test_hazard_responsibility_column_uses_inspector_and_keeps_rectification_blank(snapshot, fallback, expected):
    row = cycle()
    entry = hazard(discoverer_name_snapshot=snapshot, assignee_name_snapshot="历史整改指派人")
    book = load_workbook(BytesIO(build_safety_workbook(date(2026,11,1),date(2026,11,30),row,[],{},[],{},
        [entry],[],[],{},local_now(), responsible_names={entry.id:fallback} if fallback else {})))
    ledger = book["隐患整改闭环台账"]
    assert ledger["G3"].value == expected
    assert ledger["D3"].value == entry.description
    assert all(ledger.cell(3,col).value is None for col in (6,8,9,10))
    assert entry.assignee_name_snapshot == "历史整改指派人"


def test_new_http_routes_are_denied_to_harness():
    from app.integrations.harness_api_policy import http_registry
    from app.modules.patrol.elevator_cycle_api import router

    blocked = {(row["method"], row["path"]) for row in http_registry().diagnostics if row["state"] == "blocked"}
    assert {(method, route.path) for route in router.routes for method in route.methods} <= blocked


def test_old_workflow_endpoints_cannot_save_drafts_or_review_records(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.auth.dependencies import get_current_user
    from app.modules.patrol.elevator_cycle_api import router
    app=FastAPI();app.include_router(router)
    user=actor("patrol_record:create","patrol_record:delete",PERM_HAZARD_LIST,PERM_HAZARD_CREATE)
    app.dependency_overrides[get_current_user]=lambda:user
    save=AsyncMock();monkeypatch.setattr(service,"save_cycle",save)
    filters=AsyncMock(return_value={"elevators": []})
    monkeypatch.setattr(service,"hazard_filter_options",filters)
    from fastapi.responses import JSONResponse
    @app.exception_handler(AppException)
    async def handler(request,exc):
        return JSONResponse(status_code=exc.status_code,content={"message":str(exc)})
    with TestClient(app,raise_server_exceptions=False) as client:
        # 已取消的送审入口明确报废；不创建记录、不读取真实数据库。
        assert client.post(f"/api/patrol/elevator-cycles/{uuid4()}/submit",json={}).status_code==410
        for action in ("approve","return"):
            assert client.post(f"/api/patrol/elevator-cycles/{uuid4()}/action",json={"version_no":1,"action":action,"note":"说明"}).status_code==422
        assert client.post("/api/patrol/elevator-cycles",json={"elevator_id":str(uuid4()),"inspection_type_code":"weekly","inspection_date":"2026-11-25","items":[]}).status_code==422
        for action in ("start","rectify","pass","fail","repair"):
            data={"version_no":1,"action":action,"note":"旧客户端请求","photo_ids":[str(uuid4())]}
            if action=="repair": data["repair_order_id"]=str(uuid4())
            assert client.post(f"/api/patrol/elevator-hazards/{uuid4()}/action",json=data).status_code==410
        assert client.get(f"/api/patrol/elevator-hazards/assignee-options?elevator_id={uuid4()}").status_code==410
        # 独立台账已提供只读筛选选项；不恢复线上整改责任人查询。
        response=client.get("/api/patrol/elevator-hazards/filter-options")
        assert response.status_code==200 and response.json()["data"]=={"elevators": []}
    save.assert_not_awaited()


def test_export_rejects_incomplete_hazard_scope(monkeypatch):
    permissions = ("patrol_record:list", "patrol_record:export", PERM_HAZARD_LIST)
    user = actor(*permissions); row = cycle(status_code="archived")
    class Context:
        async def __aenter__(self): return self
        async def __aexit__(self, *args): pass
    monkeypatch.setattr(report, "get_session_context", Context)
    monkeypatch.setattr(report.repo, "begin_report", AsyncMock())
    monkeypatch.setattr(report.daily_repo, "report_days", AsyncMock(return_value=[]))
    monkeypatch.setattr(report.repo, "report_cycles", AsyncMock(return_value=[row]))
    monkeypatch.setattr(report.daily_repo, "items_by_daily", AsyncMock(return_value={}))
    monkeypatch.setattr(report.repo, "items", AsyncMock(return_value=items(row)))
    monkeypatch.setattr(report.repo, "report_sources", AsyncMock(return_value=([],[(SimpleNamespace(hazard_id=uuid4()),row.id)])))
    monkeypatch.setattr(report.repo, "report_hazards", AsyncMock(return_value=[]))
    with pytest.raises(AppException, match="部分检查关联的隐患"):
        asyncio.run(report.export_safety_month(user, PatrolElevatorExport(elevator_id=row.elevator_id, month="2026-11")))


class FakeSession:
    def __init__(self):
        self.added = []; self.commit = AsyncMock(); self.rollback = AsyncMock()
    async def __aenter__(self): return self
    async def __aexit__(self, *args): return False
    async def flush(self): pass
    def add(self, row): self.added.append(row)


@pytest.mark.parametrize("kind", ["daily", "weekly"])
@pytest.mark.parametrize("can_read", [False, True])
def test_hazard_photos_respect_original_inspection_access(monkeypatch, kind, can_read):
    import importlib
    from app.modules.patrol import service as daily_service
    row=hazard(discoverer_user_id=uuid4(),discoverer_name_snapshot="巡查人")
    source=SimpleNamespace(daily_item_id=uuid4() if kind=="daily" else None,cycle_item_id=uuid4() if kind!="daily" else None)
    inspection=SimpleNamespace(id=uuid4(),inspection_date=row.discovered_on,inspection_type_code=kind)
    record=SimpleNamespace(id=uuid4()) if kind=="daily" else None
    item=SimpleNamespace(item_name_snapshot="门锁检查")
    photo=SimpleNamespace(id=uuid4(),url="/authorized-photo")
    session=FakeSession()
    monkeypatch.setattr(service,"get_session_context",lambda:session)
    monkeypatch.setattr(service,"required",AsyncMock(return_value=row))
    monkeypatch.setattr(service.repo,"sources",AsyncMock(return_value=[source]))
    monkeypatch.setattr(service.repo,"source_history",AsyncMock(return_value=(item,inspection,record)))
    monkeypatch.setattr(service.repo,"events",AsyncMock(return_value=[]))
    monkeypatch.setattr(daily_service,"_can_read_patrol_files",AsyncMock(return_value=can_read))
    monkeypatch.setattr(service,"_cycle_files",AsyncMock(return_value=can_read))
    reader=AsyncMock(side_effect=lambda session,business,ids:[] if business==service.HAZARD_BUSINESS else [photo])
    monkeypatch.setattr(service.files,"list_for_business",reader)
    monkeypatch.setattr(importlib.import_module("app.modules.file.service"),"file_item",lambda photo:{"id":str(photo.id),"url":photo.url})
    result=asyncio.run(service.hazard_detail(actor(PERM_HAZARD_LIST),row.id))
    assert len(result["sources"][0]["photos"])==int(can_read)
    assert result["discoverer_name"]=="巡查人" and "overdue" not in result
    assert "assignee_user_id" not in result and "deadline" not in result and "status_code" not in result
    if not can_read:
        assert all(call.args[1]==service.HAZARD_BUSINESS for call in reader.await_args_list)


def test_direct_save_records_current_account_blank_reviewer_and_evidence_once(monkeypatch):
    user=actor("patrol_record:create");session=FakeSession()
    location=SimpleNamespace(id=uuid4(),org_id=user.org_id,latitude=27,longitude=111,coordinate_system_code="gcj02",location_name="现场位置")
    device=SimpleNamespace(id=uuid4(),org_id=user.org_id,location_id=location.id,is_active=True,
                           elevator_name="电梯",equipment_no="E1",ledger_no="L1",manager_name="管理员")
    monkeypatch.setattr(service,"get_session_context",lambda:session)
    monkeypatch.setattr(service.devices,"device",AsyncMock(return_value=device))
    monkeypatch.setattr(service.devices,"org_name",AsyncMock(return_value="校区"))
    monkeypatch.setattr(service,"require_location_for_user",AsyncMock(return_value=location))
    monkeypatch.setattr(service.patrol_repo,"point_for_location",AsyncMock(return_value=SimpleNamespace(is_active=True,deleted_at=None,radius_m=100)))
    monkeypatch.setattr(service.repo,"occupied",AsyncMock(return_value=None))
    monkeypatch.setattr(service.repo,"items",AsyncMock(return_value=[]))
    monkeypatch.setattr(service.repo,"cycle_hazard_links",AsyncMock(return_value={}))
    bind=AsyncMock();monkeypatch.setattr(service.files,"bind",bind)
    payload=CycleWrite(elevator_id=device.id,inspection_type_code="weekly",inspection_date=local_now().date(),
        items=[dict(item_key=key,result_code="qualified") for key in CYCLE_ITEMS["weekly"]],
        latitude=27,longitude=111,photo_ids=[uuid4()])
    result=asyncio.run(service.save_cycle(user,payload))
    row=next(added for added in session.added if isinstance(added,Cycle))
    event=next(added for added in session.added if isinstance(added,Event))
    assert result["status_code"]=="recorded" and row.status_code=="recorded"
    assert row.inspector_user_id==user.user_id and row.inspector_name_snapshot==user.display_name
    assert row.reviewer_user_id is row.reviewer_name_snapshot is row.reviewed_at is None
    assert result["reviewer_name"] is None and row.submitted_at.tzinfo
    assert event.distance_m==0 and event.radius_m_snapshot==100 and event.location_id==location.id
    assert bind.await_args.kwargs["business_sub_id"]==event.id
    session.commit.assert_awaited_once()


def test_void_requires_delete_permission(monkeypatch):
    user=actor(PERM_HAZARD_CREATE);session=FakeSession()
    monkeypatch.setattr(service,"get_session_context",lambda:session)
    with pytest.raises(AppException) as failure:
        asyncio.run(service.act_cycle(user,uuid4(),CycleAction(version_no=1,action="void",note="重复")))
    assert failure.value.status_code==403
    session.commit.assert_not_awaited()


def test_mine_query_cannot_be_used_to_request_everyone(monkeypatch):
    from app.modules.patrol.elevator_cycle_schemas import CycleQuery
    user = actor("patrol_record:mine")
    with pytest.raises(AppException) as failure:
        asyncio.run(service.list_cycles(user, CycleQuery(mine=False)))
    assert failure.value.status_code == 403


def test_legacy_recheck_request_is_rejected_without_writes(monkeypatch):
    user = actor("patrol_hazard:rectify")
    session = FakeSession(); monkeypatch.setattr(service, "get_session_context", lambda: session)
    with pytest.raises(AppException) as failure:
        asyncio.run(service.act_hazard(user, uuid4(), HazardAction(version_no=1, action="pass", note="通过", photo_ids=[uuid4()])))
    assert failure.value.status_code == 410
    session.commit.assert_not_awaited()


@pytest.mark.parametrize("missing", ["patrol_record:list", PERM_HAZARD_CREATE])
def test_register_hazard_requires_source_read_and_create_scopes(missing):
    user = actor(*[permission for permission in ("patrol_record:list", PERM_HAZARD_CREATE) if permission != missing])
    with pytest.raises(AppException): service.source_scopes(user, "daily")


def test_source_link_rejects_other_elevator(monkeypatch):
    user = actor(PERM_HAZARD_CREATE)
    session = FakeSession(); row = hazard()
    monkeypatch.setattr(service, "get_session_context", lambda: session)
    monkeypatch.setattr(service, "required", AsyncMock(return_value=row))
    inspection = cycle(org_id=row.org_id)
    monkeypatch.setattr(service, "_source", AsyncMock(return_value=(None, inspection)))
    payload = HazardSourceWrite(cycle_item_id=uuid4())
    with pytest.raises(AppException, match="同一电梯"): asyncio.run(service.link_hazard(user, row.id, payload))
    session.commit.assert_not_awaited()


def test_unchanged_source_link_is_idempotent(monkeypatch):
    user = actor(PERM_HAZARD_CREATE); row = hazard(); session=FakeSession()
    monkeypatch.setattr(service, "get_session_context", lambda: session)
    monkeypatch.setattr(service, "required", AsyncMock(return_value=row))
    monkeypatch.setattr(service, "_source", AsyncMock(return_value=(None, cycle(elevator_id=row.elevator_id, org_id=row.org_id))))
    monkeypatch.setattr(service.repo, "source_link", AsyncMock(return_value=uuid4()))
    asyncio.run(service.link_hazard(user, row.id, HazardSourceWrite(cycle_item_id=uuid4())))
    assert not session.added and row.version_no == 1


def test_repair_reference_requires_actual_permission_and_same_org(monkeypatch):
    from app.modules.repair_order.service import service as repairs, repository
    row = SimpleNamespace(id=uuid4(), org_id=uuid4(), order_no="R1", status_code="completed")
    user = actor("repair_order:detail")
    user.permission_scopes["repair_order:detail"]="all"
    monkeypatch.setattr(repository, "reference_for_business", AsyncMock(return_value=row))
    result=asyncio.run(repairs.reference_for_business(None, row.id, org_id=row.org_id, user=user))
    assert result == {"id":str(row.id),"order_no":"R1","status_code":"completed"}
    with pytest.raises(AppException): asyncio.run(repairs.reference_for_business(None, row.id, org_id=uuid4(), user=user))
    user.permissions=[]
    with pytest.raises(AppException): asyncio.run(repairs.reference_for_business(None, row.id, org_id=row.org_id, user=user))


@pytest.mark.parametrize("kind,inline", [("weekly", False), ("weekly", True), ("monthly", True)])
@pytest.mark.parametrize("legacy_status", [None, "draft", "returned"])
def test_cycle_hazard_registration_and_offline_report_with_real_repositories(monkeypatch, kind, inline, legacy_status):
    """只替换跨模块账号/位置/附件边界，巡查表的读写使用真实 Repository。"""
    from app.modules.patrol.models import PatrolElevator, PatrolPoint
    from app.modules.organization.models import SysOrg
    from app.modules.patrol.elevator_cycle_schemas import HazardWrite, HazardQuery
    engine = create_engine("sqlite://")
    metadata = MetaData(); tables={}
    models=(Cycle, Item, Event, Hazard, Source, HazardEvent, PatrolElevator, PatrolElevatorDaily, PatrolElevatorItem, PatrolRecord, PatrolPoint, SysOrg)
    for model in models:
        tables[model]=Table(model.__tablename__, metadata, *[
            Column(column.name, JSON() if isinstance(column.type,JSONB) else column.type.copy(), primary_key=column.primary_key)
            for column in model.__table__.columns])
    metadata.create_all(engine)
    checker=actor("patrol_record:create","patrol_record:mine","patrol_record:list",PERM_HAZARD_CREATE,PERM_HAZARD_LIST,"patrol_record:export")
    checker.permissions.remove(PERM_HAZARD_CREATE)
    checker.permissions.remove("patrol_record:list")
    reviewer=actor("patrol_record:list",PERM_HAZARD_LIST,"patrol_hazard:recheck","patrol_record:export")
    reviewer.org_id=checker.org_id
    assignee=actor(PERM_HAZARD_LIST,"patrol_hazard:rectify");assignee.org_id=checker.org_id
    for permission in assignee.permissions: assignee.permission_scopes[permission]="related"
    location=SimpleNamespace(id=uuid4(), org_id=checker.org_id, latitude=27, longitude=111, coordinate_system_code="gcj02", location_name="测试位置")
    device=PatrolElevator(org_id=checker.org_id,location_id=location.id,elevator_name="教学楼电梯",equipment_no="E1",ledger_no="L1",manager_name="负责人")
    with engine.begin() as connection:
        connection.execute(tables[PatrolElevator].insert(),device.model_dump())
        connection.execute(tables[SysOrg].insert(),SysOrg(id=checker.org_id,org_name="测试学校").model_dump())

    class AsyncAdapter(MemoryAdapter):
        async def __aenter__(self): return self
        async def __aexit__(self,*args):
            if args[0]: self.session.rollback()
        async def flush(self): self.session.flush()
        async def commit(self): self.session.commit()
        async def rollback(self): self.session.rollback()
        async def execute(self,statement): return self.session.execute(statement)
        def add(self,row): self.session.add(row)

    with Session(engine,expire_on_commit=False) as sync:
        legacy_row = None
        if legacy_status:
            today = local_now().date()
            start, end = service.period(kind, today)
            legacy_row = cycle(org_id=checker.org_id, elevator_id=device.id, inspection_type_code=kind,
                inspection_date=today, period_start=start, period_end=end, status_code=legacy_status,
                created_by=checker.user_id, inspector_name_snapshot="旧检查人", reviewer_user_id=reviewer.user_id,
                reviewer_name_snapshot="旧复核人", reviewed_at=local_now())
            sync.add(legacy_row)
            sync.add(items(legacy_row)[0])
            sync.commit()
        adapter=AsyncAdapter(sync)
        monkeypatch.setattr(service,"get_session_context",lambda:adapter)
        monkeypatch.setattr(report,"get_session_context",lambda:adapter)
        monkeypatch.setattr(service,"require_location_for_user",AsyncMock(return_value=location))
        monkeypatch.setattr(service.patrol_repo,"point_for_location",AsyncMock(return_value=SimpleNamespace(is_active=True,deleted_at=None,radius_m=100)))
        monkeypatch.setattr(service.files,"bind",AsyncMock())
        monkeypatch.setattr(service.files,"list_for_business",AsyncMock(return_value=[]))
        monkeypatch.setattr(report.repo,"begin_report",AsyncMock())

        async def flow():
            today=local_now().date()
            answers=[{"item_key":key,"result_code":"qualified"} for key in CYCLE_ITEMS[kind]]
            answers[0].update(result_code="unqualified",issue_description="登记证待更新")
            if inline:
                answers[0]["hazard"]=dict(risk_level_code="general")
                answers[1].update(result_code="unqualified",issue_description="第二项异常说明")
            expected_hazards = 2 if inline else 1
            payload=CycleWrite(elevator_id=device.id,inspection_type_code=kind,inspection_date=today,items=answers,
                               latitude=27,longitude=111,photo_ids=[uuid4()])
            # 复合保存失败应整体回滚；无需独立隐患登记授权。
            service.files.bind.side_effect=AppException("现场照片校验失败")
            with pytest.raises(AppException): await service.save_cycle(checker,payload)
            assert len(sync.exec(select(Cycle)).all()) == (1 if legacy_status else 0)
            assert len(sync.exec(select(Item)).all()) == (1 if legacy_status else 0)
            for model in (Event,Hazard,Source,HazardEvent): assert sync.exec(select(model)).all()==[]
            service.files.bind.side_effect=None
            saved=await service.save_cycle(checker,payload)
            from uuid import UUID
            cycle_id=UUID(saved["id"])
            if legacy_row: assert cycle_id==legacy_row.id
            with pytest.raises(AppException,match="已有有效巡查"): await service.save_cycle(checker,payload)
            detail=await service.cycle_detail(checker,cycle_id,mine=True)
            assert detail["status_code"]=="recorded" and len(detail["events"])==1 and detail["reviewer_name"] is None
            assert sync.get(Cycle,cycle_id).inspector_user_id==checker.user_id
            assert sync.get(Cycle,cycle_id).reviewer_user_id is sync.get(Cycle,cycle_id).reviewed_at is None
            item_id=UUID(detail["items"][0]["id"])
            hazard_id=UUID(detail["items"][0]["hazard_id"])
            registrar=checker
            hazard_row=sync.get(Hazard,hazard_id)
            assert hazard_row.discoverer_user_id==checker.user_id and hazard_row.discoverer_name_snapshot==checker.display_name
            assert hazard_row.created_by==registrar.user_id
            assert hazard_row.measures is hazard_row.assignee_user_id is hazard_row.assignee_name_snapshot is hazard_row.deadline is None
            assert hazard_row.status_code=="recorded" and len(sync.exec(select(Hazard)).all())==expected_hazards
            assert hazard_row.risk_level_code == ("general" if inline else "unassessed")
            assert sync.exec(select(Source).where(Source.cycle_item_id==item_id)).one().hazard_id==hazard_id
            assert len(sync.exec(select(Source)).all())==expected_hazards
            # related 按本人发现/登记过滤，不能借旧的“责任人”范围读取他人记录。
            checker.permission_scopes[PERM_HAZARD_LIST]="related"
            assert (await service.list_hazards(checker,HazardQuery()))["total"]==expected_hazards
            assert (await service.list_hazards(assignee,HazardQuery()))["total"]==0
            result=await service.hazard_detail(checker,hazard_id)
            assert result["discoverer_name"]==checker.display_name and result["sources"][0]["item_name"]
            assert "overdue" not in result and "status_code" not in result and "measures" not in result
            exported=await report.export_safety_month(reviewer,PatrolElevatorExport(elevator_id=device.id,month=today.strftime('%Y-%m')))
            book=load_workbook(BytesIO(exported))
            assert book["检查汇总统计表"]["D3"].value==len(CYCLE_ITEMS[kind])
            assert book["检查汇总统计表"]["J3"].value is None and book["检查汇总统计表"]["H3"].value is None
            assert all(book["隐患整改闭环台账"].cell(3,col).value is None for col in (6,8,9,10))
            assert book["隐患整改闭环台账"]["G3"].value == checker.display_name
            assert book["隐患整改闭环台账"]["D3"].value == hazard_row.description
        asyncio.run(flow())


@pytest.mark.parametrize("failure", ["hazard", "evidence"])
def test_daily_inline_hazards_are_atomic_and_can_retry_after_validation_failure(monkeypatch, failure):
    from datetime import timedelta
    from app.modules.patrol import service as daily_service
    from app.modules.patrol.models import PatrolElevator, PatrolPoint
    from app.modules.patrol.schemas import PatrolCheckinWrite
    user=actor("patrol_record:create")
    assignee_id=uuid4()
    location=SimpleNamespace(id=uuid4(),org_id=user.org_id,latitude=27,longitude=111,location_name="现场位置")
    device=PatrolElevator(org_id=user.org_id,location_id=location.id,elevator_name="测试电梯",
                         equipment_no="E1",ledger_no="L1",manager_name="管理人员")
    point=PatrolPoint(org_id=user.org_id,location_id=location.id,patrol_area_key="logistics",
                      point_name="现场位置",latitude=27,longitude=111,radius_m=100)
    engine=create_engine("sqlite://")
    metadata=MetaData()
    models=(PatrolRecord,PatrolElevatorDaily,PatrolElevatorItem,PatrolElevator,PatrolPoint,Hazard,Source,HazardEvent)
    for model in models:
        Table(model.__tablename__,metadata,*[
            Column(column.name,JSON() if isinstance(column.type,JSONB) else column.type.copy(),primary_key=column.primary_key)
            for column in model.__table__.columns])
    metadata.create_all(engine)

    class Adapter(MemoryAdapter):
        async def __aenter__(self): return self
        async def __aexit__(self,*args):
            if args[0]: self.session.rollback()
        async def flush(self): self.session.flush()
        async def commit(self): self.session.commit()
        def add(self,row): self.session.add(row)

    with Session(engine,expire_on_commit=False) as sync:
        sync.add(device);sync.add(point);sync.commit()
        adapter=Adapter(sync)
        monkeypatch.setattr(daily_service,"get_session_context",lambda:adapter)
        monkeypatch.setattr(daily_service.service,"_checkin_point",AsyncMock(return_value=(point,location)))
        monkeypatch.setattr(daily_service.repository,"department_name",AsyncMock(return_value="后勤科"))
        monkeypatch.setattr(daily_service.elevator_service.repo,"org_name",AsyncMock(return_value="测试校区"))
        monkeypatch.setattr(daily_service.file_service,"bind",AsyncMock())
        monkeypatch.setattr(daily_service.file_service,"items_for_business",AsyncMock(side_effect=lambda session,business,ids:{key:[] for key in ids}))
        today=local_now().date()
        results={key:"normal" for key in DAILY_ITEMS}
        key=next(iter(results));results[key]="abnormal"
        second_key=list(results)[1];results[second_key]="maintenance_notified"
        payload=PatrolCheckinWrite(point_id=point.id,latitude=27,longitude=111,result_code="abnormal",
            remark="门锁损坏",photo_ids=[uuid4()],elevator=dict(elevator_id=device.id,results=results,
            hazards=[dict(item_key=key,description="门锁损坏",risk_level_code="major")]))
        original_create=service.create_hazard_in_session
        if failure=="hazard":
            async def fail_after_hazard(*args,**kwargs):
                await original_create(*args,**kwargs)
                raise AppException("模拟登记事件失败")
            monkeypatch.setattr(service,"create_hazard_in_session",fail_after_hazard)
        if failure=="evidence":
            payload.elevator.hazards=[]
            daily_service.file_service.bind.side_effect=AppException("照片已失效")

        async def flow():
            with pytest.raises(AppException): await daily_service.service.check_in(payload,user)
            for model in (PatrolRecord,PatrolElevatorDaily,PatrolElevatorItem,Hazard,Source,HazardEvent):
                assert sync.exec(select(model)).all()==[]
            monkeypatch.setattr(service,"create_hazard_in_session",original_create)
            daily_service.file_service.bind.side_effect=None
            record=await daily_service.service.check_in(payload,user)
            assert record["elevator"]["elevator_name"]=="测试电梯"
            assert len(sync.exec(select(PatrolRecord)).all())==1
            assert len(sync.exec(select(PatrolElevatorItem)).all())==14
            all_sources=sync.exec(select(Source)).all()
            assert len(all_sources)==len(sync.exec(select(Hazard)).all())==2
            source=next(link for link in all_sources if sync.get(PatrolElevatorItem,link.daily_item_id).item_key==key)
            hazard_row=sync.get(Hazard,source.hazard_id)
            assert source.hazard_id==hazard_row.id and source.cycle_item_id is None
            assert sync.get(PatrolElevatorItem,source.daily_item_id).item_key==key
            assert hazard_row.discoverer_user_id==user.user_id and hazard_row.status_code=="recorded"
            assert hazard_row.description=="门锁损坏"
            assert hazard_row.risk_level_code==("unassessed" if failure=="evidence" else "major")
            assert hazard_row.measures is hazard_row.assignee_user_id is hazard_row.deadline is None
        asyncio.run(flow())
    engine.dispose()
