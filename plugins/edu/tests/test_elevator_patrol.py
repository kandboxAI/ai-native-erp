import asyncio
from datetime import date, datetime
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from pydantic import ValidationError
from sqlalchemy.dialects import postgresql
from sqlalchemy.schema import CreateIndex

from app.auth.dependencies import get_current_user
from app.auth.schemas import AuthenticatedUser
from app.core.exceptions import AppException
from app.framework.datetime_local import LOCAL_TIMEZONE
from app.modules.patrol import elevator_service, service as patrol
from app.modules.patrol import elevator_repository
from app.modules.patrol.api import router
from app.modules.patrol.elevator_excel import build_daily_workbook
from app.modules.patrol.elevator_spec import DAILY_ITEMS, DAILY_RESULTS, PERM_BACKFILL, PERM_EXPORT
from app.modules.patrol.models import PatrolElevator, PatrolElevatorDaily, PatrolElevatorItem, PatrolRecord
from app.modules.patrol.schemas import PatrolCheckinWrite, PatrolElevatorCheckin, PatrolElevatorWrite


def actor(*permissions):
    return AuthenticatedUser(
        auth_user_id=uuid4(), tenant_id=uuid4(), tenant_no="test", tenant_schema="t_test",
        user_id=uuid4(), org_id=uuid4(), display_name="检查员甲", permissions=list(permissions),
        permission_scopes={permission: "organization" for permission in permissions},
    )


def checkin(elevator_id=None, **data):
    return PatrolElevatorCheckin(elevator_id=elevator_id or uuid4(),
                                results={key: "normal" for key in DAILY_ITEMS}, **data)


class Session:
    def __init__(self):
        self.added = []
        self.commit = AsyncMock()

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False

    def add(self, row):
        self.added.append(row)

    async def flush(self):
        pass


@pytest.mark.parametrize("change", ["missing", "unknown", "invalid"])
def test_requires_all_and_only_template_item_results(change):
    payload = checkin().model_dump()
    key = next(iter(DAILY_ITEMS))
    if change == "missing":
        del payload["results"][key]
    elif change == "unknown":
        payload["results"]["extra"] = "normal"
    else:
        payload["results"][key] = "skipped"
    with pytest.raises(ValidationError):
        PatrolElevatorCheckin.model_validate(payload)


def test_one_nonvoid_record_per_device_and_local_date():
    unique = next(index for index in PatrolElevatorDaily.__table__.indexes if index.unique)
    sql = str(CreateIndex(unique).compile(dialect=postgresql.dialect()))
    assert "(elevator_id, inspection_date) WHERE voided_at IS NULL" in sql


def test_delete_device_is_scoped_and_preserves_record_lifecycle(monkeypatch):
    session = Session()
    user = actor("patrol_point:delete")
    row = PatrolElevator(org_id=user.org_id, location_id=uuid4(), elevator_name="东梯",
                         equipment_no="E-01", ledger_no="T-01", manager_name="负责人")
    read_device = AsyncMock(return_value=row)
    monkeypatch.setattr(elevator_service, "get_session_context", lambda: session)
    monkeypatch.setattr(elevator_service.repo, "device", read_device)
    result = asyncio.run(elevator_service.delete_device(user, row.id))
    assert result == {"id": str(row.id), "deleted": True}
    assert row.deleted_at is not None and row.deleted_at.tzinfo is not None
    assert row.deleted_by == row.updated_by == user.user_id and not row.is_active
    assert session.added == [row]
    session.commit.assert_awaited_once()
    conditions = read_device.await_args.args[2]
    from sqlmodel import select
    compiled = select(PatrolElevator).where(*conditions).compile(dialect=postgresql.dialect())
    assert "fac_patrol_elevator.deleted_at IS NULL" in str(compiled)
    assert user.org_id in compiled.params.values()
    assert read_device.await_args.kwargs["for_update"]

    read_device.return_value = None
    with pytest.raises(AppException, match="不存在或已删除"):
        asyncio.run(elevator_service.delete_device(user, uuid4()))
    session.commit.assert_awaited_once()
    user.permissions = []
    with pytest.raises(AppException, match="无权删除"):
        asyncio.run(elevator_service.delete_device(user, row.id))


