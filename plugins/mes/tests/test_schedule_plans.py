"""正式方案保存及原子应用；纯内存数据，真实CP-SAT子进程，不连接业务库。"""
import asyncio
from contextlib import asynccontextmanager
from datetime import datetime, date, timedelta, UTC
from decimal import Decimal
from types import SimpleNamespace as NS
from uuid import UUID,uuid4
from sqlalchemy import DateTime, select, func
from sqlalchemy.orm.attributes import set_committed_value
import pytest
from app.core.exceptions import AppException
from app.modules.masterdata.models import MdParty, MdPerson
from app.modules.mes import schedule_plan_service as module
from app.modules.mes.schedule_plan_service import service
from app.modules.mes.schedule_plan_schemas import SchedulePlanAdjustment, SchedulePlanCreate, SchedulePlanCommand
from app.modules.mes.schedule_plan_risks import project_risks
from app.modules.mes.schedule_trial_schemas import TrialScope
from app.modules.mes.schedule_trial_planning import snapshot_key
from app.modules.mes.archive_models import MesProcess,MesEquipment,MesEquipmentProcess
from app.modules.mes.workforce_models import MesProductionPerson,MesPersonProcess
from app.modules.mes.calendar_models import MesResourceCalendar,MesResourceCalendarPeriod
from app.modules.mes.calendar_service import WorkWeek
from app.modules.mes.models import MesWorkOrder, MesWorkOrderOperation
from app.modules.mes.schedule_models import (MesOperationScheduleSetting, MesSchedulePlan, MesSchedulePlanSegment,
    MesOperationProductionPhase, MesWorkOrderFirstArticle, MesWorkOrderInspectionSetting, MesWorkOrderReadiness)
from test_schedule_trial_repository import store

START=datetime(2030,11,11,0,tzinfo=UTC)


