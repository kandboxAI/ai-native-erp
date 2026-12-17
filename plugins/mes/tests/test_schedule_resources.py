"""生产资源维护专项：真实内存事务、资格有效期、日历例外与授权；不连接业务库。"""
import asyncio
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta
from types import SimpleNamespace as NS
from uuid import uuid4
from zoneinfo import ZoneInfo
import pytest
from pydantic import ValidationError
from sqlalchemy import select, func
from app.core.exceptions import AppException
from app.modules.masterdata.models import MdPerson
from app.modules.mes import schedule_resource_service as module
from app.modules.mes.schedule_resource_service import service, within_calendar
from app.modules.mes.schedule_resource_schemas import PersonBody, QualificationBody, CalendarBody, CalendarExceptionBody, CalendarQuery
from app.modules.mes.workforce_models import MesProductionPerson, MesPersonProcess
from app.modules.mes.archive_models import MesEquipment, MesProcess
from app.modules.mes.calendar_models import MesResourceCalendar, MesResourceCalendarPeriod, MesResourceCalendarException
from app.modules.mes.calendar_windows import effective_windows
from test_schedule_trial_repository import store

TZ = ZoneInfo("Asia/Shanghai")
START = datetime(2030, 11, 11, 8, tzinfo=TZ)


@pytest.fixture
def state(store, monkeypatch):
    actor = store.actor
    for permission in (module.LIST, module.MANAGE):
        actor.permissions.append(permission)
        actor.permission_scopes[permission] = "organization"
    actor.enabled_plugin_keys = ["mes"]
    class Adapter:
        async def execute(self, statement): return store.session.execute(statement)
        def add(self, row): store.session.add(row)
        async def flush(self): store.session.flush()
        async def commit(self): store.session.commit()
    @asynccontextmanager
    async def context():
        try: yield Adapter()
        except BaseException: store.session.rollback(); raise
    async def lock(*args): pass
    monkeypatch.setattr(module, "get_session_context", context)
    monkeypatch.setattr(module.archive_repository, "lock_organization", lock)
    person = asyncio.run(service.save_person(PersonBody(org_id=store.org, person_no="P1", full_name="内存测试员工"), actor))
    process = MesProcess(org_id=store.org, process_no="PROC", process_name="试验工艺", created_by=actor.user_id)
    store.session.add(process); store.session.commit()
    return NS(**vars(store), person=person, process=process)


def calendar_body(state):
    return CalendarBody(org_id=state.org, production_person_id=state.person["id"], calendar_name="正常班", valid_from=date(2030, 11, 11),
        periods=[dict(weekday_no=1, period_type_code=kind, start_minute_of_day=a, end_minute_of_day=b)
            for kind, a, b in (("work",480,720),("lunch",720,810),("work",810,1080))])


def test_person_identity_uses_master_data_and_does_not_create_login(state):
    assert state.session.scalar(select(func.count()).select_from(MdPerson)) == 1
    assert state.session.scalar(select(MdPerson)).user_id is None
    body = PersonBody(org_id=state.org, person_no="P2", full_name="内存测试员工")
    with pytest.raises(AppException): asyncio.run(service.save_person(body, state.actor))
    assert state.session.scalar(select(func.count()).select_from(MesProductionPerson)) == 1


def test_confirmed_namesakes_have_distinct_identity_and_number(state):
    body = PersonBody(org_id=state.org, person_no="P2", full_name="内存测试员工",
                      job_title_snapshot="另一岗位", is_namesake_confirmed=True)
    second = asyncio.run(service.save_person(body, state.actor))
    assert second["party_id"] != state.person["party_id"]
    assert state.session.scalar(select(func.count()).select_from(MesProductionPerson)) == 2
    with pytest.raises(AppException, match="人员编号"):
        asyncio.run(service.save_person(body, state.actor))


def test_skill_cannot_overlap_and_stale_version_is_rejected(state):
    body = QualificationBody(org_id=state.org, process_id=state.process.id, valid_from=START)
    row = asyncio.run(service.save_qualification(state.person["id"], body, state.actor))
    with pytest.raises(AppException): asyncio.run(service.save_qualification(state.person["id"], body, state.actor))
    body.version_no = row["version_no"] + 1
    with pytest.raises(AppException): asyncio.run(service.save_qualification(state.person["id"], body, state.actor, row["id"]))
    assert state.session.scalar(select(func.count()).select_from(MesPersonProcess)) == 1