def test_deleted_devices_are_excluded_from_selection_but_retained_for_reports():
    class QuerySession:
        def __init__(self):
            self.statements = []

        async def exec(self, statement):
            self.statements.append(statement)
            return self

        async def scalar(self, statement):
            self.statements.append(statement)
            return 0

        def all(self):
            return []

        def first(self):
            return None

    session = QuerySession()
    org_id, location_id, device_id = uuid4(), uuid4(), uuid4()
    asyncio.run(elevator_repository.device(session, device_id, for_update=True))
    asyncio.run(elevator_repository.list_devices(session, [], 1, 20))
    asyncio.run(elevator_repository.active_devices(session, [(location_id, org_id)]))
    for statement in session.statements:
        assert "fac_patrol_elevator.deleted_at IS NULL" in str(statement.compile(dialect=postgresql.dialect()))
    session.statements.clear()
    asyncio.run(elevator_repository.report_devices(session, [PatrolRecord.org_id == org_id]))
    sql = str(session.statements[0].compile(dialect=postgresql.dialect()))
    assert "deleted_at IS NULL" not in sql and "fac_patrol_record.org_id" in sql


def test_elevator_identifiers_can_be_reused_after_soft_delete():
    from sqlalchemy import Column, JSON, MetaData, Table, create_engine
    from sqlalchemy.dialects.postgresql import JSONB
    from sqlalchemy.exc import IntegrityError

    metadata = MetaData()
    source = PatrolElevator.__table__
    table = Table(source.name, metadata, *[
        Column(column.name, JSON() if isinstance(column.type, JSONB) else column.type.copy(),
               primary_key=column.primary_key)
        for column in source.columns
    ])
    from sqlalchemy import Index
    for index in source.indexes:
        if index.unique:
            assert str(index.dialect_options["postgresql"]["where"]) == "deleted_at IS NULL"
            Index(str(index.name), *[table.c[column.name] for column in index.columns], unique=True,
                  sqlite_where=table.c.deleted_at.is_(None))
    engine = create_engine("sqlite://")
    metadata.create_all(engine)
    device = PatrolElevator(org_id=uuid4(), location_id=uuid4(), elevator_name="东梯",
                            equipment_no="E-01", ledger_no="T-01", manager_name="负责人")
    with engine.begin() as connection:
        connection.execute(table.insert(), device.model_dump())
        replacement = {**device.model_dump(), "id": uuid4()}
        with pytest.raises(IntegrityError):
            connection.execute(table.insert(), replacement)
        connection.execute(table.update().where(table.c.id == device.id).values(
            deleted_at=datetime.now(LOCAL_TIMEZONE), deleted_by=uuid4(), is_active=False,
        ))
        connection.execute(table.insert(), replacement)
    engine.dispose()


def test_delete_endpoint_requires_config_delete_permission(monkeypatch):
    app = FastAPI()
    app.include_router(router)
    action = AsyncMock(return_value={"deleted": True})
    monkeypatch.setattr(elevator_service, "delete_device", action)
    app.dependency_overrides[get_current_user] = lambda: actor("patrol_point:update")
    with TestClient(app) as client:
        device_id = uuid4()
        assert client.delete(f"/api/patrol/elevators/{device_id}").status_code == 403
        action.assert_not_awaited()
        user = actor("patrol_point:delete")
        app.dependency_overrides[get_current_user] = lambda: user
        assert client.delete(f"/api/patrol/elevators/{device_id}").status_code == 200
        action.assert_awaited_once_with(user, device_id)


