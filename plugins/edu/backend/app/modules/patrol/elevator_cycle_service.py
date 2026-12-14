from sqlalchemy import or_
from sqlalchemy.exc import IntegrityError

from app.auth.scope_filters import register_related_scope, scoped_conditions
from app.core.exceptions import AppException
from app.framework.datetime_local import format_display_datetime, local_now
from app.framework.db.session import get_session_context
from app.modules.file.service import PHOTO_MAX_BYTES, register_file_access, register_file_scene, service as files
from app.modules.location.public import require_location_for_user

from . import elevator_cycle_repository as repo, elevator_repository as devices
from .elevator_cycle_models import (
    PatrolElevatorCycle as Cycle, PatrolElevatorCycleItem as Item, PatrolElevatorCycleEvent as Event,
    PatrolElevatorHazard as Hazard, PatrolElevatorHazardSource as Source, PatrolElevatorHazardEvent as HazardEvent,
)
from .elevator_cycle_spec import (
    CYCLE_ITEMS, CYCLE_RESULTS, CYCLE_STATUSES, CYCLE_TYPES, RISK_LEVELS,
    VALID_CYCLE_STATUSES, PERM_HAZARD_LIST, PERM_HAZARD_CREATE,
    period,
)
from .elevator_spec import PERM_BACKFILL
from .elevator_cycle_schemas import HazardSourceWrite, HazardWrite
from .models import PatrolElevator, PatrolRecord
from .repository import record_area_condition, repository as patrol_repo

CYCLE_BUSINESS = "fac_patrol_elevator_cycle"
HAZARD_BUSINESS = "fac_patrol_elevator_hazard"
SCENE = "patrol_elevator_evidence"
register_file_scene(SCENE, kinds={"image"}, max_bytes=PHOTO_MAX_BYTES, max_count=6)


def require_permission(user, permission):
    if permission not in user.permissions:
        raise AppException("没有执行此操作的权限", status_code=403)


async def commit(session):
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        if getattr(exc.orig, "sqlstate", None) == "23505":
            raise AppException("本周期或来源项目已有记录，请刷新后打开原记录继续办理", status_code=409) from exc
        raise


def scope(model, user, permission):
    require_permission(user, permission)
    return scoped_conditions(model, user, permission)


def check_version(row, version):
    if version != row.version_no:
        raise AppException("记录已被其他人员修改，请刷新后重试", status_code=409)


def check_date(day, reason, user):
    today = local_now().date()
    if day > today:
        raise AppException("检查日期不能晚于今天")
    if day < today:
        require_permission(user, PERM_BACKFILL)
        if not reason:
            raise AppException("补录历史检查时请填写原因")


async def required(session, model, row_id, user, permission, *, lock=False, mine=False):
    conditions = scope(model, user, permission)
    if mine:
        conditions.append(model.created_by == user.user_id)
    row = await repo.get(session, model, row_id, conditions, lock=lock)
    if row is None:
        raise AppException("记录不存在或不在可操作范围内", status_code=404)
    return row


def item_data(item, hazard_id=None):
    return {"id": str(item.id), "item_key": item.item_key, "category": item.category_snapshot,
            "item_name": item.item_name_snapshot, "content": item.content_snapshot,
            "result_code": item.result_code, "result_label": CYCLE_RESULTS.get(item.result_code),
            "issue_description": item.issue_description, "action_taken": item.action_taken, "remark": item.remark,
            "hazard": {"risk_level_code": item.hazard_risk_level_code} if item.is_hazard else None,
            "hazard_id": str(hazard_id) if hazard_id else None}


def cycle_data(row):
    return {"id": str(row.id), "elevator_id": str(row.elevator_id),
            "elevator_name": row.elevator_name_snapshot, "inspection_type_code": row.inspection_type_code,
            "inspection_type_label": CYCLE_TYPES[row.inspection_type_code],
            "inspection_date": row.inspection_date.isoformat(), "period_start": row.period_start.isoformat(),
            "period_end": row.period_end.isoformat(), "status_code": "recorded" if row.status_code in VALID_CYCLE_STATUSES else "incomplete" if row.status_code in {"draft", "returned"} else row.status_code,
            "status_label": CYCLE_STATUSES[row.status_code], "version_no": row.version_no,
            "inspector_user_id": str(row.inspector_user_id), "inspector_name": row.inspector_name_snapshot,
            "reviewer_name": None, "backfill_reason": row.backfill_reason,
            "created_by": str(row.created_by), "submitted_at": format_display_datetime(row.submitted_at) if row.submitted_at else None}