def test_adjacent_qualifications_are_allowed_and_foreign_process_is_denied(state):
    first = QualificationBody(org_id=state.org, process_id=state.process.id, valid_from=START, valid_to=START+timedelta(days=1))
    asyncio.run(service.save_qualification(state.person["id"], first, state.actor))
    second = QualificationBody(org_id=state.org, process_id=state.process.id, valid_from=first.valid_to)
    asyncio.run(service.save_qualification(state.person["id"], second, state.actor))
    second.org_id = uuid4()
    with pytest.raises(AppException): asyncio.run(service.save_qualification(state.person["id"], second, state.actor))


def test_calendar_updates_keep_old_periods_and_reject_overlapping_dates(state):
    body = calendar_body(state)
    row = asyncio.run(service.save_calendar(body, state.actor))
    with pytest.raises(AppException): asyncio.run(service.save_calendar(body, state.actor))
    body.version_no = row["version_no"]
    body.calendar_name = "调整班次"
    asyncio.run(service.save_calendar(body, state.actor, row["id"]))
    assert state.session.scalar(select(func.count()).select_from(MesResourceCalendarPeriod)) == 6
    assert state.session.scalar(select(func.count()).select_from(MesResourceCalendarPeriod).where(MesResourceCalendarPeriod.deleted_at.is_(None))) == 3


def test_calendar_list_filters_by_visible_resource_identity_before_pagination(state):
    person = asyncio.run(service.save_calendar(calendar_body(state), state.actor))
    later = calendar_body(state)
    state.session.get(MesResourceCalendar, person["id"]).valid_to = date(2030, 11, 12)
    later.valid_from = date(2030, 11, 12)
    state.session.commit()
    second = asyncio.run(service.save_calendar(later, state.actor))
    machine = MesEquipment(org_id=state.org, created_by=state.user, equipment_no="NC_01", equipment_name="二号车床")
    state.session.add(machine)
    state.session.flush()
    equipment_body = CalendarBody.model_validate(dict(calendar_body(state).model_dump(),
        production_person_id=None, equipment_id=machine.id, calendar_name="设备正常班"))
    equipment = asyncio.run(service.save_calendar(equipment_body, state.actor))

    def page(kind, resource_keyword="", **parameters):
        query = CalendarQuery(resource_kind=kind, resource_keyword=resource_keyword, **parameters)
        return asyncio.run(service.calendar_page(query, state.actor))

    found = page("person", "  测试员工  ", page_size=1)
    assert found["total"] == 2 and len(found["items"]) == 1
    row, = found["items"]
    assert (row["resource_name"], row["resource_no"]) == ("内存测试员工", "P1")
    assert {row["id"], page("person", "p1", page=2, page_size=1)["items"][0]["id"]} == {person["id"], second["id"]}
    assert page("equipment", "车床", keyword="设备正常班")["items"][0]["id"] == equipment["id"]
    assert page("equipment", "nc_01")["items"][0]["resource_name"] == "二号车床"
    assert page("person", "车床")["total"] == 0 and page("equipment", "%")["total"] == 0
    assert page("person", org_id=uuid4())["total"] == 0

    state.actor.permission_scopes[module.LIST] = "self"
    state.session.get(MesProductionPerson, state.person["id"]).created_by = state.other
    state.session.commit()
    restricted = page("person")
    assert restricted["total"] == 2
    assert all(item["resource_name"] is None and item["resource_no"] is None for item in restricted["items"])
    assert page("person", "测试员工")["total"] == 0


def test_resource_permissions_and_plugin_state_cannot_be_bypassed(state):
    state.actor.enabled_plugin_keys = []
    with pytest.raises(AppException): asyncio.run(service.save_calendar(calendar_body(state), state.actor))


