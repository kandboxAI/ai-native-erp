from datetime import date, timedelta
from uuid import UUID

from sqlalchemy.exc import IntegrityError

from app.auth.scope_filters import scoped_conditions
from app.core.exceptions import AppException
from app.framework.datetime_local import format_display_datetime, local_now
from app.framework.db.session import get_session_context
from app.modules.location.public import read_location_metadata, require_location_for_user, selectable_locations
from app.modules.patrol import elevator_repository as repo
from app.modules.patrol.elevator_spec import (
    DAILY_ITEMS, DAILY_RESULTS, ELEVATOR_MANAGER_ROLE_NO, PERM_BACKFILL, PERM_EXPORT, daily_checklist,
)
from app.modules.patrol.models import PatrolElevator, PatrolElevatorDaily, PatrolElevatorItem, PatrolRecord
from app.modules.patrol.repository import record_area_condition, repository as patrol_repository
from app.modules.user_profile.public import business_account_choices


def daily_data(day, items=None):
    if day is None:
        return None
    summary = {
        "elevator_id": str(day.elevator_id),
        "elevator_name": day.elevator_name_snapshot,
        "equipment_no": day.equipment_no_snapshot,
        "inspection_date": day.inspection_date.isoformat(),
        "voided_at": format_display_datetime(day.voided_at) if day.voided_at else None,
    }
    if items is None:
        return summary
    return {
        **summary,
        "handling_result": day.handling_result,
        "backfill_reason": day.backfill_reason,
        "void_reason": day.void_reason,
        "items": [
            {"item_key": item.item_key, "item_name": item.item_name_snapshot,
             "result_code": item.result_code, "result_label": DAILY_RESULTS[item.result_code][0]}
            for key in DAILY_ITEMS if (item := items.get(key)) is not None
        ],
    }


def device_option(row):
    return {"id": str(row.id), "elevator_name": row.elevator_name, "equipment_no": row.equipment_no}


async def _device_row(session, row):
    location = await read_location_metadata(session, row.location_id, row.org_id)
    return {
        **device_option(row), "org_id": str(row.org_id), "location_id": str(row.location_id),
        "location_name": location.location_name if location else None,
        "ledger_no": row.ledger_no, "manager_name": row.manager_name, "is_active": row.is_active,
        "manager_user_id": str(row.manager_user_id) if row.manager_user_id else None,
    }


async def list_devices(user, page, page_size):
    async with get_session_context() as session:
        rows, total = await repo.list_devices(session, scoped_conditions(PatrolElevator, user, "patrol_point:list"), page, page_size)
        return {"list": [await _device_row(session, row) for row in rows], "total": total}


async def delete_device(user, elevator_id):
    permission = "patrol_point:delete"
    if permission not in user.permissions:
        raise AppException("无权删除电梯档案", status_code=403)
    async with get_session_context() as session:
        row = await repo.device(
            session, elevator_id, scoped_conditions(PatrolElevator, user, permission), for_update=True,
        )
        if row is None:
            raise AppException("电梯档案不存在或已删除", status_code=404)
        row.is_active = False
        row.deleted_at = local_now()
        row.deleted_by = user.user_id
        row.updated_by = user.user_id
        session.add(row)
        await session.commit()
    return {"id": str(elevator_id), "deleted": True}


def _settings_permission(user, elevator_id):
    permission = "patrol_point:update" if elevator_id else "patrol_point:create"
    if permission not in user.permissions:
        raise AppException("无权维护电梯档案", status_code=403)
    return permission


async def _device_for_edit(session, user, elevator_id, permission):
    if elevator_id is None:
        return None
    current = await repo.device(session, elevator_id, scoped_conditions(PatrolElevator, user, permission))
    if current is None:
        raise AppException("电梯档案不存在", status_code=404)
    return current


def _is_enabled_point(point):
    return point is not None and point.is_active and point.deleted_at is None


async def location_options(user, elevator_id):
    permission = _settings_permission(user, elevator_id)
    accessible_locations = await selectable_locations(user, permission)
    async with get_session_context() as session:
        current = await _device_for_edit(session, user, elevator_id, permission)
        locations = {
            (UUID(item["id"]), UUID(item["org_id"])): item["location_name"]
            for item in accessible_locations
            if item["coordinate_system_code"] == "gcj02"
            and (current is None or item["org_id"] == str(current.org_id))
        }
        rows = await patrol_repository.location_settings(session, list(locations), area="logistics")
        # 同一位置有历史配置时，沿用现场打卡选择当前规则的优先级。
        rules = {(row.location_id, row.org_id): row for row in reversed(rows)}
    return {"items": [
        {"location_id": str(key[0]), "location_name": name, "radius_m": rules[key].radius_m}
        for key, name in locations.items() if _is_enabled_point(rules.get(key))
    ]}