def hazard_data(row):
    return {"id": str(row.id), "elevator_id": str(row.elevator_id), "elevator_name": row.elevator_name_snapshot,
            "description": row.description, "risk_level_code": row.risk_level_code,
            "risk_level_label": RISK_LEVELS[row.risk_level_code],
            "discoverer_user_id": str(row.discoverer_user_id) if row.discoverer_user_id else None,
            "discoverer_name": row.discoverer_name_snapshot,
            "discovered_on": row.discovered_on.isoformat(), "version_no": row.version_no,
            "created_at": format_display_datetime(row.created_at)}


async def timeline(session, parent, event_model, column, business, *, event_keys=None):
    events = await repo.events(session, event_model, column, parent)
    if event_keys is not None:
        events = [event for event in events if event.event_key in event_keys]
    attachments = await files.list_for_business(session, business, [parent.id])
    from app.modules.file.service import file_item
    return [{"id": str(event.id), "status_code": event.status_code,
             "note": (f"关联维修工单 {event.repair_order_no_snapshot}。{event.note}"
                      if getattr(event, "repair_order_no_snapshot", None) else event.note), "actor_name": event.actor_name_snapshot,
             "actor_user_id": str(event.actor_user_id), "created_at": format_display_datetime(event.created_at),
             "photos": [file_item(image) for image in attachments if image.business_sub_id == event.id]}
            for event in events]


async def cycle_detail(user, row_id, *, mine=False):
    async with get_session_context() as session:
        row = await required(session, Cycle, row_id, user, "patrol_record:mine" if mine else "patrol_record:list", mine=mine)
        links = await repo.cycle_hazard_links(session, row)
        return {**cycle_data(row), "items": [item_data(item, links.get(item.id)) for item in await repo.items(session, row)],
                "events": await timeline(session, row, Event, Event.cycle_id, CYCLE_BUSINESS)}


async def list_cycles(user, query):
    permission = "patrol_record:mine" if query.mine else "patrol_record:list"
    conditions = scope(Cycle, user, permission)
    if query.mine:
        conditions.append(Cycle.created_by == user.user_id)
    for key in ("elevator_id", "inspection_type_code"):
        if (value := getattr(query, key)) is not None:
            conditions.append(getattr(Cycle, key) == value)
    if query.status_code:
        statuses = VALID_CYCLE_STATUSES if query.status_code == "recorded" else ("draft", "returned") if query.status_code == "incomplete" else ("voided",)
        conditions.append(Cycle.status_code.in_(statuses))
    if query.date_from:
        conditions.append(Cycle.inspection_date >= query.date_from)
    if query.date_to:
        conditions.append(Cycle.inspection_date <= query.date_to)
    async with get_session_context() as session:
        rows, total = await repo.page(session, Cycle, conditions, query.page, query.page_size)
        return {"list": [cycle_data(row) for row in rows], "total": total}


def validate_complete(items, kind):
    if {item.item_key for item in items} != CYCLE_ITEMS[kind].keys() or any(item.result_code not in CYCLE_RESULTS for item in items):
        raise AppException("请逐项填写全部检查结果")
    if any(item.result_code == "unqualified" and not item.issue_description for item in items):
        raise AppException("不合格项目须填写问题描述")


