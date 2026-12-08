"""完整记录本取数。保存后的有效检查计入结果，历史未完成及作废记录单独说明。"""
from datetime import date, timedelta

from app.core.exceptions import AppException
from app.framework.datetime_local import local_now
from app.framework.db.session import get_session_context

from . import elevator_repository as daily_repo, elevator_cycle_repository as repo
from .elevator_cycle_models import PatrolElevatorCycle as Cycle, PatrolElevatorHazard as Hazard
from .elevator_cycle_spec import PERM_HAZARD_LIST, VALID_CYCLE_STATUSES
from .elevator_cycle_service import scope
from .elevator_service import _export_scope
from .elevator_spec import PERM_EXPORT


async def export_safety_month(user, payload):
    from .elevator_excel import build_safety_workbook

    start = date.fromisoformat(f"{payload.month}-01")
    end = (start.replace(day=28) + timedelta(days=4)).replace(day=1)
    cutoff = local_now()
    cycle_scope = [*scope(Cycle, user, "patrol_record:list"), *scope(Cycle, user, PERM_EXPORT)]
    hazard_scope = [*scope(Hazard, user, PERM_HAZARD_LIST), *scope(Hazard, user, PERM_EXPORT)]
    async with get_session_context() as session:
        await repo.begin_report(session)
        days = await daily_repo.report_days(session, payload.elevator_id, start, end, _export_scope(user))
        cycles = await repo.report_cycles(session, payload.elevator_id, start, end, cycle_scope)
        identities = [row for row, _ in days] + [row for row in cycles if row.status_code in VALID_CYCLE_STATUSES]
        identity = max(identities, key=lambda row: row.inspection_date) if identities else None
        if identity is None:
            old_day = await daily_repo.report_identity(session, payload.elevator_id, _export_scope(user))
            old_cycle = await repo.latest_identity(session, payload.elevator_id, cycle_scope)
            candidates = ([old_day[0]] if old_day else []) + ([old_cycle] if old_cycle else [])
            identity = max(candidates, key=lambda row: row.inspection_date) if candidates else None
        if identity is None:
            raise AppException("没有可导出的电梯检查记录", status_code=404)
        day_items = await daily_repo.items_by_daily(session, [row for row, _ in days])
        valid_cycles = [row for row in cycles if row.status_code in VALID_CYCLE_STATUSES]
        cycle_items = {row.id: await repo.items(session, row) for row in valid_cycles}
        daily_links, cycle_links = await repo.report_sources(session, payload.elevator_id, _export_scope(user), cycle_scope)
        visible_hazard_ids = {link.hazard_id for link, _ in [*daily_links, *cycle_links]}
        # 未能读取全部隐患时拒绝导出，避免把受限记录误呈现为无隐患。
        hazards = await repo.report_hazards(session, payload.elevator_id, hazard_scope)
        readable_ids = {row.id for row in hazards}
        if visible_hazard_ids - readable_ids:
            raise AppException("部分检查关联的隐患不在当前导出范围内，请调整授权后再导出完整记录本", status_code=403)
        current_sources = {row.id for row, _ in days} | {row.id for row in valid_cycles}
        linked_now = {link.hazard_id for link, parent_id in [*daily_links, *cycle_links] if parent_id in current_sources}
        hazards = [row for row in hazards if row.id in visible_hazard_ids and row.discovered_on < end
                   and (row.discovered_on >= start or row.id in linked_now)]
        responsible_names = await repo.hazard_inspector_names(session,
            [row.id for row in hazards if not row.discoverer_name_snapshot], _export_scope(user), cycle_scope)
        hazard_events = {}  # 线上不判断整改或复查结论，完整模板相关栏位留空。
    return build_safety_workbook(start, end - timedelta(days=1), identity, days, day_items,
                                 cycles, cycle_items, hazards, daily_links, cycle_links, hazard_events, cutoff,
                                 responsible_names=responsible_names)