@pytest.fixture
def state(store,monkeypatch):
    actor=store.actor
    actor.enabled_plugin_keys=["mes"]
    for key in (module.LIST,module.MANAGE,module.APPLY):
        if key not in actor.permissions:actor.permissions.append(key)
        actor.permission_scopes[key]="organization"
    class Adapter:
        bind=store.engine
        class Result:
            def __init__(self,value):self.value=value
            def normalize(self,value):
                if isinstance(value,datetime) and value.tzinfo is None:return value.replace(tzinfo=UTC)
                if isinstance(value,list):return [self.normalize(v) for v in value]
                if hasattr(value,"__table__"):
                    for c in value.__table__.columns:
                        v=getattr(value,c.name,None)
                        if isinstance(c.type,DateTime) and isinstance(v,datetime) and v.tzinfo is None:set_committed_value(value,c.name,v.replace(tzinfo=UTC))
                    return value
                if isinstance(value,tuple) or hasattr(value,"_mapping"):
                    values=tuple(self.normalize(v) for v in value)
                    return value if all(a is b for a,b in zip(values,value)) else values
                return value
            def scalars(self):return type(self)(self.value.scalars())
            def __getattr__(self,name):
                attr=getattr(self.value,name)
                if name in {"all","first","one","one_or_none","scalar","scalar_one","scalar_one_or_none","fetchall"}:
                    return lambda *args,**kwargs:self.normalize(attr(*args,**kwargs))
                return attr
        async def execute(self,statement):return self.Result(store.session.execute(statement))
        async def exec(self,statement):return await self.execute(statement)
        def add(self,row):store.session.add(row)
        async def flush(self):store.session.flush()
        async def commit(self):store.session.commit()
    adapter=Adapter()
    @asynccontextmanager
    async def context():
        try:yield adapter
        except BaseException:store.session.rollback();raise
    async def lock(*args):pass
    monkeypatch.setattr(module,"get_session_context",context)
    monkeypatch.setattr(module.archive_repository,"lock_organization",lock)
    monkeypatch.setattr(module.repository,"lock_resources",lock)  # SQLite无PG advisory lock；保留全部查询与事务检查。
    monkeypatch.setattr(module,"utc_now",lambda:START)
    monkeypatch.setattr("app.modules.mes.schedule_trial_service.utc_now",lambda:START)
    original=module.sources.snapshot
    async def snapshot(*args,**kwargs):
        data=await original(*args,**kwargs)
        # SQLite不保留时区；测试适配恢复PG接口承诺，生产不作隐式时区推断。
        for values in data.values():
            if not isinstance(values,list):continue
            for row in values:
                if not hasattr(row,"__table__"):continue
                for column in row.__table__.columns:
                    value=getattr(row,column.name,None)
                    if isinstance(column.type,DateTime) and isinstance(value,datetime) and value.tzinfo is None:
                        set_committed_value(row,column.name,value.replace(tzinfo=UTC))
        for key in ("reservations","phase_reservations","absences"):
            data[key]=[tuple(v.replace(tzinfo=UTC) if isinstance(v,datetime) and v.tzinfo is None else v for v in row) for row in data.get(key,[])]
        return data
    monkeypatch.setattr(module.sources,"snapshot",snapshot)
    party=MdParty(party_type_code="person",display_name="离线排程人员")
    store.session.add(party);store.session.flush()
    store.session.add(MdPerson(party_id=party.id,full_name="离线排程人员"))
    store.session.flush()
    person=MesProductionPerson(org_id=store.org,party_id=party.id,person_no="TEST",created_by=actor.user_id)
    process=MesProcess(org_id=store.org,process_no="P",process_name="加工",execution_kind_code="machine",is_equipment_required=True,created_by=actor.user_id)
    qc=MesProcess(org_id=store.org,process_no="QC",process_name="质检",execution_kind_code="inspection",is_equipment_required=False,created_by=actor.user_id)
    equipment=MesEquipment(org_id=store.org,equipment_no="E1",equipment_name="测试机",created_by=actor.user_id)
    store.session.add_all([person,process,qc,equipment]);store.session.flush()
    store.session.add(MesEquipmentProcess(org_id=store.org,equipment_id=equipment.id,process_id=process.id,created_by=actor.user_id))
    for proc in (process,qc):store.session.add(MesPersonProcess(org_id=store.org,production_person_id=person.id,process_id=proc.id,valid_from=START,created_by=actor.user_id))
    for kind,identifier in (("person",person.id),("equipment",equipment.id)):
        c=MesResourceCalendar(org_id=store.org,production_person_id=identifier if kind=="person" else None,equipment_id=identifier if kind=="equipment" else None,
            calendar_name=kind,timezone_name="Asia/Shanghai",valid_from=date(2030,11,11),created_by=actor.user_id)
        store.session.add(c);store.session.flush()
        for day,key,start,end in WorkWeek().periods(kind):store.session.add(MesResourceCalendarPeriod(org_id=store.org,calendar_id=c.id,
            weekday_no=day,period_type_code=key,start_minute_of_day=start,end_minute_of_day=end,created_by=actor.user_id))
    store.task.process_id=process.id;store.task.standard_minutes_per_unit=Decimal(10)
    store.work.due_at=START+timedelta(days=1)
    store.session.commit()
    scope=TrialScope(org_id=store.org,work_order_ids=[store.work.id],start_at=START+timedelta(hours=1),end_at=START+timedelta(days=2))
    snap=asyncio.run(module.sources.snapshot(adapter,scope,actor))
    body=SchedulePlanCreate(**scope.model_dump(),snapshot_key=snapshot_key(snap),plan_name="离线完整方案",
        operation_rules=[dict(operation_id=store.task.id,version_no=store.task.version_no,kind_key="machine",setup_minutes=0,load_minutes=1,unload_minutes=1,
            supervision_key="two_machines",is_lunch_auto_allowed=True,is_timing_confirmed=True)],
        order_rules=[dict(work_order_id=store.work.id,version_no=store.work.version_no,ready_at=scope.start_at,is_readiness_confirmed=True)],
        inspection=dict(process_id=qc.id,is_equipment_required=False,minutes_per_piece=1),is_regular_calendar_confirmed=True,time_limit_seconds=1,
        readiness=[dict(work_order_id=store.work.id,readiness_kind_code=key,expected_at=scope.start_at,is_confirmed=False) for key in ("material","drawing","program","tool")])
    return NS(**{**vars(store),"adapter":adapter,"body":body,"person":person,"equipment":equipment})