def test_resource_http_permissions_and_calendar_validation_before_service(state,monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.auth.dependencies import get_current_user
    from app.modules.mes.schedule_resource_api import router
    from unittest.mock import AsyncMock
    app=FastAPI();app.include_router(router,prefix="/api/mes")
    app.dependency_overrides[get_current_user]=lambda:state.actor
    page=AsyncMock(return_value=dict(items=[],total=0,page=1,page_size=20))
    monkeypatch.setattr(service,"page",page)
    calendar_page = AsyncMock(return_value=dict(items=[], total=0, page=1, page_size=20))
    monkeypatch.setattr(service, "calendar_page", calendar_page)
    with TestClient(app) as client:
        assert client.get("/api/mes/schedule-resources/people").status_code==200
        url = "/api/mes/schedule-resources/calendar-list"
        assert client.get(url, params={"resource_kind": "person", "resource_keyword": "P1"}).status_code == 200
        assert calendar_page.call_args.args[0].resource_keyword == "P1"
        assert client.get(url, params={"resource_kind": "unknown"}).status_code == 422
        assert url not in client.get("/openapi.json").json()["paths"]
        state.actor.permissions=["mes:schedule_resource:list"]
        assert client.post("/api/mes/schedule-resources/calendars",json={}).status_code==403
        state.actor.permissions.append("mes:schedule_resource:manage")
        assert client.post("/api/mes/schedule-resources/calendars",json={}).status_code==422


@pytest.mark.parametrize("changes", ["overlap", "timezone", "both_resources", "backwards"])
def test_invalid_calendar_contract_rejected(changes, state):
    body = calendar_body(state).model_dump()
    if changes == "overlap": body["periods"][1]["start_minute_of_day"] = 700
    if changes == "timezone": body["timezone_name"] = "Not/A_Zone"
    if changes == "both_resources": body["equipment_id"] = uuid4()
    if changes == "backwards": body["valid_to"] = date(2030,11,10)
    with pytest.raises(ValidationError): CalendarBody(**body)


def test_exceptions_are_versioned_and_limited_to_parent_effective_dates(state):
    row = asyncio.run(service.save_calendar(calendar_body(state), state.actor))
    body = CalendarExceptionBody(org_id=state.org, start_at=START+timedelta(hours=1), end_at=START+timedelta(hours=2),
        exception_type_code="unavailable", reason="维修")
    saved = asyncio.run(service.save_exception(row["id"], body, state.actor))
    assert saved["calendar_id"] == row["id"]
    assert state.session.get(MesResourceCalendar,row["id"]).version_no == 2
    body.start_at = START - timedelta(days=1)
    with pytest.raises(AppException): asyncio.run(service.save_exception(row["id"], body, state.actor))


def test_right_open_calendar_allows_exception_ending_at_expiry_midnight():
    assert within_calendar(START, datetime(2030,11,12,tzinfo=TZ), date(2030,11,11),date(2030,11,12),"Asia/Shanghai")


def test_absence_overrides_overtime_and_does_not_become_lunch(state):
    body=calendar_body(state)
    c=NS(id=uuid4(), org_id=state.org, timezone_name="Asia/Shanghai", valid_from=body.valid_from, valid_to=None, is_active=True, deleted_at=None)
    periods=[NS(**p.model_dump(), calendar_id=c.id, org_id=c.org_id,is_active=True,deleted_at=None) for p in body.periods]
    exceptions=[NS(calendar_id=c.id,is_active=True,deleted_at=None,start_at=START,end_at=START+timedelta(hours=4),exception_type_code="extra_available"),
        NS(calendar_id=c.id,is_active=True,deleted_at=None,start_at=START+timedelta(hours=1),end_at=START+timedelta(hours=2),exception_type_code="unavailable")]
    result=effective_windows(c,periods,exceptions,body.valid_from)
    assert result["work"][0] == (START,START+timedelta(hours=1))
    assert result["work"][1][0] == START+timedelta(hours=2)
    assert not any(a <= START+timedelta(hours=1,minutes=30) < b for a,b in result["auto"])


def test_login_binding_is_scoped_and_preserves_person_and_skills(state, monkeypatch):
    uid, other = uuid4(), uuid4()
    identifier = state.person["id"]
    actor = state.actor
    async def choices(session, user, org, permission, *, user_ids=None, **options):
        assert permission == module.MANAGE and org == state.org
        return [dict(user_id=uid, display_name="内存测试员工", department_name="生产部",
                     account_label="***123", positions=["操作员"])] if not user_ids or uid in user_ids else []
    monkeypatch.setattr(module, "login_account_options", choices)

    def update(version, **changes):
        body = PersonBody(org_id=state.org, version_no=version, person_no="P1", full_name="内存测试员工", **changes)
        return asyncio.run(service.save_person(body, actor, identifier))

    asyncio.run(service.save_qualification(identifier, QualificationBody(
        org_id=state.org, process_id=state.process.id, valid_from=START), actor))
    version = state.session.get(MesProductionPerson, identifier).version_no
    with pytest.raises(AppException, match="可选范围"):
        update(version, login_user_id=other)
    linked = update(version, login_user_id=uid)
    unchanged = update(linked["version_no"], job_title_snapshot="操作员")
    info = asyncio.run(service.detail("people", identifier, actor))
    assert info["login_account"]["user_id"] == uid and info["is_login_bound"]
    assert asyncio.run(service.login_accounts(state.org, "", actor))[0]["is_bound"]
    with pytest.raises(AppException, match="已关联其他"):
        asyncio.run(service.save_person(PersonBody(org_id=state.org, person_no="P2",
            full_name="内存测试员工", login_user_id=uid), actor))
    with pytest.raises(AppException, match="已被修改"):
        update(version, login_user_id=None)
    update(unchanged["version_no"], login_user_id=None)
    info = asyncio.run(service.detail("people", identifier, actor))
    assert not info["is_login_bound"] and info["party_id"] == state.person["party_id"]
    assert len(info["qualifications"]) == 1
    assert state.session.scalar(select(MdPerson)).user_id is None
    actor.permissions.remove(module.MANAGE)
    with pytest.raises(AppException, match="缺少"):
        asyncio.run(service.login_accounts(state.org, "", actor))


def test_login_explicit_unlink_keeps_shared_identity(state):
    master = state.session.scalar(select(MdPerson))
    master.user_id = uuid4()
    uid = master.user_id
    state.session.commit()
    body = PersonBody(org_id=state.org, person_no="P1", version_no=state.person["version_no"], login_user_id=None)
    asyncio.run(service.save_person(body, state.actor, state.person["id"]))
    info = asyncio.run(service.detail("people", state.person["id"], state.actor))
    assert not info["is_login_bound"] and master.user_id == uid


def test_account_search_scopes_and_masks_namesakes():
    from sqlalchemy import Column, JSON, MetaData, Table, create_engine
    from sqlalchemy.dialects.postgresql import JSONB
    from sqlalchemy.orm import Session
    from app.modules.user_profile.repository import (
        AuthMembership, AuthUser, SysDepartment, SysOrg, SysUser, SysUserPosition,
    )
    from app.modules.position.models import SysPosition
    from app.modules.user_profile.public import login_account_options

    engine = create_engine("sqlite://")
    meta = MetaData()
    org, tenant, department, position = uuid4(), uuid4(), uuid4(), uuid4()
    actor = NS(org_id=org, org_ids=[org], user_id=uuid4(), tenant_id=tenant, department_id=department,
               permissions=[module.MANAGE], permission_scopes={module.MANAGE: "organization"},
               org_access_mode_code="selected", data_scope_code="organization")
    with Session(engine) as db:
        db.connection().exec_driver_sql("ATTACH DATABASE ':memory:' AS public")
        tables = {}
        for model in (SysOrg, SysDepartment, SysUser, AuthUser, AuthMembership, SysUserPosition, SysPosition, MdPerson):
            tables[model] = Table(model.__tablename__, meta, *(
                Column(c.name, JSON() if isinstance(c.type, JSONB) else c.type, primary_key=c.primary_key)
                for c in model.__table__.columns
            ), schema=model.__table__.schema)
        meta.create_all(db.connection())
        def add(model, **data):
            db.execute(tables[model].insert().values(**data))
        add(SysOrg, id=org, is_active=True)
        add(SysDepartment, id=department, org_id=org, is_active=True, department_name="测试部门")
        add(SysPosition, id=position, org_id=org, is_active=True, position_name="操作员")
        for i in range(4):
            uid, auth = uuid4(), uuid4()
            add(AuthUser, id=auth, email=f"test{i}@example.com", is_active=True)
            add(AuthMembership, id=uuid4(), auth_user_id=auth, tenant_id=tenant, is_active=i != 2)
            add(SysUser, id=uid, org_id=org if i != 3 else uuid4(), department_id=department, is_active=True,
                auth_user_id=auth, display_name="同名")
            add(SysUserPosition, id=uuid4(), user_id=uid, org_id=org, position_id=position,
                valid_from=datetime(2020, 1, 1, tzinfo=TZ))
        async def execute(stmt):
            return db.execute(stmt)
        def search(term):
            return asyncio.run(login_account_options(NS(execute=execute), actor, org, module.MANAGE, keyword=term))
        results = search("同名")
        assert len(results) == 2 and results[0]["account_label"] != results[1]["account_label"]
        assert len(search("测试部门")) == 2
        item, = search("test0@example.com")
        assert item["positions"] == ["操作员"] and "test0@" not in str(item)
    engine.dispose()