def test_create_elevator_generates_only_missing_numbers_and_reads_manager_from_account(monkeypatch):
    session = Session()
    user = actor("patrol_point:create")
    manager = uuid4()
    location = SimpleNamespace(id=uuid4(), org_id=user.org_id, coordinate_system_code="gcj02", location_name="教学楼")
    mocked_choices = AsyncMock(return_value=[{"user_id": manager, "display_name": "账号实名", "department_name": "后勤科"}])
    monkeypatch.setattr(elevator_service, "get_session_context", lambda: session)
    monkeypatch.setattr(elevator_service, "require_location_for_user", AsyncMock(return_value=location))
    active_rule = AsyncMock(return_value=SimpleNamespace(is_active=True, deleted_at=None))
    monkeypatch.setattr(elevator_service.patrol_repository, "point_for_location", active_rule)
    monkeypatch.setattr(elevator_service, "business_account_choices", mocked_choices)
    monkeypatch.setattr(elevator_service, "read_location_metadata", AsyncMock(return_value=location))
    payload = PatrolElevatorWrite(
        location_id=location.id, elevator_name="东侧电梯", equipment_no="  铭牌-01  ",
        ledger_no=" ", manager_user_id=manager, manager_name="客户端姓名",
    )
    result = asyncio.run(elevator_service.save_device(user, payload))
    row = session.added[0]
    assert (result["equipment_no"], result["ledger_no"]) == ("铭牌-01", f"EL-LOG-{row.id.hex.upper()}")
    assert result["manager_name"] == "账号实名" and result["manager_user_id"] == str(manager)
    mocked_choices.assert_awaited_once_with(
        session, user, user.org_id, "patrol_point:create", user_ids=[manager], assigned_role_no="logistics",
        allow_cross_org=True,
    )
    active_rule.assert_awaited_once_with(session, location.id, user.org_id, area="logistics", for_update=True)
    session.commit.assert_awaited_once()

    with pytest.raises(AppException, match="请选择后勤科账号"):
        asyncio.run(elevator_service.save_device(user, PatrolElevatorWrite(
            location_id=location.id, elevator_name="西侧电梯", manager_name="外部负责人",
        )))
    result = asyncio.run(elevator_service.save_device(user, PatrolElevatorWrite(
        location_id=location.id, elevator_name="西侧电梯", manager_user_id=manager,
    )))
    second = session.added[1]
    assert result["equipment_no"] == f"EL-{second.id.hex.upper()}"
    assert result["ledger_no"] == f"EL-LOG-{second.id.hex.upper()}"
    assert second.id != row.id and result["manager_user_id"] == str(manager)


def test_elevator_update_preserves_existing_numbers_and_rejects_unavailable_manager(monkeypatch):
    session = Session()
    user = actor("patrol_point:update")
    location = SimpleNamespace(id=uuid4(), org_id=user.org_id, coordinate_system_code="gcj02", location_name="教学楼")
    row = PatrolElevator(org_id=user.org_id, location_id=location.id, elevator_name="东梯",
                         equipment_no="E-01", ledger_no="T-01", manager_name="原负责人")
    choices = AsyncMock(return_value=[])
    monkeypatch.setattr(elevator_service, "get_session_context", lambda: session)
    monkeypatch.setattr(elevator_service.repo, "device", AsyncMock(return_value=row))
    location_check = AsyncMock()
    monkeypatch.setattr(elevator_service, "require_location_for_user", location_check)
    monkeypatch.setattr(elevator_service, "read_location_metadata", AsyncMock(return_value=location))
    monkeypatch.setattr(elevator_service, "business_account_choices", choices)

    payload = PatrolElevatorWrite(location_id=location.id, elevator_name="电梯 A", ledger_no=" ")
    result = asyncio.run(elevator_service.save_device(user, payload, row.id))
    assert (result["equipment_no"], result["ledger_no"], result["manager_name"]) == ("E-01", "T-01", "原负责人")
    location_check.assert_not_awaited()
    choices.assert_not_awaited()

    manager_id = uuid4()
    payload.manager_user_id = manager_id
    with pytest.raises(AppException, match="不在后勤科负责人可选范围"):
        asyncio.run(elevator_service.save_device(user, payload, row.id))
    assert row.manager_user_id is None and row.manager_name == "原负责人"
    choices.assert_awaited_once_with(
        session, user, user.org_id, "patrol_point:update", user_ids=[manager_id], assigned_role_no="logistics",
        allow_cross_org=True,
    )
    session.commit.assert_awaited_once()

    row.manager_user_id = manager_id
    name_only = PatrolElevatorWrite(location_id=location.id, elevator_name="电梯 A", manager_name="更换姓名")
    with pytest.raises(AppException, match="更换负责人时，请选择后勤科账号"):
        asyncio.run(elevator_service.save_device(user, name_only, row.id))
    unchanged = PatrolElevatorWrite(location_id=location.id, elevator_name="电梯 A",
                                   manager_user_id=None, manager_name="原负责人")
    result = asyncio.run(elevator_service.save_device(user, unchanged, row.id))
    assert result["manager_user_id"] == str(manager_id) and result["manager_name"] == "原负责人"


