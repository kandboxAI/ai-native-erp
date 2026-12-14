"""历史异常补生成：仅内存库，验证预览、幂等、范围与整体回滚。"""
import asyncio
from datetime import date
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from sqlalchemy import Column, JSON, MetaData, Table, create_engine
from sqlalchemy.dialects.postgresql import JSONB
from sqlmodel import Session, select

from app.auth.schemas import AuthenticatedUser
from app.core.exceptions import AppException
from app.framework.datetime_local import local_now
from app.modules.patrol import elevator_cycle_service as service
from app.modules.patrol import elevator_hazard_backfill as cli
from app.modules.patrol.elevator_cycle_models import (
    PatrolElevatorCycle as Cycle, PatrolElevatorCycleItem as Item,
    PatrolElevatorHazard as Hazard, PatrolElevatorHazardSource as Source,
    PatrolElevatorHazardEvent as Event,
)
from app.modules.patrol.models import PatrolRecord, PatrolPoint, PatrolElevatorDaily as Daily, PatrolElevatorItem as DailyItem


@pytest.fixture
def memory(monkeypatch):
    from app.framework.db.registry import import_all_models
    import_all_models()
    engine = create_engine("sqlite://")
    metadata = MetaData()
    for model in (Cycle, Item, Hazard, Source, Event, PatrolRecord, PatrolPoint, Daily, DailyItem):
        Table(model.__tablename__, metadata, *[Column(column.name,
            JSON() if isinstance(column.type, JSONB) else column.type.copy(), primary_key=column.primary_key)
            for column in model.__table__.columns])
    metadata.create_all(engine)
    actor = AuthenticatedUser(auth_user_id=uuid4(), tenant_id=uuid4(), tenant_no="unit", tenant_schema="t_unit",
        user_id=uuid4(), org_id=uuid4(), display_name="维护登记人",
        permissions=["patrol_record:list", "patrol_hazard:create"],
        permission_scopes={"patrol_record:list": "organization", "patrol_hazard:create": "organization"})
    discoverer, elevator_id = uuid4(), uuid4()
    day = local_now().date()
    with Session(engine, expire_on_commit=False) as sync:
        def daily(*, org=None, area="logistics", voided=False, remark="原始异常说明"):
            org = org or actor.org_id
            point = PatrolPoint(org_id=org, point_name="测试位置", latitude=27, longitude=111, patrol_area_key=area)
            record = PatrolRecord(org_id=org, point_id=point.id, point_name_snapshot="测试位置",
                inspector_user_id=discoverer, inspector_name_snapshot="原巡查人", latitude=27, longitude=111,
                distance_m=0, range_status_code="inside", result_code="abnormal", remark=remark, checked_at=local_now(), created_by=discoverer)
            row = Daily(org_id=org, record_id=record.id, elevator_id=elevator_id, inspection_date=day,
                elevator_name_snapshot="原电梯名", equipment_no_snapshot="E1", ledger_no_snapshot="L1",
                manager_name_snapshot="原负责人", org_name_snapshot="学校", voided_at=local_now() if voided else None)
            sync.add(point); sync.add(record); sync.add(row)
            return row

        def cycle(kind="weekly", status="recorded", org=None):
            start, end = service.period(kind, day)
            row = Cycle(org_id=org or actor.org_id, elevator_id=elevator_id, inspection_type_code=kind,
                inspection_date=day, period_start=start, period_end=end, status_code=status,
                elevator_name_snapshot="原电梯名", equipment_no_snapshot="E1", ledger_no_snapshot="L1",
                manager_name_snapshot="原负责人", org_name_snapshot="学校", inspector_user_id=discoverer,
                inspector_name_snapshot="原巡查人", created_by=discoverer)
            sync.add(row)
            return row

        def daily_item(parent, key, result="abnormal"):
            row = DailyItem(org_id=parent.org_id, daily_id=parent.id, item_key=key,
                item_name_snapshot=key, result_code=result)
            sync.add(row)
            return row

        def cycle_item(parent, key, *, result="unqualified", risk=None):
            row = Item(org_id=parent.org_id, cycle_id=parent.id, item_key=key, category_snapshot="检查",
                item_name_snapshot=key, content_snapshot="原检查内容", issue_description="原问题描述",
                result_code=result, hazard_risk_level_code=risk)
            sync.add(row)
            return row

        normal_day = daily()
        linked_item = daily_item(normal_day, "已关联")
        daily_item(normal_day, "通知维保", "maintenance_notified")
        daily_item(normal_day, "正常项", "normal")
        daily_item(daily(remark=""), "未填说明", "maintenance")
        daily_item(daily(voided=True), "已作废")
        daily_item(daily(area="student"), "学生巡查")
        daily_item(daily(org=uuid4()), "其他组织")
        weekly = cycle()
        cycle_item(weekly, "weekly_01")
        cycle_item(weekly, "weekly_02", risk="major")
        cycle_item(weekly, "weekly_03", result="qualified")
        cycle_item(cycle("monthly", "archived"), "monthly_01")
        cycle_item(cycle(status="draft"), "旧草稿")
        cycle_item(cycle(status="returned"), "旧退回")
        cycle_item(cycle(status="voided"), "作废周记录")
        cycle_item(cycle(org=uuid4()), "其他组织周记录")
        old = Hazard(org_id=actor.org_id, elevator_id=elevator_id, elevator_name_snapshot="原电梯名",
            description="已登记记录不能覆盖", risk_level_code="major", discovered_on=day,
            measures="历史线下措施说明", status_code="passed", created_by=discoverer)
        sync.add(old)
        sync.add(Source(org_id=actor.org_id, hazard_id=old.id, daily_item_id=linked_item.id))
        sync.commit()

        class Adapter:
            async def exec(self, statement): return sync.exec(statement)
            async def scalar(self, statement): return sync.scalar(statement)
            async def flush(self): sync.flush()
            async def commit(self): sync.commit()
            async def rollback(self): sync.rollback()
            def add(self, row): sync.add(row)

        monkeypatch.setattr(service.repo, "begin_report", AsyncMock())
        yield SimpleNamespace(session=Adapter(), sync=sync, actor=actor, discoverer=discoverer,
            elevator_id=elevator_id, day=day, old_id=old.id)
    engine.dispose()