async def _require_patrol_location(session, user, permission, location_id, current, *, for_update=False):
    location = await require_location_for_user(session, location_id, user, permission, for_update=for_update)
    if current is not None and location.org_id != current.org_id:
        raise AppException("电梯档案不能跨组织调整位置")
    if location.coordinate_system_code != "gcj02":
        raise AppException("请选择使用 GCJ-02 坐标的统一位置")
    point = await patrol_repository.point_for_location(
        session, location.id, location.org_id, area="logistics", for_update=for_update,
    )
    if not _is_enabled_point(point):
        raise AppException("请选择已启用的后勤巡查位置，或先到巡查位置设置巡查规则", status_code=409)
    return location


async def manager_options(user, location_id, elevator_id, keyword):
    permission = _settings_permission(user, elevator_id)
    async with get_session_context() as session:
        current = await _device_for_edit(session, user, elevator_id, permission)
        if current is not None and current.location_id == location_id:
            org_id = current.org_id
        else:
            location = await _require_patrol_location(session, user, permission, location_id, current)
            org_id = location.org_id
        accounts = await business_account_choices(
            session, user, org_id, permission, keyword=keyword, assigned_role_no=ELEVATOR_MANAGER_ROLE_NO,
            allow_cross_org=True,
        )
    return {
        "items": [{**account, "user_id": str(account["user_id"])} for account in accounts[:50]],
        "has_more": len(accounts) > 50,
    }


async def save_device(user, payload, elevator_id=None):
    permission = "patrol_point:update" if elevator_id else "patrol_point:create"
    async with get_session_context() as session:
        conditions = scoped_conditions(PatrolElevator, user, permission)
        current = await _device_for_edit(session, user, elevator_id, permission)
        # 保留原绑定时允许维护历史档案；新增、更换位置才校验巡查规则。
        location = None
        if current is None or current.location_id != payload.location_id:
            location = await _require_patrol_location(session, user, permission, payload.location_id, current, for_update=True)
        if current is not None:
            row = await repo.device(session, elevator_id, conditions, for_update=True)
            if row is None:
                raise AppException("电梯档案不存在", status_code=404)
            if location is None and row.location_id != payload.location_id:
                raise AppException("电梯打卡位置已变化，请刷新后重试", status_code=409)
            if location is not None and row.org_id != location.org_id:
                raise AppException("电梯档案不能跨组织调整位置")
        else:
            if payload.manager_user_id is None:
                raise AppException("请选择后勤科账号作为电梯负责人")
            row = PatrolElevator(org_id=location.org_id, created_by=user.user_id)

        if payload.manager_user_id is not None and payload.manager_user_id != row.manager_user_id:
            choices = await business_account_choices(
                session, user, row.org_id, permission, user_ids=[payload.manager_user_id],
                assigned_role_no=ELEVATOR_MANAGER_ROLE_NO, allow_cross_org=True,
            )
            if not choices:
                raise AppException("所选账号已停用或不在后勤科负责人可选范围内，请重新选择", status_code=409)
            row.manager_user_id = payload.manager_user_id
            row.manager_name = choices[0]["display_name"]
        elif payload.manager_name and payload.manager_name != row.manager_name:
            raise AppException("更换负责人时，请选择后勤科账号", status_code=409)

        # 用同一个档案主键派生两类编号，依靠现有组织唯一约束保护手填和自动编号。
        number_suffix = row.id.hex.upper()
        row.equipment_no = payload.equipment_no or row.equipment_no or f"EL-{number_suffix}"
        row.ledger_no = payload.ledger_no or row.ledger_no or f"EL-LOG-{number_suffix}"
        row.elevator_name = payload.elevator_name
        row.location_id = payload.location_id
        row.is_active = payload.is_active
        row.updated_by = user.user_id
        session.add(row)
        try:
            await session.commit()
        except IntegrityError as exc:
            if getattr(exc.orig, "sqlstate", None) != "23505":
                raise
            raise AppException("该组织已使用此设备编号或台账编号", status_code=409) from exc
        return await _device_row(session, row)


