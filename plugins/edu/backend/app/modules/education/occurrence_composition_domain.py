"""单条目单执行日的纯候选编排；无授权查询、来源持久化或授课确认。"""

from dataclasses import dataclass, replace
from datetime import date, datetime
from uuid import UUID

from .occurrence_calendar_domain import CalendarDayRule, CalendarDaySelection, resolve_calendar_day
from .occurrence_identity_domain import EntryOriginMapping, OccurrenceIdentity, resolve_entry_identity
from .occurrence_time_domain import localize_weekly_candidate
from .occurrence_version_domain import (
    EffectiveScheduleVersion, ScheduleVersionScope, SelectedScheduleVersion,
    select_effective_schedule_version,
)
from .weekly_occurrence_domain import (
    WeeklyEntry, WeeklyOccurrenceError, WeeklySlot, expand_weekly_entry,
)


@dataclass(frozen=True)
class VersionedWeeklyEntry:
    """可信拥有者核实的条目所属范围/版本；不是客户端自报的授权。"""

    scope: ScheduleVersionScope
    plan_id: UUID
    version_no: int
    entry: WeeklyEntry


@dataclass(frozen=True)
class CalendarEntryCandidate:
    entry_id: UUID
    version: SelectedScheduleVersion
    calendar: CalendarDaySelection
    identity: OccurrenceIdentity
    teaching_week_no: int
    occupied_slot_ids: tuple[UUID, ...]
    school_timezone: str
    starts_at: datetime
    ends_at: datetime
    planned_teaching_periods: int
    scheduled_teaching_periods: int


def compose_calendar_entry_day(
    *, scope: ScheduleVersionScope, term_start: date, term_end: date,
    occurrence_date: date, versions: tuple[EffectiveScheduleVersion, ...],
    versions_complete: bool, calendar_rules: tuple[CalendarDayRule, ...],
    calendar_complete: bool, source: VersionedWeeklyEntry, slots: tuple[WeeklySlot, ...],
    origin_mapping: EntryOriginMapping | None, school_timezone: str,
    include_cancelled: bool = False,
) -> tuple[CalendarEntryCandidate, ...]:
    """最多一项；空仅表示合法条目未匹配，或取消项在最后被显式过滤。

    调用者负责租户/权限/完整范围、真实批准与条目绑定、作息选择和学校
    时区来源；完整性布尔值不能证明隐藏遗漏。此处不执行旧课表适配、
    调代课/补课或授课确认。教学节数均为计划量，不用于推导授课事实。
    版本看执行日，周次/匹配/身份映射看教学模板日，首次身份另由映射
    指定。无匹配时仍验证来源和执行时间；配置探针永不成为返回课次。
    """
    if type(include_cancelled) is not bool:
        raise WeeklyOccurrenceError("取消展示选项须为布尔值", 422, "invalid_payload")
    version = select_effective_schedule_version(
        scope=scope, term_start=term_start, term_end=term_end,
        business_date=occurrence_date, versions=versions, coverage_complete=versions_complete,
    )
    calendar = resolve_calendar_day(
        scope=scope, term_start=term_start, term_end=term_end, occurrence_date=occurrence_date,
        rules=calendar_rules, coverage_complete=calendar_complete,
    )
    if (not isinstance(source, VersionedWeeklyEntry)
            or not isinstance(source.scope, ScheduleVersionScope)
            or any(not isinstance(value, UUID) for value in (
                source.scope.org_id, source.scope.term_id, source.scope.applicability_id,
                source.plan_id))
            or type(source.version_no) is not int or source.version_no < 1):
        raise WeeklyOccurrenceError("请提供明确的条目范围及所属版本投影", 422, "invalid_payload")
    if source.scope != scope:
        raise WeeklyOccurrenceError("关联数据不存在或不可访问", 404, "reference_unavailable")
    if (source.plan_id, source.version_no) != (version.plan_id, version.version_no):
        raise WeeklyOccurrenceError("条目与执行日生效版本不一致", 409, "source_not_ready")

    def expand(entry):
        return expand_weekly_entry(
            term_start=term_start, term_end=term_end,
            date_from=calendar.teaching_date, date_to=calendar.teaching_date,
            entry=entry, slots=slots,
        )

    matched = expand(source.entry)  # 原始配置必须在规范化探针之前通过校验。
    identity = resolve_entry_identity(
        entry_id=source.entry.entry_id, planned_date=calendar.teaching_date, mapping=origin_mapping,
    )
    probe = matched[0] if matched else expand(replace(
        source.entry, weekday=calendar.teaching_date.isoweekday(), week_pattern_code="every",
    ))[0]
    timed = localize_weekly_candidate(
        candidate=replace(probe, candidate_date=calendar.occurrence_date),
        school_timezone=school_timezone,
    )
    if not matched or (calendar.is_cancelled and not include_cancelled):
        return ()
    return (CalendarEntryCandidate(
        source.entry.entry_id, version, calendar, identity, probe.week_no,
        probe.occupied_slot_ids, timed.school_timezone, timed.starts_at, timed.ends_at,
        probe.teaching_periods, 0 if calendar.is_cancelled else probe.teaching_periods,
    ),)