def test_preview_then_apply_is_scoped_idempotent_and_preserves_old_data(memory):
    m = memory
    preview = asyncio.run(service.backfill_hazards(m.session, m.actor, m.day, m.day))
    assert preview["count"] == 5 and preview["by_type"] == {"daily": 2, "weekly": 2, "monthly": 1}
    assert preview["unassessed"] == 4 and preview["missing_description"] == 1
    assert len(m.sync.exec(select(Hazard)).all()) == 1 and not m.sync.exec(select(Event)).all()
    result = asyncio.run(service.backfill_hazards(m.session, m.actor, m.day, m.day, apply=True))
    assert result["count"] == 5 and len(m.sync.exec(select(Hazard)).all()) == 6
    assert len(m.sync.exec(select(Source)).all()) == 6
    generated = m.sync.exec(select(Hazard).where(Hazard.id != m.old_id)).all()
    assert all(row.discoverer_user_id == m.discoverer and row.created_by == m.actor.user_id for row in generated)
    assert all(row.assignee_user_id is row.deadline is row.measures is None for row in generated)
    assert any("原记录未填写异常说明" in row.description for row in generated)
    old = m.sync.get(Hazard, m.old_id)
    assert old.status_code == "passed" and old.description == "已登记记录不能覆盖"
    assert old.measures == "历史线下措施说明"
    repeat = asyncio.run(service.backfill_hazards(m.session, m.actor, m.day, m.day, apply=True))
    assert repeat["count"] == 0 and len(m.sync.exec(select(Event)).all()) == 5


def test_legacy_hazard_responsibility_uses_first_scoped_source_and_exports_without_writes(memory, monkeypatch):
    from contextlib import asynccontextmanager
    from io import BytesIO
    from openpyxl import load_workbook
    from app.modules.patrol import elevator_safety_report as report
    from app.modules.patrol.schemas import PatrolElevatorExport
    m = memory
    for permission in ("patrol_hazard:list", "patrol_record:export"):
        m.actor.permissions.append(permission)
        m.actor.permission_scopes[permission] = "organization"
    @asynccontextmanager
    async def context():
        yield m.session
    monkeypatch.setattr(report, "get_session_context", context)
    result = asyncio.run(report.export_safety_month(m.actor,
        PatrolElevatorExport(elevator_id=m.elevator_id, month=m.day.strftime("%Y-%m"))))
    ledger = load_workbook(BytesIO(result))["隐患整改闭环台账"]
    assert ledger["G3"].value == "原巡查人"
    assert ledger["D3"].value == "已登记记录不能覆盖"
    old = m.sync.get(Hazard, m.old_id)
    assert old.discoverer_name_snapshot is None and old.status_code == "passed"
    assert old.measures == "历史线下措施说明" and len(m.sync.exec(select(Hazard)).all()) == 1