def test_elevator_manager_options_use_scoped_location_and_existing_device(monkeypatch):
    session = Session()
    user = actor("patrol_point:update")
    location = SimpleNamespace(id=uuid4(), org_id=user.org_id, coordinate_system_code="gcj02")
    device = SimpleNamespace(id=uuid4(), org_id=user.org_id, location_id=uuid4())
    manager = uuid4()
    accounts = AsyncMock(return_value=[{"user_id": manager, "display_name": "负责人", "department_name": "后勤科"}])
    location_check = AsyncMock(return_value=location)
    monkeypatch.setattr(elevator_service, "get_session_context", lambda: session)
    monkeypatch.setattr(elevator_service.repo, "device", AsyncMock(return_value=device))
    monkeypatch.setattr(elevator_service, "require_location_for_user", location_check)
    monkeypatch.setattr(elevator_service.patrol_repository, "point_for_location",
                        AsyncMock(return_value=SimpleNamespace(is_active=True, deleted_at=None)))
    monkeypatch.setattr(elevator_service, "business_account_choices", accounts)

    with pytest.raises(AppException, match="无权维护"):
        asyncio.run(elevator_service.manager_options(user, location.id, None, "负责"))
    result = asyncio.run(elevator_service.manager_options(user, location.id, device.id, "负责"))
    assert result == {"items": [{"user_id": str(manager), "display_name": "负责人", "department_name": "后勤科"}], "has_more": False}
    location_check.assert_awaited_once_with(session, location.id, user, "patrol_point:update", for_update=False)
    accounts.assert_awaited_once_with(
        session, user, user.org_id, "patrol_point:update", keyword="负责", assigned_role_no="logistics",
        allow_cross_org=True,
    )

    location.org_id = uuid4()
    with pytest.raises(AppException, match="不能跨组织"):
        asyncio.run(elevator_service.manager_options(user, location.id, device.id, "负责人"))
    accounts.assert_awaited_once()

    # 仍可在旧位置为档案更换负责人，即使旧位置已不可用于新的绑定。
    location_check.reset_mock()
    result = asyncio.run(elevator_service.manager_options(user, device.location_id, device.id, "负责"))
    assert result["items"][0]["user_id"] == str(manager)
    location_check.assert_not_awaited()