async def mobile_options(session, points, user):
    from .elevator_cycle_spec import cycle_checklists
    devices = await repo.active_devices(session, [(UUID(row["location_id"]), UUID(row["org_id"])) for row in points])
    by_location = {}
    for device in devices:
        by_location.setdefault((str(device.location_id), str(device.org_id)), []).append(device_option(device))
    for point in points:
        point["elevators"] = by_location.get((point["location_id"], point["org_id"]), [])
    return {
        "elevator_checklist": daily_checklist(),
        "elevator_cycle_checklists": cycle_checklists(),
        "can_backfill": PERM_BACKFILL in user.permissions,
        "business_date": local_now().date().isoformat(),
    }


async def prepare_daily(session, payload, location, user, now):
    inspection_date = payload.inspection_date or now.date()
    if inspection_date > now.date():
        raise AppException("检查日期不能晚于今天")
    if inspection_date < now.date():
        if PERM_BACKFILL not in user.permissions:
            raise AppException("无权补录电梯日管控记录", status_code=403)
        await require_location_for_user(session, location.id, user, PERM_BACKFILL)
        if not payload.backfill_reason:
            raise AppException("补录时请填写原因")
    elif payload.backfill_reason:
        raise AppException("当天检查无需填写补录原因")
    device = await repo.device(session, payload.elevator_id, for_update=True)
    if (device is None or device.location_id != location.id
            or device.org_id != location.org_id or not device.is_active):
        raise AppException("该电梯未启用或巡查位置已变化，请重新选择", status_code=409)
    if await repo.valid_daily_exists(session, device.id, inspection_date):
        raise AppException("该电梯在此日期已有正式记录", status_code=409)
    return PatrolElevatorDaily(
        org_id=device.org_id, elevator_id=device.id, inspection_date=inspection_date,
        elevator_name_snapshot=device.elevator_name, equipment_no_snapshot=device.equipment_no,
        ledger_no_snapshot=device.ledger_no, manager_name_snapshot=device.manager_name,
        org_name_snapshot=await repo.org_name(session, device.org_id),
        handling_result=payload.handling_result or None,
        backfill_reason=payload.backfill_reason or None,
        created_by=user.user_id, updated_by=user.user_id,
    )


async def void_record(user, record_id, reason):
    conditions = [record_area_condition("logistics"), *scoped_conditions(PatrolRecord, user, "patrol_record:delete")]
    async with get_session_context() as session:
        result = await repo.daily_for_void(session, record_id, conditions)
        if result is None:
            raise AppException("电梯日管控记录不存在", status_code=404)
        day, _ = result
        if day.voided_at is not None:
            raise AppException("该记录已作废", status_code=409)
        day.voided_at = local_now()
        day.voided_by = day.updated_by = user.user_id
        day.void_reason = reason
        await session.commit()
        return daily_data(day)


def _export_scope(user):
    return [record_area_condition("logistics"),
            *scoped_conditions(PatrolRecord, user, "patrol_record:list"),
            *scoped_conditions(PatrolRecord, user, PERM_EXPORT)]


async def export_options(user):
    from . import elevator_cycle_repository as cycles
    from .elevator_cycle_models import PatrolElevatorCycle
    async with get_session_context() as session:
        daily_devices = await repo.report_devices(session, _export_scope(user))
        cycle_devices = await cycles.report_devices(session, [*scoped_conditions(PatrolElevatorCycle, user, "patrol_record:list"),
                                                              *scoped_conditions(PatrolElevatorCycle, user, PERM_EXPORT)])
        visible = {row.id: row for row in [*daily_devices, *cycle_devices]}
        return {"list": [device_option(row) for row in sorted(visible.values(), key=lambda row: (row.elevator_name, row.id))],
                "month": local_now().date().isoformat()[:7]}


async def export_month(user, payload):
    from app.modules.patrol.elevator_excel import build_daily_workbook

    start = date.fromisoformat(f"{payload.month}-01")
    end = (start.replace(day=28) + timedelta(days=4)).replace(day=1)
    conditions = _export_scope(user)
    async with get_session_context() as session:
        rows = await repo.report_days(session, payload.elevator_id, start, end, conditions)
        identity = rows[-1] if rows else await repo.report_identity(session, payload.elevator_id, conditions)
        if identity is None:
            raise AppException("没有可导出的电梯记录", status_code=404)
        items = await repo.items_by_daily(session, [day for day, _ in rows])
    report, _ = identity
    return build_daily_workbook(start, end - timedelta(days=1), report, rows, items)