async def save_cycle(user, payload, row_id=None):
    """完整巡查、现场证据和隐患登记一次提交；不产生草稿或审核任务。"""
    require_permission(user, "patrol_record:create")
    check_date(payload.inspection_date, payload.backfill_reason, user)
    validate_complete(payload.items, payload.inspection_type_code)
    async with get_session_context() as session:
        device = await devices.device(session, payload.elevator_id, for_update=True)
        if device is None or not device.is_active:
            raise AppException("电梯不存在或已停用", status_code=404)
        location = await require_location_for_user(session, device.location_id, user, "patrol_record:create", for_update=True)
        if location.org_id != device.org_id:
            raise AppException("电梯与打卡位置所属组织不一致", status_code=409)
        if payload.inspection_date < local_now().date():
            await require_location_for_user(session, location.id, user, PERM_BACKFILL)
        point = await patrol_repo.point_for_location(session, location.id, device.org_id, area="logistics", for_update=True)
        if point is None or not point.is_active or point.deleted_at or location.coordinate_system_code != "gcj02":
            raise AppException("该电梯打卡位置的巡查规则已失效", status_code=409)
        from .service import haversine_distance_m
        distance = round(haversine_distance_m(float(location.latitude), float(location.longitude), payload.latitude, payload.longitude), 2)
        if distance > point.radius_m and not payload.outside_reason:
            raise AppException("超出打卡范围时必须填写范围外原因")
        start, end = period(payload.inspection_type_code, payload.inspection_date)
        occupied_id = await repo.occupied(session, device.id, payload.inspection_type_code, start)
        if row_id or occupied_id:
            row = await required(session, Cycle, row_id or occupied_id, user, "patrol_record:create", lock=True, mine=True)
            if row.status_code not in {"draft", "returned"}:
                raise AppException("本周期已有有效巡查记录，请勿重复登记", status_code=409)
            if payload.version_no is not None:
                check_version(row, payload.version_no)
            if (row.elevator_id, row.inspection_type_code, row.period_start) != (device.id, payload.inspection_type_code, start):
                raise AppException("不能更换历史记录的电梯或周期", status_code=409)
            row.version_no += 1
        else:
            row = Cycle(org_id=device.org_id, elevator_id=device.id, inspection_type_code=payload.inspection_type_code,
                inspection_date=payload.inspection_date, period_start=start, period_end=end,
                elevator_name_snapshot=device.elevator_name, equipment_no_snapshot=device.equipment_no,
                ledger_no_snapshot=device.ledger_no, manager_name_snapshot=device.manager_name,
                org_name_snapshot=await devices.org_name(session, device.org_id),
                inspector_user_id=user.user_id, inspector_name_snapshot=(user.display_name or "未登记姓名")[:128],
                created_by=user.user_id, updated_by=user.user_id)
        row.inspection_date = payload.inspection_date
        row.backfill_reason = payload.backfill_reason
        row.elevator_name_snapshot = device.elevator_name
        row.equipment_no_snapshot = device.equipment_no
        row.ledger_no_snapshot = device.ledger_no
        row.manager_name_snapshot = device.manager_name
        row.org_name_snapshot = await devices.org_name(session, device.org_id)
        row.inspector_user_id = user.user_id
        row.inspector_name_snapshot = (user.display_name or "未登记姓名")[:128]
        row.reviewer_user_id = None
        row.reviewer_name_snapshot = None
        row.reviewed_at = None
        row.status_code = "recorded"
        row.submitted_at = local_now()
        row.updated_by = user.user_id
        session.add(row)
        await session.flush()
        existing = {item.item_key: item for item in await repo.items(session, row)}
        links = await repo.cycle_hazard_links(session, row)
        saved_items = {}
        for answer in payload.items:
            key = answer.item_key
            category, name, content = CYCLE_ITEMS[row.inspection_type_code][key]
            item = existing.get(key) or Item(org_id=row.org_id, cycle_id=row.id, item_key=key,
                category_snapshot=category, item_name_snapshot=name, content_snapshot=content, created_by=user.user_id)
            for attr in ("result_code", "issue_description", "action_taken", "remark"):
                setattr(item, attr, getattr(answer, attr))
            if item.id not in links:
                item.is_hazard = answer.result_code == "unqualified"
                item.hazard_risk_level_code = (answer.hazard.risk_level_code if answer.hazard else "unassessed") if item.is_hazard else None
                item.hazard_assignee_user_id = None
                item.hazard_deadline = None
                item.hazard_assignee_name_snapshot = None
            item.updated_by = user.user_id
            session.add(item)
            saved_items[key] = item
        event = Event(org_id=row.org_id, cycle_id=row.id, status_code="recorded",
            note=f"登记巡查，现场距离 {distance} 米，允许半径 {point.radius_m} 米。{payload.outside_reason or ''}",
            location_id=location.id, location_name_snapshot=location.location_name,
            latitude=payload.latitude, longitude=payload.longitude,
            point_latitude_snapshot=location.latitude, point_longitude_snapshot=location.longitude,
            distance_m=distance, radius_m_snapshot=point.radius_m,
            actor_user_id=user.user_id, actor_name_snapshot=row.inspector_name_snapshot, created_by=user.user_id)
        session.add(event)
        await session.flush()
        await files.bind(session, payload.photo_ids, user=user, org_id=row.org_id, scene_code=SCENE,
                         business_type_code=CYCLE_BUSINESS, business_id=row.id, business_sub_id=event.id)
        for answer in payload.items:
            item = saved_items[answer.item_key]
            if answer.result_code != "unqualified" or item.id in links:
                continue
            await create_hazard_in_session(session, user, HazardWrite(cycle_item_id=item.id,
                description=answer.issue_description,
                risk_level_code=answer.hazard.risk_level_code if answer.hazard else "unassessed"), inline=True)
        await commit(session)
        return cycle_data(row)