@pytest.mark.parametrize("kind", ["daily", "weekly", "monthly"])
def test_responsibility_fallback_does_not_replace_first_inspector_with_later_link_or_out_of_scope(memory, kind):
    from datetime import timedelta
    m = memory
    first = m.sync.exec(select(Source).where(Source.hazard_id == m.old_id)).one()
    if kind != "daily":
        original = m.sync.exec(select(Cycle).where(Cycle.inspection_type_code == kind, Cycle.org_id == m.actor.org_id,
                                                 Cycle.status_code.in_(["recorded", "archived"]))).first()
        original_item = m.sync.exec(select(Item).where(Item.cycle_id == original.id)).first()
        first.daily_item_id = None
        first.cycle_item_id = original_item.id
    start, end = service.period("weekly", m.day)
    later = Cycle(org_id=m.actor.org_id, elevator_id=m.elevator_id, inspection_type_code="weekly",
        inspection_date=m.day, period_start=start, period_end=end, status_code="recorded",
        elevator_name_snapshot="原电梯名", equipment_no_snapshot="E1", ledger_no_snapshot="L1",
        manager_name_snapshot="电梯负责人", org_name_snapshot="学校", inspector_user_id=uuid4(),
        inspector_name_snapshot="后来关联的巡查人员", created_by=m.actor.user_id)
    item = Item(org_id=m.actor.org_id, cycle_id=later.id, item_key="weekly_later", category_snapshot="检查",
        item_name_snapshot="后来关联的检查", content_snapshot="检查", result_code="unqualified")
    m.sync.add(later); m.sync.add(item)
    m.sync.add(Source(org_id=m.actor.org_id, hazard_id=m.old_id, cycle_item_id=item.id,
                      created_at=first.created_at + timedelta(seconds=1)))
    m.sync.add(first); m.sync.commit()
    daily_scope = service.scope(PatrolRecord, m.actor, "patrol_record:list")
    cycle_scope = service.scope(Cycle, m.actor, "patrol_record:list")
    names = asyncio.run(service.repo.hazard_inspector_names(m.session, [m.old_id], daily_scope, cycle_scope))
    assert names == {m.old_id:"原巡查人"}
    names = asyncio.run(service.repo.hazard_inspector_names(m.session, [m.old_id],
        [PatrolRecord.org_id == uuid4()], [Cycle.org_id == uuid4()]))
    assert names == {}


def test_backfill_failure_rolls_back_all_new_hazards_and_can_retry(memory, monkeypatch):
    original = service.create_hazard_in_session
    async def fail(*args, **kwargs):
        await original(*args, **kwargs)
        raise AppException("模拟事务中断")
    monkeypatch.setattr(service, "create_hazard_in_session", fail)
    with pytest.raises(AppException):
        asyncio.run(service.backfill_hazards(memory.session, memory.actor, memory.day, memory.day, apply=True))
    assert len(memory.sync.exec(select(Hazard)).all()) == len(memory.sync.exec(select(Source)).all()) == 1
    assert not memory.sync.exec(select(Event)).all()
    monkeypatch.setattr(service, "create_hazard_in_session", original)
    retried = asyncio.run(service.backfill_hazards(memory.session, memory.actor, memory.day, memory.day, apply=True))
    assert retried["count"] == 5 and len(memory.sync.exec(select(Hazard)).all()) == 6


def test_backfill_processes_every_page_and_repeated_runs_skip_sources(memory, monkeypatch):
    original = service.repo.missing_hazard_sources
    async def one_per_page(*args, **kwargs):
        return await original(*args, **kwargs, limit=1)
    monkeypatch.setattr(service.repo, "missing_hazard_sources", one_per_page)
    first = asyncio.run(service.backfill_hazards(memory.session, memory.actor, memory.day, memory.day, apply=True))
    assert first["count"] == 5
    again = asyncio.run(service.backfill_hazards(memory.session, memory.actor, memory.day, memory.day, apply=True))
    assert again["count"] == 0 and len(memory.sync.exec(select(Source)).all()) == 6


def test_backfill_requires_real_source_permissions_and_selected_range(memory):
    m = memory
    m.actor.permissions.remove("patrol_hazard:create")
    with pytest.raises(AppException): asyncio.run(service.backfill_hazards(m.session, m.actor, m.day, m.day))
    m.actor.permissions.append("patrol_hazard:create")
    result = asyncio.run(service.backfill_hazards(m.session, m.actor, m.day, m.day, elevator_id=uuid4()))
    assert result["count"] == 0
    only_month = asyncio.run(service.backfill_hazards(m.session, m.actor, m.day, m.day, kinds=("monthly",)))
    assert only_month["count"] == 1


def test_cli_defaults_to_preview_and_requires_explicit_target_and_apply_confirmation():
    args = ["--schema", "t_unit", "--database", "unit", "--operator-login", "operator@example.invalid",
            "--date-from", "2026-11-01", "--date-to", "2026-11-25"]
    assert not cli.parse_args(args).apply
    assert cli.parse_args(args + ["--apply", "--yes"]).apply
    for flags in (["--apply"], ["--yes"]):
        with pytest.raises(SystemExit): cli.parse_args(args + flags)


def test_wrong_database_stops_before_startup_or_authentication(monkeypatch):
    execute = AsyncMock()
    monkeypatch.setattr(cli, "execute", execute)
    monkeypatch.setattr(cli, "get_settings", lambda: SimpleNamespace(database_url="postgresql://u:secret@localhost/other"))
    with pytest.raises(SystemExit, match="数据库名"):
        cli.main(["--schema", "t_unit", "--database", "unit", "--operator-login", "operator@example.invalid",
                  "--date-from", "2026-11-01", "--date-to", "2026-11-25"])
    execute.assert_not_awaited()