def test_formal_compute_persists_relational_segments_without_changing_production(state):
    result=asyncio.run(service.create(state.body,state.actor))
    plan=state.session.get(MesSchedulePlan,UUID(result["plan_id"]))
    assert plan.status_code=="ready" and result["segments"]
    assert state.task.planned_start_at is None and state.task.equipment_id is None
    assert state.session.scalar(select(func.count()).select_from(MesSchedulePlanSegment))>0
    assert state.session.scalar(select(func.count()).select_from(MesOperationProductionPhase))==0


def test_harness_reads_large_plan_as_summary_and_paginated_entries(state, monkeypatch):
    from fastapi import FastAPI
    from httpx import ASGITransport, AsyncClient
    from app.auth.dependencies import get_current_user
    from app.integrations import harness_api, harness_api_policy, harness_http_catalog
    from app.modules.mes import schedule_plan_api

    result = asyncio.run(service.create(state.body, state.actor))
    stage = state.session.scalars(select(MesSchedulePlanSegment).limit(1)).one()
    stage_fields = stage.model_dump(exclude={"id", "sequence_no"})
    state.session.add_all(MesSchedulePlanSegment(**stage_fields, sequence_no=index) for index in range(1000, 1150))
    state.session.commit()

    app = FastAPI()
    state.actor.tenant_id = uuid4()
    app.dependency_overrides[get_current_user] = lambda: state.actor
    app.include_router(harness_api.router)
    app.include_router(schedule_plan_api.router, prefix="/api/mes", tags=["plugin:mes"])
    contracts = [harness_http_catalog.operation_document(operation)
                 for operation in harness_api_policy.http_registry(app.routes).operations.values()]
    monkeypatch.setattr(harness_http_catalog, "static_operations", lambda _routes: contracts)
    path = f"/api/mes/schedule-plans/{result['plan_id']}"

    async def check():
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            full = await client.get(path)
            assert full.status_code == 200
            assert len(full.content) > harness_api.MAX_TOOL_RESPONSE_BYTES
            assert full.json()["data"]["segments"]

            async def call(method, target):
                return await client.post("/api/harness/api", json={"method": method, "path": target})

            response = await call("GET", path)
            assert response.status_code == 200
            summary = response.json()["data"]["data"]
            assert summary["operation_count"] == 1 and summary["unscheduled_operation_count"] == 0
            assert "segments" not in summary and summary["completions"]
            operations = await call("GET", f"{path}/entries?section=operations")
            assert operations.status_code == 200
            assert operations.json()["data"]["data"]["items"][0]["is_scheduled"] is True
            for page in (1, 2):
                response = await call("GET", f"{path}/entries?section=segments&page={page}&page_size=20")
                assert response.status_code == 200
                payload = response.json()["data"]["data"]
                assert payload["total"] > 150 and payload["page"] == page and len(payload["items"]) == 20
                assert all("production_person_name" not in row for row in payload["items"])
            wrong_method = await call("POST", f"{path}/entries")
            assert wrong_method.status_code == 404
            assert wrong_method.json()["data"]["error_code"] == "route_not_found"
            wrong_size = await call("GET", f"{path}/entries?section=segments&page_size=100")
            assert wrong_size.status_code == 422
            with monkeypatch.context() as limits:
                limits.setattr(harness_api, "MAX_TOOL_RESPONSE_BYTES", 250)
                too_large = await call("GET", path)
                assert too_large.status_code == 413
                assert too_large.json()["data"]["error_code"] == "tool_response_too_large"
            state.actor.permissions.remove(module.LIST)
            assert (await call("GET", path)).status_code == 403

    asyncio.run(check())