def apply_cycle_action(row, payload, user):
    check_version(row, payload.version_no)
    if payload.action != "void":
        raise AppException("周月巡查记录无需线上复核，请导出后人工核验")
    if row.status_code == "voided":
        raise AppException("该记录已经作废", status_code=409)
    row.status_code = "voided"
    row.version_no += 1
    row.updated_by = user.user_id


async def act_cycle(user, row_id, payload):
    async with get_session_context() as session:
        row = await required(session, Cycle, row_id, user, "patrol_record:delete", lock=True)
        apply_cycle_action(row, payload, user)
        session.add(Event(org_id=row.org_id, cycle_id=row.id, status_code=row.status_code, note=payload.note,
            actor_user_id=user.user_id, actor_name_snapshot=(user.display_name or "未登记姓名")[:128], created_by=user.user_id))
        session.add(row)
        await commit(session)
        return cycle_data(row)


def source_scopes(user, kind):
    model = PatrolRecord if kind == "daily" else Cycle
    conditions = [*scope(model, user, "patrol_record:list"), *scope(model, user, PERM_HAZARD_CREATE)]
    return [record_area_condition("logistics"), *conditions] if kind == "daily" else conditions


async def source_options(user, elevator_id, kind, page, page_size):
    async with get_session_context() as session:
        rows, total = await repo.source_options(session, elevator_id, kind, source_scopes(user, kind), page, page_size)
        return {"list": [{"id": str(item.id), "source_type": kind, "inspection_date": row.inspection_date.isoformat(),
                          "item_name": item.item_name_snapshot,
                          "discoverer_name": (rest[0] if rest else row).inspector_name_snapshot}
                         for item, row, *rest in rows], "total": total}


async def _source(session, payload, user, *, inline=False):
    kind = "daily" if payload.daily_item_id else "weekly"
    if inline:
        # 现场登记仅允许本次由本人创建的来源，无需额外的管理端全表查询权限。
        model = PatrolRecord if kind == "daily" else Cycle
        conditions = [*scope(model, user, "patrol_record:create"), model.created_by == user.user_id]
        if kind == "daily":
            conditions.append(record_area_condition("logistics"))
    else:
        conditions = source_scopes(user, kind)
    found = await repo.source(session, payload, conditions if kind == "daily" else [], conditions if kind != "daily" else [], lock=True)
    if not found:
        raise AppException("来源异常项目不存在、已作废或不在授权范围内", status_code=404)
    return found


async def hazard_elevator_options(user):
    async with get_session_context() as session:
        daily = await devices.report_devices(session, source_scopes(user, "daily"))
        cycles = await repo.report_devices(session, source_scopes(user, "weekly"))
        rows = {row.id: row for row in [*daily, *cycles]}
        return {"list": [{"id": str(row.id), "elevator_name": row.elevator_name}
                         for row in sorted(rows.values(), key=lambda row: (row.elevator_name, row.id))]}


async def create_hazard_in_session(session, user, payload, *, inline=False):
    """只编排登记，不提交事务；现场检查与其隐患由调用方一起提交或回滚。"""
    _, inspection = await _source(session, payload, user, inline=inline)
    if await repo.source_hazard_id(session, payload, inspection.org_id):
        raise AppException("该异常项已有隐患记录，请刷新后查看", status_code=409)
    record = inspection if isinstance(inspection, Cycle) else await repo.get(
        session, PatrolRecord, inspection.record_id, [PatrolRecord.org_id == inspection.org_id])
    if record is None:
        raise AppException("来源巡查记录不存在", status_code=409)
    row = Hazard(org_id=inspection.org_id, elevator_id=inspection.elevator_id,
        elevator_name_snapshot=inspection.elevator_name_snapshot, discovered_on=inspection.inspection_date,
        description=payload.description, risk_level_code=payload.risk_level_code,
        discoverer_user_id=record.inspector_user_id, discoverer_name_snapshot=record.inspector_name_snapshot,
        status_code="recorded", created_by=user.user_id, updated_by=user.user_id)
    session.add(row)
    await session.flush()
    session.add(Source(org_id=row.org_id, hazard_id=row.id, daily_item_id=payload.daily_item_id,
                           cycle_item_id=payload.cycle_item_id, created_by=user.user_id))
    session.add(HazardEvent(org_id=row.org_id, hazard_id=row.id, event_key="created", status_code=row.status_code,
            note=payload.description, actor_user_id=user.user_id, actor_name_snapshot=(user.display_name or "未登记姓名")[:128], created_by=user.user_id))
    return row


