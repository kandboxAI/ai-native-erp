"""单个可信日历候选的批准迁移投影；无查询、审批或授课事实写入。"""

from dataclasses import dataclass
from datetime import date, datetime
from uuid import UUID

from .occurrence_calendar_domain import CalendarDayRule, CalendarDaySelection, resolve_calendar_day
from .occurrence_composition_domain import CalendarEntryCandidate
from .occurrence_identity_domain import OccurrenceIdentity
from .occurrence_time_domain import localize_weekly_candidate
from .occurrence_version_domain import ScheduleVersionScope, SelectedScheduleVersion
from .weekly_occurrence_domain import WeeklyEntry, WeeklyOccurrenceError, WeeklySlot, expand_weekly_entry


@dataclass(frozen=True)
class ApprovedOccurrenceMove:
    """拥有者核实批准的单侧绑定；类型名称不证明真实批准或授权。"""

    scope: ScheduleVersionScope
    change_id: UUID
    entry_id: UUID
    version: SelectedScheduleVersion
    identity: OccurrenceIdentity
    original_date: date
    target_date: date
    target_start_slot_id: UUID
    reason: str


@dataclass(frozen=True)
class MovedEntryCandidate:
    source: CalendarEntryCandidate
    change_id: UUID
    target_calendar: CalendarDaySelection
    occupied_slot_ids: tuple[UUID, ...]
    school_timezone: str
    starts_at: datetime
    ends_at: datetime
    scheduled_teaching_periods: int


def _invalid():
    return WeeklyOccurrenceError("请提供明确的原课候选及调课绑定投影", 422, "invalid_payload")


def _not_ready():
    return WeeklyOccurrenceError("调课来源未就绪，请核对唯一批准绑定、校历及教学量", 409,
                                 "source_not_ready")


def project_approved_move(
    *, scope: ScheduleVersionScope, term_start: date, term_end: date,
    source: CalendarEntryCandidate, moves: tuple[ApprovedOccurrenceMove, ...],
    moves_complete: bool, target_slots: tuple[WeeklySlot, ...],
    target_calendar_rules: tuple[CalendarDayRule, ...], target_calendar_complete: bool,
    school_timezone: str,
) -> MovedEntryCandidate:
    """一入一出，保留source身份/版本；不另产可计量的迁出行。

    source必须是同范围D3a-06真实输出，不接受迁移结果继续串链；调用者负责
    租户、授权、原候选范围、真实批准、完整性及目标作息/资源的适用性。
    本函数不能检测虚假声明或隐藏来源，不完成范围查询/冲突许可。
    目标只使用批准的执行日/节次，校历模板不再展开周条目；原或目标取消
    均拒绝，不能用调课隐式复活。输出教学量仍是计划，不代表实际已授课。
    """
    if (not isinstance(source, CalendarEntryCandidate)
            or not isinstance(source.calendar, CalendarDaySelection)
            or not isinstance(source.version, SelectedScheduleVersion)
            or not isinstance(source.identity, OccurrenceIdentity)
            or not isinstance(source.entry_id, UUID)
            or not isinstance(source.occupied_slot_ids, tuple) or not source.occupied_slot_ids
            or any(not isinstance(slot, UUID) for slot in source.occupied_slot_ids)
            or len(set(source.occupied_slot_ids)) != len(source.occupied_slot_ids)
            or type(source.planned_teaching_periods) is not int
            or type(source.scheduled_teaching_periods) is not int
            or type(source.calendar.is_cancelled) is not bool
            or not isinstance(moves, tuple) or type(moves_complete) is not bool):
        raise _invalid()
    # 同时验证显式范围、学期边界及原执行日；不重新解释原校历选择。
    resolve_calendar_day(scope=scope, term_start=term_start, term_end=term_end,
                         occurrence_date=source.calendar.occurrence_date,
                         rules=(), coverage_complete=True)
    if not moves_complete or not moves:
        raise _not_ready()
    for move in moves:
        if (not isinstance(move, ApprovedOccurrenceMove)
                or not isinstance(move.scope, ScheduleVersionScope)
                or any(not isinstance(value, UUID) for value in (
                    move.scope.org_id, move.scope.term_id, move.scope.applicability_id,
                    move.change_id, move.entry_id, move.target_start_slot_id))
                or not isinstance(move.version, SelectedScheduleVersion)
                or not isinstance(move.version.plan_id, UUID)
                or type(move.version.version_no) is not int or move.version.version_no < 1
                or not isinstance(move.identity, OccurrenceIdentity)
                or type(move.identity.occurrence_key) is not str
                or type(move.original_date) is not date or type(move.target_date) is not date
                or type(move.reason) is not str):
            raise _invalid()
        if move.scope != scope:
            raise WeeklyOccurrenceError("关联数据不存在或不可访问", 404, "reference_unavailable")
        if (not move.reason.strip() or move.entry_id != source.entry_id
                or move.version != source.version or move.identity != source.identity
                or move.original_date != source.calendar.occurrence_date):
            raise _not_ready()
    if len(moves) != 1:
        raise WeeklyOccurrenceError("同一课次存在多个调课来源", 409, "overlap")
    move = moves[0]
    target_calendar = resolve_calendar_day(
        scope=scope, term_start=term_start, term_end=term_end,
        occurrence_date=move.target_date, rules=target_calendar_rules,
        coverage_complete=target_calendar_complete,
    )
    if (source.calendar.is_cancelled or target_calendar.is_cancelled
            or source.planned_teaching_periods not in (0, len(source.occupied_slot_ids))
            or source.scheduled_teaching_periods != source.planned_teaching_periods
            or source.school_timezone != school_timezone):
        raise _not_ready()
    candidate, = expand_weekly_entry(
        term_start=term_start, term_end=term_end, date_from=move.target_date, date_to=move.target_date,
        entry=WeeklyEntry(source.entry_id, move.target_date.isoweekday(), "every",
                          move.target_start_slot_id, len(source.occupied_slot_ids)), slots=target_slots,
    )
    timed = localize_weekly_candidate(candidate=candidate, school_timezone=school_timezone)
    if candidate.teaching_periods != source.planned_teaching_periods:
        raise _not_ready()
    if (move.target_date == source.calendar.occurrence_date
            and candidate.occupied_slot_ids == source.occupied_slot_ids
            and timed.starts_at == source.starts_at and timed.ends_at == source.ends_at):
        raise _not_ready()
    return MovedEntryCandidate(source, move.change_id, target_calendar, candidate.occupied_slot_ids,
                               timed.school_timezone, timed.starts_at, timed.ends_at,
                               candidate.teaching_periods)