def test_elevator_location_options_use_enabled_effective_logistics_rules(monkeypatch):
    session = Session()
    user = actor("patrol_point:update")
    other_org = uuid4()
    location_ids = [uuid4() for _ in range(5)]
    allowed, unconfigured, stopped, non_gcj, foreign = location_ids
    locations = [
        {"id": str(location_id), "org_id": str(other_org if location_id == foreign else user.org_id),
         "location_name": "教学楼" if location_id == allowed else "其他位置",
         "coordinate_system_code": "wgs84" if location_id == non_gcj else "gcj02"}
        for location_id in location_ids
    ]
    rules = [
        SimpleNamespace(location_id=allowed, org_id=user.org_id, is_active=True, deleted_at=None, radius_m=100),
        SimpleNamespace(location_id=stopped, org_id=user.org_id, is_active=False, deleted_at=None, radius_m=200),
        SimpleNamespace(location_id=stopped, org_id=user.org_id, is_active=True, deleted_at=None, radius_m=200),
    ]
    selectable = AsyncMock(return_value=locations)
    settings = AsyncMock(return_value=rules)
    monkeypatch.setattr(elevator_service, "get_session_context", lambda: session)
    monkeypatch.setattr(elevator_service, "selectable_locations", selectable)
    monkeypatch.setattr(elevator_service.repo, "device", AsyncMock(return_value=SimpleNamespace(org_id=user.org_id)))
    monkeypatch.setattr(elevator_service.patrol_repository, "location_settings", settings)
    result = asyncio.run(elevator_service.location_options(user, uuid4()))
    assert result == {"items": [{"location_id": str(allowed), "location_name": "教学楼", "radius_m": 100}]}
    selectable.assert_awaited_once_with(user, "patrol_point:update")
    settings.assert_awaited_once_with(session, [(value, user.org_id) for value in (allowed, unconfigured, stopped)],
                                     area="logistics")


@pytest.mark.parametrize("is_active,deleted_at", [(None, None), (False, None), (True, date(2026, 11, 24))])
def test_rebinding_elevator_rejects_missing_disabled_or_deleted_rule(monkeypatch, is_active, deleted_at):
    session = Session()
    user = actor("patrol_point:update")
    location = SimpleNamespace(id=uuid4(), org_id=user.org_id, coordinate_system_code="gcj02")
    device = SimpleNamespace(id=uuid4(), org_id=user.org_id, location_id=uuid4())
    point = None if is_active is None else SimpleNamespace(is_active=is_active, deleted_at=deleted_at)
    monkeypatch.setattr(elevator_service, "get_session_context", lambda: session)
    monkeypatch.setattr(elevator_service.repo, "device", AsyncMock(return_value=device))
    monkeypatch.setattr(elevator_service, "require_location_for_user", AsyncMock(return_value=location))
    rule = AsyncMock(return_value=point)
    monkeypatch.setattr(elevator_service.patrol_repository, "point_for_location", rule)
    with pytest.raises(AppException, match="已启用的后勤巡查位置"):
        asyncio.run(elevator_service.save_device(
            user, PatrolElevatorWrite(location_id=location.id, elevator_name="电梯"), device.id,
        ))
    rule.assert_awaited_once_with(session, location.id, user.org_id, area="logistics", for_update=True)
    session.commit.assert_not_awaited()


def test_existing_elevator_can_move_to_an_enabled_rule_in_its_org(monkeypatch):
    session = Session()
    user = actor("patrol_point:update")
    device = PatrolElevator(org_id=user.org_id, location_id=uuid4(), elevator_name="东梯",
                            equipment_no="E-01", ledger_no="T-01", manager_name="负责人")
    location = SimpleNamespace(id=uuid4(), org_id=user.org_id, coordinate_system_code="gcj02", location_name="新场所")
    location_check = AsyncMock(return_value=location)
    monkeypatch.setattr(elevator_service, "get_session_context", lambda: session)
    monkeypatch.setattr(elevator_service.repo, "device", AsyncMock(return_value=device))
    monkeypatch.setattr(elevator_service, "read_location_metadata", AsyncMock(return_value=location))
    monkeypatch.setattr(elevator_service, "require_location_for_user", location_check)
    monkeypatch.setattr(elevator_service.patrol_repository, "point_for_location",
                        AsyncMock(return_value=SimpleNamespace(is_active=True, deleted_at=None)))

    payload = PatrolElevatorWrite(location_id=location.id, elevator_name="电梯")
    response = asyncio.run(elevator_service.save_device(user, payload, device.id))
    assert response["location_id"] == str(location.id) and response["location_name"] == "新场所"
    assert response["equipment_no"] == "E-01" and response["manager_name"] == "负责人"
    location_check.assert_awaited_once_with(session, location.id, user, "patrol_point:update", for_update=True)
    session.commit.assert_awaited_once()