async def create_hazard(user, payload):
    async with get_session_context() as session:
        row = await create_hazard_in_session(session, user, payload)
        await commit(session)
        return hazard_data(row)


async def link_hazard(user, row_id, payload):
    async with get_session_context() as session:
        row = await required(session, Hazard, row_id, user, PERM_HAZARD_CREATE, lock=True)
        _, inspection = await _source(session, payload, user)
        if row.elevator_id != inspection.elevator_id or row.org_id != inspection.org_id:
            raise AppException("只能关联同一电梯的隐患")
        if not await repo.source_link(session, row, payload):
            session.add(Source(org_id=row.org_id, hazard_id=row.id, daily_item_id=payload.daily_item_id,
                               cycle_item_id=payload.cycle_item_id, created_by=user.user_id))
            session.add(HazardEvent(org_id=row.org_id, hazard_id=row.id, event_key="linked", status_code=row.status_code,
                note=f"关联 {inspection.inspection_date} 检查发现", actor_user_id=user.user_id,
                actor_name_snapshot=(user.display_name or "未登记姓名")[:128], created_by=user.user_id))
            row.version_no += 1
            row.updated_by = user.user_id
            session.add(row)
        await commit(session)
        return hazard_data(row)


async def list_hazards(user, query):
    from sqlalchemy import false
    from . import inspection_repository as inspections
    from .inspection_service import source_scopes
    conditions = scope(Hazard, user, PERM_HAZARD_LIST)
    daily_scope, cycle_scope = source_scopes(user) if "patrol_record:list" in user.permissions else ([false()], [false()])
    if query.source_record_id or query.inspection_kind:
        conditions.append(inspections.hazard_source_condition(daily_scope, cycle_scope, query.inspection_kind, query.source_record_id))
    for key in ("elevator_id", "risk_level_code", "discoverer_user_id"):
        if (value := getattr(query, key)) is not None:
            conditions.append(getattr(Hazard, key) == value)
    if query.date_from:
        conditions.append(Hazard.discovered_on >= query.date_from)
    if query.date_to:
        conditions.append(Hazard.discovered_on <= query.date_to)
    if query.keyword:
        conditions.append(or_(*(column.contains(query.keyword, autoescape=True) for column in (
            Hazard.description, Hazard.elevator_name_snapshot, Hazard.discoverer_name_snapshot))))
    async with get_session_context() as session:
        rows, total = await repo.page(session, Hazard, conditions, query.page, query.page_size)
        sources = await inspections.hazard_sources(session, [row.id for row in rows], daily_scope, cycle_scope) if rows else []
        by_hazard = {}
        for source in sources:
            by_hazard.setdefault(source["hazard_id"], []).append({
                "inspection_type_code": source["inspection_kind"], "inspection_date": source["inspection_date"].isoformat(),
                "record_id": str(source["record_id"]), "item_name": source["item_name"],
            })
        names = await repo.hazard_inspector_names(session, [row.id for row in rows if not row.discoverer_name_snapshot], daily_scope, cycle_scope)
        return {"list": [{**hazard_data(row), "responsible_name": row.discoverer_name_snapshot or names.get(row.id),
                          "sources": by_hazard.get(row.id, [])} for row in rows], "total": total}


async def hazard_filter_options(user):
    from .inspection_repository import hazard_options
    from .inspection_service import unique_options
    async with get_session_context() as session:
        rows = await hazard_options(session, scope(Hazard, user, PERM_HAZARD_LIST))
    return {"elevators": unique_options(rows)}