def test_out_of_window_return_can_be_corrected_on_same_prepared_plan(state):
    process = state.session.get(MesProcess, state.task.process_id)
    process.processing_type_code, process.execution_kind_code, process.is_equipment_required = "outsourced", "external", False
    state.task.operation_name_snapshot = "下料"
    state.task.standard_minutes_per_unit = None
    state.session.commit()
    original = asyncio.run(module.sources.snapshot(state.adapter, state.body, state.actor))
    key = snapshot_key(original)
    state.body.snapshot_key = key
    rule = state.body.operation_rules[0].model_dump()
    state.body = SchedulePlanCreate.model_validate(dict(state.body.model_dump(), inspection=dict(mode_key="last_operation"), operation_rules=[dict(rule,
        kind_key="external", load_minutes=0, unload_minutes=0, supervision_key="exclusive", is_lunch_auto_allowed=False,
        external_first_return_at=state.body.start_at + timedelta(hours=1),
        external_remaining_return_at=state.body.end_at + timedelta(hours=1),
        inspection=dict(process_id=state.body.inspection.process_id, is_equipment_required=False, minutes_per_piece=1))]))

    blocked = asyncio.run(service.create(state.body, state.actor))
    assert blocked["status_code"] == "PRECHECK_FAILED" and "plan_id" not in blocked
    assert any("下料" in issue and "剩余批量预计回厂" in issue for issue in blocked["issues"])
    assert state.task.is_equipment_required_snapshot is None
    assert snapshot_key(asyncio.run(module.sources.snapshot(state.adapter, state.body, state.actor))) == key
    for model in (MesSchedulePlan, MesOperationScheduleSetting, MesWorkOrderReadiness, MesWorkOrderInspectionSetting):
        assert state.session.scalar(select(func.count()).select_from(model)) == 0

    state.body.operation_rules[0].external_remaining_return_at = state.body.start_at + timedelta(days=1)
    corrected = asyncio.run(service.create(state.body, state.actor))
    assert corrected["status_code"] in {"OPTIMAL", "FEASIBLE"}
    plan = state.session.get(MesSchedulePlan, UUID(corrected["plan_id"]))
    assert plan.status_code == "ready"
    assert state.task.is_equipment_required_snapshot is False
    assert len([stage for stage in corrected["segments"] if stage["kind_key"] == "external_wait"]) == 2


def test_infeasible_solver_attempt_does_not_write_source_conditions(state, monkeypatch):
    async def infeasible(problem):
        return dict(status_code="INFEASIBLE", segments=[], completions=[])

    monkeypatch.setattr(module, "run_solver", infeasible)
    for _ in range(2):
        result = asyncio.run(service.create(state.body, state.actor))
        assert result["status_code"] == "INFEASIBLE"
        assert result["issues"] and not result["warnings"]
        assert state.task.is_equipment_required_snapshot is None
        assert snapshot_key(asyncio.run(module.sources.snapshot(state.adapter, state.body, state.actor))) == state.body.snapshot_key
    for model in (MesOperationScheduleSetting, MesWorkOrderReadiness, MesWorkOrderInspectionSetting):
        assert state.session.scalar(select(func.count()).select_from(model)) == 0
    assert state.session.scalar(select(func.count()).select_from(MesSchedulePlan).where(MesSchedulePlan.status_code == "failed")) == 2

    plan = state.session.get(MesSchedulePlan, UUID(result["plan_id"]))
    plan.result_snapshot = {**plan.result_snapshot, "issues": []}
    state.session.commit()
    detail = asyncio.run(service.detail(plan.id, state.actor, review=True))
    assert detail["result"]["issues"] == result["issues"]
    assert not plan.result_snapshot["issues"]


def test_successful_solver_cannot_commit_after_external_resource_change(state, monkeypatch):
    solve = module.run_solver

    async def solve_during_edit(problem):
        result = await solve(problem)
        assert result["status_code"] in {"OPTIMAL", "FEASIBLE"}
        state.equipment.version_no += 1
        state.session.commit()
        return result

    monkeypatch.setattr(module, "run_solver", solve_during_edit)
    with pytest.raises(AppException, match="计算期间工单或资源已变化"):
        asyncio.run(service.create(state.body, state.actor))
    assert state.session.scalar(select(MesSchedulePlan)).status_code == "failed"
    assert state.task.is_equipment_required_snapshot is None
    assert state.session.scalar(select(func.count()).select_from(MesOperationScheduleSetting)) == 0