def test_prepare_daily_validates_location_date_permission_and_duplicate(monkeypatch):
    today = datetime(2026, 11, 24, 9, tzinfo=LOCAL_TIMEZONE)
    user = actor("patrol_record:create")
    location = SimpleNamespace(id=uuid4(), org_id=user.org_id)
    first = PatrolElevator(org_id=user.org_id, location_id=location.id, elevator_name="东梯",
                           equipment_no="E-01", ledger_no="T-01", manager_name="负责人甲")
    second = PatrolElevator(org_id=user.org_id, location_id=location.id, elevator_name="西梯",
                            equipment_no="E-02", ledger_no="T-02", manager_name="负责人乙")
    devices = {item.id: item for item in (first, second)}
    async def read_device(session, elevator_id, **options):
        assert options["for_update"]
        return devices[elevator_id]

    monkeypatch.setattr(elevator_service.repo, "device", read_device)
    monkeypatch.setattr(elevator_service.repo, "valid_daily_exists",
                        AsyncMock(side_effect=lambda session, elevator_id, day: elevator_id == first.id))
    monkeypatch.setattr(elevator_service.repo, "org_name", AsyncMock(return_value="测试单位"))
    with pytest.raises(AppException, match="已有正式记录"):
        asyncio.run(elevator_service.prepare_daily(None, checkin(first.id), location, user, today))
    day = asyncio.run(elevator_service.prepare_daily(None, checkin(second.id), location, user, today))
    assert (day.elevator_id, day.inspection_date, day.equipment_no_snapshot) == (second.id, today.date(), "E-02")
    with pytest.raises(AppException, match="位置已变化"):
        asyncio.run(elevator_service.prepare_daily(None, checkin(second.id), SimpleNamespace(id=uuid4(), org_id=user.org_id), user, today))
    with pytest.raises(AppException, match="不能晚于今天"):
        asyncio.run(elevator_service.prepare_daily(None, checkin(second.id, inspection_date=date(2026, 11, 25)), location, user, today))
    older = checkin(second.id, inspection_date=date(2026, 11, 23))
    with pytest.raises(AppException, match="无权补录"):
        asyncio.run(elevator_service.prepare_daily(None, older, location, user, today))
    user.permissions.append(PERM_BACKFILL)
    require_location = AsyncMock()
    monkeypatch.setattr(elevator_service, "require_location_for_user", require_location)
    with pytest.raises(AppException, match="填写原因"):
        asyncio.run(elevator_service.prepare_daily(None, older, location, user, today))
    older.backfill_reason = "补登记纸质记录"
    day = asyncio.run(elevator_service.prepare_daily(None, older, location, user, today))
    assert day.inspection_date == older.inspection_date
    assert day.backfill_reason == older.backfill_reason
    require_location.assert_awaited_with(None, location.id, user, PERM_BACKFILL)