async def hazard_detail(user, row_id):
    async with get_session_context() as session:
        row = await required(session, Hazard, row_id, user, PERM_HAZARD_LIST)
        sources = await repo.sources(session, row)
        source_data = []
        from .service import _can_read_patrol_files, BUSINESS_TYPE
        from app.modules.file.service import file_item
        for source in sources:
            found = await repo.source_history(session, source)
            if found is None:
                continue
            item, inspection, record = found
            if record:
                readable = await _can_read_patrol_files(session, user, record.id)
                business, parent_id, kind = BUSINESS_TYPE, record.id, "daily"
            else:
                readable = await _cycle_files(session, user, inspection.id)
                business, parent_id, kind = CYCLE_BUSINESS, inspection.id, inspection.inspection_type_code
            photos = await files.list_for_business(session, business, [parent_id]) if readable else []
            source_data.append({"inspection_type_code": kind, "inspection_date": inspection.inspection_date.isoformat(),
                "item_name": item.item_name_snapshot, "record_id": str(parent_id),
                "photos": [file_item(photo) for photo in photos]})
        from sqlalchemy import false
        from .inspection_service import source_scopes
        daily_scope, cycle_scope = source_scopes(user) if "patrol_record:list" in user.permissions else ([false()], [false()])
        names = await repo.hazard_inspector_names(session, [row.id], daily_scope, cycle_scope) if not row.discoverer_name_snapshot else {}
        return {**hazard_data(row), "responsible_name": row.discoverer_name_snapshot or names.get(row.id), "sources": source_data,
                "events": await timeline(session, row, HazardEvent, HazardEvent.hazard_id, HAZARD_BUSINESS,
                                         event_keys={"created", "linked"})}


async def act_hazard(user, row_id, payload):
    raise AppException("当前仅登记隐患，整改和复查请导出后在线下填写", status_code=410)


async def backfill_hazards(session, user, start, end, *, elevator_id=None, kinds=("daily", "weekly", "monthly"), apply=False):
    """显式维护动作：先预览、再补缺；真实授权，单个事务，不覆盖已有来源或历史结果。"""
    if end < start or end > local_now().date() or not kinds or set(kinds) - {"daily", "weekly", "monthly"}:
        raise AppException("请提供有效的检查日期范围和巡查类型，结束日期不能晚于今天")
    scopes = {kind: source_scopes(user, kind) for kind in kinds}
    result = {"mode": "apply" if apply else "preview", "count": 0, "unassessed": 0,
              "missing_description": 0, "by_type": {kind: 0 for kind in kinds}}
    try:
        if not apply:
            await repo.begin_report(session)
        for kind in kinds:
            cursor = None
            while True:
                rows = await repo.missing_hazard_sources(session, kind, start, end, scopes[kind],
                    elevator_id=elevator_id, after_id=cursor, lock=apply)
                if not rows:
                    break
                for item, inspection, *rest in rows:
                    cursor = item.id
                    source = {"daily_item_id" if kind == "daily" else "cycle_item_id": item.id}
                    # 取得来源锁后再次去重，覆盖预览与执行之间或手工补录的并发变化。
                    if await repo.source_hazard_id(session, HazardSourceWrite(**source), inspection.org_id):
                        continue
                    if kind == "daily":
                        record = rest[0]
                        description = record.remark if record else None
                        risk = "unassessed"
                    else:
                        description = item.issue_description
                        risk = item.hazard_risk_level_code if item.hazard_risk_level_code in RISK_LEVELS else "unassessed"
                    if not description or not description.strip():
                        description = f"{item.item_name_snapshot}：检查结果异常（原记录未填写异常说明）"
                        result["missing_description"] += 1
                    result["count"] += 1
                    result["by_type"][kind] += 1
                    result["unassessed"] += int(risk == "unassessed")
                    if apply:
                        await create_hazard_in_session(session, user, HazardWrite(**source,
                            description=description, risk_level_code=risk))
                        await session.flush()
        if apply:
            await commit(session)
        else:
            await session.rollback()
        return result
    except BaseException:
        await session.rollback()
        raise


async def _cycle_files(session, user, row_id):
    for permission in ("patrol_record:list", "patrol_record:mine", "patrol_record:create"):
        if permission not in user.permissions:
            continue
        conditions = scope(Cycle, user, permission)
        if permission in {"patrol_record:mine", "patrol_record:create"}:
            conditions.append(Cycle.created_by == user.user_id)
        if await repo.get(session, Cycle, row_id, conditions):
            return True
    return False


async def _hazard_files(session, user, row_id):
    for permission in (PERM_HAZARD_LIST,):
        if permission in user.permissions and await repo.get(session, Hazard, row_id, scope(Hazard, user, permission)):
            return True
    return False


register_file_access(CYCLE_BUSINESS, _cycle_files)
register_file_access(HAZARD_BUSINESS, _hazard_files)
# related 范围在当前登记阶段指本人发现或本人登记，不扩大为全部隐患。
register_related_scope(Hazard.__tablename__, lambda model, user: or_(
    model.discoverer_user_id == user.user_id, model.created_by == user.user_id),
    permission_keys=(PERM_HAZARD_LIST,))