def test_manual_plan_cannot_replace_applied_formal_stage_schedule(state):
    from app.core.exceptions import AppException
    from app.modules.mes.schedule_execution import guard_manual_schedule
    from app.modules.mes.schemas import ScheduleOperation
    result=asyncio.run(service.create(state.body,state.actor))
    asyncio.run(service.apply(UUID(result["plan_id"]),SchedulePlanCommand(version_no=result["plan_version_no"],note="确认自动方案"),state.actor))
    change=ScheduleOperation(operation_id=state.task.id,version_no=state.task.version_no,planned_start_at=START+timedelta(hours=3),planned_end_at=START+timedelta(hours=4))
    with pytest.raises(AppException,match="阶段安排"):
        asyncio.run(guard_manual_schedule(state.adapter,[(state.task,state.work)],{state.task.id:change}))


def test_apply_rechecks_and_creates_separate_first_and_remaining_phases(state):
    result=asyncio.run(service.create(state.body,state.actor))
    identifier=__import__('uuid').UUID(result["plan_id"])
    command=SchedulePlanCommand(version_no=result["plan_version_no"],note="测试确认")
    applied=asyncio.run(service.apply(identifier,command,state.actor))
    assert applied["status_code"]=="applied"
    assert state.task.equipment_id==state.equipment.id and state.task.planned_start_at is not None
    phases=state.session.scalars(select(MesOperationProductionPhase)).all()
    assert {(p.production_phase_code,p.planned_quantity) for p in phases}=={("first",Decimal(1)),("remaining",Decimal(1))}
    assert state.session.scalar(select(MesWorkOrderFirstArticle)).status_code=="pending"
    again=asyncio.run(service.apply(identifier,command,state.actor))
    assert again["status_code"]=="applied" and state.session.scalar(select(func.count()).select_from(MesOperationProductionPhase))==2


def test_changed_resource_invalidates_plan_without_partial_application(state):
    result=asyncio.run(service.create(state.body,state.actor))
    state.equipment.is_active=False;state.equipment.version_no+=1;state.session.commit()
    identifier=__import__('uuid').UUID(result["plan_id"])
    with pytest.raises(AppException):asyncio.run(service.apply(identifier,SchedulePlanCommand(version_no=result["plan_version_no"],note="过期测试"),state.actor))
    assert state.session.get(MesSchedulePlan,identifier).status_code=="invalid"
    assert state.task.planned_start_at is None and state.session.scalar(select(func.count()).select_from(MesOperationProductionPhase))==0