def test_checks_and_photos_share_transaction_and_result_is_derived(monkeypatch):
    session = Session()
    user = actor("patrol_record:create")
    location = SimpleNamespace(id=uuid4(), org_id=user.org_id, latitude=30, longitude=110, location_name="教学楼")
    point = SimpleNamespace(id=uuid4(), org_id=user.org_id, radius_m=200)
    elevator = checkin(handling_result="已处理")
    elevator.results[next(iter(DAILY_ITEMS))] = "maintenance_notified"
    payload = PatrolCheckinWrite(location_id=location.id, latitude=30, longitude=110,
                                 result_code="normal", remark="门系统异常", photo_ids=[uuid4()], elevator=elevator)
    day = PatrolElevatorDaily(org_id=user.org_id, elevator_id=elevator.elevator_id, inspection_date=date(2026, 11, 24),
                              elevator_name_snapshot="东梯", equipment_no_snapshot="E-01")
    monkeypatch.setattr(patrol, "get_session_context", lambda: session)
    monkeypatch.setattr(patrol.service, "_checkin_point", AsyncMock(return_value=(point, location)))
    monkeypatch.setattr(elevator_service, "prepare_daily", AsyncMock(return_value=day))
    monkeypatch.setattr(patrol.repository, "department_name", AsyncMock(return_value=None))
    bind = AsyncMock(side_effect=AppException("照片不可绑定"))
    monkeypatch.setattr(patrol.file_service, "bind", bind)
    with pytest.raises(AppException, match="照片不可绑定"):
        asyncio.run(patrol.service.check_in(payload, user))
    session.commit.assert_not_awaited()
    record, archived, *items = session.added
    assert isinstance(record, PatrolRecord) and record.result_code == "abnormal" and archived.record_id == record.id
    assert len(items) == 14 and all(isinstance(item, PatrolElevatorItem) and item.daily_id == day.id for item in items)
    bind.assert_awaited_once()


def test_void_retains_original_and_captures_actor(monkeypatch):
    session = Session()
    user = actor("patrol_record:delete")
    day = PatrolElevatorDaily(elevator_id=uuid4(), inspection_date=date(2026, 11, 24))
    row = PatrolRecord(org_id=user.org_id)
    monkeypatch.setattr(elevator_service, "get_session_context", lambda: session)
    monkeypatch.setattr(elevator_service.repo, "daily_for_void", AsyncMock(return_value=(day, row)))
    asyncio.run(elevator_service.void_record(user, row.id, "原记录填错"))
    assert day.voided_at and day.voided_by == user.user_id and day.void_reason == "原记录填错"
    session.commit.assert_awaited_once()
    with pytest.raises(AppException, match="已作废"):
        asyncio.run(elevator_service.void_record(user, row.id, "重复操作"))


def test_export_is_scoped_by_both_permissions_and_denies_unscoped_identity(monkeypatch):
    session = Session()
    user = actor("patrol_record:list", PERM_EXPORT)
    user.permission_scopes[PERM_EXPORT] = "self"
    monkeypatch.setattr(elevator_service, "get_session_context", lambda: session)
    monkeypatch.setattr(elevator_service.repo, "report_days", AsyncMock(return_value=[]))
    identity = AsyncMock(return_value=None)
    monkeypatch.setattr(elevator_service.repo, "report_identity", identity)
    with pytest.raises(AppException, match="没有可导出"):
        asyncio.run(elevator_service.export_month(user, SimpleNamespace(month="2026-02", elevator_id=uuid4())))
    conditions = identity.await_args.args[2]
    compiled = elevator_service.repo._report().where(*conditions).compile(dialect=postgresql.dialect())
    assert "fac_patrol_record.org_id" in str(compiled) and user.org_id in compiled.params.values()
    assert "fac_patrol_record.created_by" in str(compiled) and user.user_id in compiled.params.values()
    assert "logistics" in compiled.params.values()


def test_http_export_requires_both_permissions_and_original_route_rejects_specialized_data():
    app = FastAPI()
    app.include_router(router)
    with TestClient(app) as client:
        for permission in ("patrol_record:list", PERM_EXPORT):
            app.dependency_overrides[get_current_user] = lambda: actor(permission)
            assert client.get("/api/patrol/elevator-reports/options").status_code == 403
        app.dependency_overrides[get_current_user] = lambda: actor("patrol_record:create")
        with pytest.raises(AppException, match="使用电梯日管控打卡入口"):
            client.post("/api/patrol/records/check-in", json=PatrolCheckinWrite(
                location_id=uuid4(), latitude=30, longitude=110, result_code="normal",
                photo_ids=[uuid4()], elevator=checkin(),
            ).model_dump(mode="json"))