def test_ready_plan_adjustment_validates_resources_and_preserves_auditable_versions(state, monkeypatch):
    alternate_party = MdParty(party_type_code="person", display_name="第二位排产人员")
    state.session.add(alternate_party)
    state.session.flush()
    state.session.add(MdPerson(party_id=alternate_party.id, full_name="第二位排产人员"))
    person = MesProductionPerson(org_id=state.org, party_id=alternate_party.id, person_no="TEST2", created_by=state.user)
    equipment = MesEquipment(org_id=state.org, equipment_no="E2", equipment_name="第二台设备", created_by=state.user)
    state.session.add_all([person, equipment])
    state.session.flush()
    state.session.add(MesPersonProcess(org_id=state.org, production_person_id=person.id,
                                      process_id=state.task.process_id, valid_from=START, created_by=state.user))
    state.session.add(MesEquipmentProcess(org_id=state.org, equipment_id=equipment.id,
                                         process_id=state.task.process_id, created_by=state.user))
    for kind, resource in (("person", person), ("equipment", equipment)):
        calendar = MesResourceCalendar(org_id=state.org, production_person_id=resource.id if kind == "person" else None,
            equipment_id=resource.id if kind == "equipment" else None, calendar_name=kind,
            timezone_name="Asia/Shanghai", valid_from=START.date(), created_by=state.user)
        state.session.add(calendar)
        state.session.flush()
        for day, code, start, end in WorkWeek().periods(kind):
            state.session.add(MesResourceCalendarPeriod(org_id=state.org, calendar_id=calendar.id,
                weekday_no=day, period_type_code=code, start_minute_of_day=start, end_minute_of_day=end, created_by=state.user))
    state.session.commit()
    state.body.snapshot_key = snapshot_key(asyncio.run(module.sources.snapshot(state.adapter, state.body, state.actor)))
    result = asyncio.run(service.create(state.body, state.actor))
    identifier = UUID(result["plan_id"])
    original = asyncio.run(service.detail(identifier, state.actor, review=True))
    candidate = original["adjustment_options"][str(state.task.id)]
    assert {entry["id"] for entry in candidate["people"]} == {person.id, state.person.id}
    assert {entry["id"] for entry in candidate["equipment"]} == {str(equipment.id), str(state.equipment.id)}

    fields = dict(operation_id=state.task.id, version_no=result["plan_version_no"], note="协调设备可用时段")
    with pytest.raises(AppException, match="冲突"):
        asyncio.run(service.adjust(identifier, SchedulePlanAdjustment(**fields, planned_start_at=START + timedelta(hours=16)), state.actor))
    assert state.session.get(MesSchedulePlan, identifier).status_code == "ready"
    assert state.session.scalar(select(func.count()).select_from(MesSchedulePlan)) == 1

    async def names(*args):
        return {state.user: "排产负责人"}

    monkeypatch.setattr(module, "user_display_names", names)
    requested = START + timedelta(hours=1, minutes=40)
    revised = asyncio.run(service.adjust(identifier, SchedulePlanAdjustment(**fields, planned_start_at=requested,
        equipment_id=equipment.id, production_person_id=person.id), state.actor))
    assert revised["supersedes_plan_id"] == identifier
    assert revised["status_code"] == "ready" and state.task.planned_start_at is None
    assert state.session.get(MesSchedulePlan, identifier).status_code == "superseded"
    displayed = asyncio.run(service.detail(revised["id"], state.actor, review=True))
    assert displayed["operations"][0]["planned_start_at"] == requested
    assert displayed["operations"][0]["equipment_id"] == equipment.id
    assert displayed["operations"][0]["production_person_id"] == person.id
    assert displayed["adjustment"]["actor_name"] == "排产负责人"
    assert displayed["adjustment"]["note"] == fields["note"]
    assert displayed["adjustment"]["changes"][0]["is_requested"]
    assert displayed["adjustment"]["changes"][0]["after"]["start_at"] == requested
    assert "adjustment" not in asyncio.run(service.detail(revised["id"], state.actor))
    with pytest.raises(AppException, match="最新"):
        asyncio.run(service.adjust(identifier, SchedulePlanAdjustment(**fields, planned_start_at=requested), state.actor))
    next_start = requested + timedelta(minutes=10)
    latest = asyncio.run(service.adjust(revised["id"], SchedulePlanAdjustment(operation_id=state.task.id,
        version_no=revised["version_no"], planned_start_at=next_start, note="更改开工时间"), state.actor))
    displayed = asyncio.run(service.detail(latest["id"], state.actor, review=True))
    assert displayed["adjustment"]["previous_plan_id"] == revised["id"]
    assert displayed["adjustment"]["changes"][0]["before"]["start_at"] == requested
    assert displayed["operations"][0]["production_person_id"] == person.id
    asyncio.run(service.apply(latest["id"], SchedulePlanCommand(version_no=latest["version_no"], note="确认调整"), state.actor))
    assert state.task.planned_start_at == next_start and state.task.equipment_id == equipment.id


def test_plan_risks_show_timed_conflict_bottleneck_and_delayed_operation():
    equipment, work_id, row_id = uuid4(), uuid4(), uuid4()
    at = lambda minutes: START + timedelta(minutes=minutes)
    row = NS(id=row_id, work_order_id=work_id, work_order_no_snapshot="WO-1",
             operation_name_snapshot="加工", planned_end_at=at(64))
    order = NS(id=work_id)
    stage = NS(plan_operation_id=row_id, equipment_id=equipment, is_equipment_occupied=True,
               equipment_name_snapshot="E-1", planned_start_at=at(10), planned_end_at=at(60))
    plan = NS(window_start_at=START, window_end_at=at(240), result_snapshot={"completions": [
        dict(work_order_id=str(work_id), due_at=at(55).isoformat(),
             inspection_release_at=at(64).isoformat(), shipping_complete=False)
    ]})
    problem = dict(equipment_windows={str(equipment): [(0, 60)]},
                   reservations={"machine": {str(equipment): [(0, 14), (58, 60)]}})
    result = project_risks(plan, [(row, None, order)], [stage], {}, problem, START, True,
                           [(equipment, at(0), at(14), "WO-2", "前序占用")])
    assert result["loads"][0]["load_percent"] == 100
    assert result["loads"][0]["is_bottleneck"]
    assert result["conflict_total"] == 2
    assert result["conflicts"][0]["start_at"] == at(10)
    assert result["conflicts"][0]["operation"]["plan_operation_id"] == row_id
    assert result["conflicts"][0]["visible_sources"][0]["work_order_no"] == "WO-2"
    assert not result["conflicts"][1]["visible_sources"]
    delay = result["delays"][0]
    assert delay["basis"] == "inspection" and delay["delay_minutes"] == 9
    assert delay["operations"][0]["plan_operation_id"] == row_id

    problem["equipment_windows"][str(equipment)] = [(0, 20), (30, 60)]
    result = project_risks(plan, [(row, None, order)], [stage], {}, problem, START, True)
    calendar_conflict = next(entry for entry in result["conflicts"] if entry["kind"] == "calendar")
    assert (calendar_conflict["start_at"], calendar_conflict["end_at"]) == (at(20), at(30))