def test_monthly_workbook_maps_symbols_and_duty_staff_and_leaves_signatures_blank(tmp_path):
    equipment_no = "EL-01A20CDEAC7F76F0BBB50137CFF652F3"
    ledger_no = "EL-LOG-" + "A" * 57
    identity = SimpleNamespace(org_name_snapshot="测试单位", manager_name_snapshot="负责人甲",
                               equipment_no_snapshot=equipment_no, ledger_no_snapshot=ledger_no)
    earlier_inspection = SimpleNamespace(id=uuid4(), inspection_date=date(2028, 2, 4))
    earlier_record = SimpleNamespace(inspector_name_snapshot="后勤科演示")
    inspection = SimpleNamespace(id=uuid4(), inspection_date=date(2028, 2, 29),
                                 handling_result="联系维保处理", backfill_reason="补录原因")
    record = SimpleNamespace(inspector_name_snapshot="=1+1", remark="检查发现异常", result_code="abnormal")
    codes = list(DAILY_RESULTS)
    items = {key: SimpleNamespace(result_code=codes[index % 4]) for index, key in enumerate(DAILY_ITEMS)}
    blob = build_daily_workbook(date(2028, 2, 1), date(2028, 2, 29), identity,
                                [(earlier_inspection, earlier_record), (inspection, record)], {inspection.id: items})
    workbook = load_workbook(BytesIO(blob))
    assert workbook.sheetnames == ["封面", "电梯日常巡查记录表"]
    cover, sheet = workbook.worksheets
    assert cover["A8"].value.endswith(equipment_no) and "2028年02月29日" in cover["A10"].value
    assert cover["A9"].value.endswith(ledger_no)
    assert cover["A9"].alignment.horizontal == cover["A9"].alignment.vertical == "center"
    assert {"E2:W2", "X2:AF2"} <= {str(merged) for merged in sheet.merged_cells.ranges}
    assert sheet["E2"].value == f"电梯编号：{equipment_no}" and not sheet["E2"].alignment.wrap_text
    assert sheet["X2"].value == "日期：2028年02月"
    assert [sheet[f"AD{row}"].value for row in range(4, 8)] == ["√", "×", "○", "△"]
    assert sheet["AD3"].value == 29 and sheet["AE3"].value is None and sheet["AF3"].value is None
    assert sheet["AC4"].value is None and sheet["AC19"].value is None
    assert sheet["A19"].value == "巡查值班人员" and sheet["E19"].value == "后勤科演示"
    assert sheet["AD19"].data_type == "s" and sheet["AD19"].value == "=1+1"
    assert all(cell.value is None for cell in sheet[18][1:])
    assert all(cell.value is None for cell in sheet["AG"][3:20])
    assert sheet.page_setup.orientation == "landscape" and sheet.page_setup.fitToWidth == 1
    assert "$AG$20" in sheet.print_area and sheet.max_row == 20
    (tmp_path / "elevator-report.xlsx").write_bytes(blob)


def test_monthly_workbook_empty_month_shows_notice_in_date_header():
    equipment_no = "自定义电梯编号" * 9
    identity = SimpleNamespace(org_name_snapshot="测试单位", manager_name_snapshot="负责人甲",
                               equipment_no_snapshot=equipment_no, ledger_no_snapshot="T-01")
    blob = build_daily_workbook(date(2026, 4, 1), date(2026, 4, 30), identity, [], {})
    sheet = load_workbook(BytesIO(blob)).worksheets[1]
    assert sheet["X2"].value == "日期：2026年04月\n本月无有效记录"
    assert sheet["X2"].alignment.wrap_text
    assert sheet["E2"].value == f"电梯编号：{equipment_no}" and sheet["E2"].alignment.wrap_text
    assert sheet.row_dimensions[2].height >= 48
    assert sheet["B19"].value is None and sheet["AF3"].value is None
    assert "$AG$20" in sheet.print_area and sheet.max_row == 20