def test_plan_load_includes_idle_other_bookings_and_closed_days():
    device, row_id, order_id = uuid4(), uuid4(), uuid4()
    day = 1440
    at = lambda minutes: START + timedelta(minutes=minutes)
    row = NS(id=row_id, work_order_id=order_id, work_order_no_snapshot="WO-1",
             operation_name_snapshot="车削", planned_end_at=at(60))
    plan = NS(window_start_at=START, window_end_at=at(3 * day + 60), result_snapshot={})
    stage = NS(plan_operation_id=row_id, equipment_id=device, is_equipment_occupied=True,
               equipment_name_snapshot="NC-4#", planned_start_at=at(10), planned_end_at=at(60))
    problem = dict(equipment_windows={str(device): [(0, 480), (day, day + 480), (2 * day, 2 * day + 480)]},
                   reservations={"machine": {str(device): [(day + 45, day + 165)]}})
    risk = project_risks(plan, [(row, None, NS(id=order_id))], [stage], {}, problem, START, False)
    rows = sorted(risk["loads"], key=lambda load: load["day"])
    assert [(load["planned_minutes"], load["other_minutes"], load["available_minutes"], load["load_percent"]) for load in rows] == [
        (50, 0, 480, 10.4), (0, 120, 480, 25), (0, 0, 480, 0), (0, 0, 0, None),
    ]


def test_live_plan_risk_keeps_inaccessible_booking_source_private(state):
    result = asyncio.run(service.create(state.body, state.actor))
    identifier = UUID(result["plan_id"])
    segment = next(row for row in result["segments"] if row["equipment_id"])
    other = MesWorkOrder(org_id=state.org, created_by=state.other, work_order_no="限权工单",
        product_item_id=state.work.product_item_id, product_item_no_snapshot="P", product_item_name_snapshot="零件",
        unit_code="piece", planned_quantity=1, status_code="released", priority_code="normal")
    state.session.add(other)
    state.session.flush()
    state.session.add(MesWorkOrderOperation(org_id=state.org, created_by=state.other, work_order_id=other.id,
        equipment_id=state.equipment.id, operation_no="20", operation_name_snapshot="限权工序", sequence_no=1,
        planned_quantity=1, status_code="pending", priority_code="normal",
        planned_start_at=segment["start_at"], planned_end_at=segment["end_at"]))
    state.session.commit()

    state.actor.permission_scopes[module.LIST] = "self"
    review = asyncio.run(service.detail(identifier, state.actor, review=True))
    assert review["risk_detail"]["is_current"]
    conflict = next(row for row in review["risk_detail"]["conflicts"] if row["kind"] == "reserved")
    assert conflict["start_at"] == segment["start_at"] and conflict["visible_sources"] == []
    assert not review["adjustment_options"]

    state.actor.permission_scopes[module.LIST] = "organization"
    review = asyncio.run(service.detail(identifier, state.actor, review=True))
    conflict = next(row for row in review["risk_detail"]["conflicts"] if row["kind"] == "reserved")
    assert conflict["visible_sources"] == [{"work_order_no": other.work_order_no, "operation_name": "限权工序"}]
