"""可信完整投影集合的窗口消费者；不加载来源、不授予权限或确认授课。"""

from dataclasses import dataclass
from datetime import date, datetime, timezone
from uuid import UUID

from .occurrence_calendar_domain import CalendarDaySelection, resolve_calendar_day
from .occurrence_change_service import DispatchedEntryCandidate
from .occurrence_composition_domain import CalendarEntryCandidate
from .occurrence_identity_domain import OccurrenceIdentity
from .occurrence_move_domain import MovedEntryCandidate
from .occurrence_self_study_domain import SelfStudyEntryCandidate
from .occurrence_substitution_service import OccurrenceTeacherRoster, SubstitutedEntryCandidate, TeacherDuty
from .occurrence_time_domain import localize_weekly_candidate
from .occurrence_version_domain import ScheduleVersionScope, SelectedScheduleVersion
from .weekly_occurrence_domain import WeeklyCandidate, WeeklyOccurrenceError


@dataclass(frozen=True)
class CompleteOccurrenceWindow:
    """完整性包括窗外迁入和全部变更；必须由可信拥有者核实。"""

    scope: ScheduleVersionScope
    date_from: date
    date_to: date
    items: tuple[DispatchedEntryCandidate, ...]
    coverage_complete: bool


@dataclass(frozen=True)
class WindowedEntryCandidate:
    source: DispatchedEntryCandidate
    occurrence_key: str
    occurrence_date: date
    starts_at: datetime
    ends_at: datetime
    occupied_slot_ids: tuple[UUID, ...]
    duties: tuple[TeacherDuty, ...]
    scheduled_teaching_periods: int
    occurrence_kind: str
    is_cancelled: bool


def _invalid():
    return WeeklyOccurrenceError("请提供明确窗口及完整课次投影集合", 422, "invalid_payload")


def _not_ready():
    return WeeklyOccurrenceError("窗口课次来源未就绪，请核对完整性和投影绑定", 409,
                                 "source_not_ready")


def _scope(value):
    return isinstance(value, ScheduleVersionScope) and all(isinstance(v, UUID) for v in (
        value.org_id, value.term_id, value.applicability_id))


def _duties(value):
    return (isinstance(value, tuple) and all(
        isinstance(d, TeacherDuty) and isinstance(d.teacher_id, UUID)
        and type(d.role) is str and d.role in {"lead", "assistant"} for d in value)
        and len(set(value)) == len(value))


def _time_row(value, day, week_no, periods, entry_id):
    if (type(value.starts_at) is not datetime or type(value.ends_at) is not datetime
            or value.starts_at.tzinfo is None or value.ends_at.tzinfo is None
            or not isinstance(value.occupied_slot_ids, tuple) or not value.occupied_slot_ids
            or any(not isinstance(v, UUID) for v in value.occupied_slot_ids)
            or len(set(value.occupied_slot_ids)) != len(value.occupied_slot_ids)):
        raise _invalid()
    # 复用显式时区/DST检查；不能让非本校时区或错误执行日的时间混入结果。
    timed = localize_weekly_candidate(candidate=WeeklyCandidate(
        entry_id, day, week_no, value.occupied_slot_ids,
        value.starts_at.time(), value.ends_at.time(), periods),
        school_timezone=value.school_timezone)
    for actual, expected in ((value.starts_at, timed.starts_at), (value.ends_at, timed.ends_at)):
        if (getattr(actual.tzinfo, "key", None) != value.school_timezone
                or actual.date() != day or actual.fold != expected.fold
                or actual.astimezone(timezone.utc) != expected.astimezone(timezone.utc)):
            raise _not_ready()


def _row(item, scope, term_start, term_end):
    if (not isinstance(item, DispatchedEntryCandidate)
            or not isinstance(item.source, OccurrenceTeacherRoster)
            or not _scope(item.source.scope) or not _duties(item.source.duties)
            or not _duties(item.duties)
            or any(not isinstance(v, UUID) for v in (item.source.offering_id, item.source.course_id))
            or not isinstance(item.source.source, CalendarEntryCandidate)
            or type(item.occurrence_kind) is not str
            or type(item.scheduled_teaching_periods) is not int):
        raise _invalid()
    if item.source.scope != scope:
        raise WeeklyOccurrenceError("关联数据不存在或不可访问", 404, "reference_unavailable")
    original = item.source.source
    if (not isinstance(original.calendar, CalendarDaySelection)
            or type(original.calendar.is_cancelled) is not bool
            or not isinstance(original.entry_id, UUID)
            or not isinstance(original.version, SelectedScheduleVersion)
            or not isinstance(original.version.plan_id, UUID)
            or type(original.version.version_no) is not int or original.version.version_no < 1
            or not isinstance(original.identity, OccurrenceIdentity)
            or type(original.identity.occurrence_key) is not str
            or original.identity.related_occurrence_key is not None
            or type(original.teaching_week_no) is not int or original.teaching_week_no < 1
            or type(original.planned_teaching_periods) is not int
            or type(original.scheduled_teaching_periods) is not int):
        raise _invalid()
    key = original.identity.occurrence_key
    try:
        prefix, origin_id, origin_day = key.split(":")
        canonical = f"entry:{UUID(origin_id)}:{date.fromisoformat(origin_day).isoformat()}"
    except (ValueError, TypeError):
        raise _invalid() from None
    if prefix != "entry" or canonical != key:
        raise _invalid()
    resolve_calendar_day(scope=scope, term_start=term_start, term_end=term_end,
                         occurrence_date=original.calendar.occurrence_date,
                         rules=(), coverage_complete=True)
    _time_row(original, original.calendar.occurrence_date, original.teaching_week_no,
              original.planned_teaching_periods, original.entry_id)
    if (original.planned_teaching_periods not in (0, len(original.occupied_slot_ids))
            or original.scheduled_teaching_periods != (
                0 if original.calendar.is_cancelled else original.planned_teaching_periods)
            or original.planned_teaching_periods > 0 and not item.source.duties):
        raise _not_ready()
    p = item.projection
    kind = item.occurrence_kind
    effective = original
    day = original.calendar.occurrence_date
    cancelled = original.calendar.is_cancelled
    expected_duties = item.source.duties
    expected_periods = original.scheduled_teaching_periods
    if kind in {"regular", "cancelled"}:
        if p != original or kind != ("cancelled" if cancelled else "regular"):
            raise _not_ready()
        if cancelled:
            expected_duties = ()
    else:
        if cancelled:
            raise _not_ready()
        if kind == "moved" and isinstance(p, MovedEntryCandidate):
            if (p.source != original or not isinstance(p.target_calendar, CalendarDaySelection)
                    or p.target_calendar.is_cancelled is not False
                    or p.school_timezone != original.school_timezone
                    or type(p.scheduled_teaching_periods) is not int
                    or p.scheduled_teaching_periods != expected_periods
                    or not isinstance(p.occupied_slot_ids, tuple)
                    or len(p.occupied_slot_ids) != len(original.occupied_slot_ids)):
                raise _not_ready()
            effective = p
            day = p.target_calendar.occurrence_date
            resolve_calendar_day(scope=scope, term_start=term_start, term_end=term_end,
                                 occurrence_date=day, rules=(), coverage_complete=True)
            _time_row(p, day, original.teaching_week_no, expected_periods, original.entry_id)
        elif kind == "substituted" and isinstance(p, SubstitutedEntryCandidate):
            if p.source != item.source or not _duties(p.duties):
                raise _not_ready()
            expected_duties = p.duties
        elif kind == "self_study" and isinstance(p, SelfStudyEntryCandidate):
            if p.source != item.source or original.planned_teaching_periods == 0:
                raise _not_ready()
            expected_duties, expected_periods = (), 0
        else:
            raise _invalid()
        if not isinstance(p.change_id, UUID):
            raise _invalid()
    if item.duties != expected_duties or item.scheduled_teaching_periods != expected_periods:
        raise _not_ready()
    return WindowedEntryCandidate(item, key, day, effective.starts_at, effective.ends_at,
                                  effective.occupied_slot_ids, item.duties,
                                  item.scheduled_teaching_periods, kind, cancelled)


def select_occurrence_window(
    *, scope: ScheduleVersionScope, term_start: date, term_end: date,
    date_from: date, date_to: date, collection: CompleteOccurrenceWindow,
    teacher_id: UUID | None = None, include_cancelled: bool = False,
) -> tuple[WindowedEntryCandidate, ...]:
    """先验证全集/同键唯一，再按最终执行日及有效职责过滤，返回确定排序。

    拥有者负责真实租户/授权、完整普通及所有变更/迁入来源、真实内核输出。
    此处结构校验不能重新证明批准、名单真实性、任用/资源许可或隐藏遗漏；
    coverage_complete不是授权证据。取消默认隐藏，自习不匹配原教师。
    """
    if (not _scope(scope) or not isinstance(collection, CompleteOccurrenceWindow)
            or not _scope(collection.scope) or not isinstance(collection.items, tuple)
            or type(collection.coverage_complete) is not bool
            or type(include_cancelled) is not bool
            or teacher_id is not None and not isinstance(teacher_id, UUID)
            or any(type(v) is not date for v in (
                term_start, term_end, date_from, date_to, collection.date_from, collection.date_to))):
        raise _invalid()
    if not term_start <= date_from <= date_to <= term_end or (date_to - date_from).days > 120:
        raise WeeklyOccurrenceError("日期窗须在学期内、顺序正确且不超过121天", 400,
                                     "invalid_date_window")
    if collection.scope != scope:
        raise WeeklyOccurrenceError("关联数据不存在或不可访问", 404, "reference_unavailable")
    if (not collection.coverage_complete
            or (collection.date_from, collection.date_to) != (date_from, date_to)):
        raise _not_ready()
    rows = tuple(_row(item, scope, term_start, term_end) for item in collection.items)
    if len({r.occurrence_key for r in rows}) != len(rows):
        raise WeeklyOccurrenceError("同一窗口来源中存在重复课次键", 409, "overlap")
    return tuple(sorted((r for r in rows if date_from <= r.occurrence_date <= date_to
                         and (include_cancelled or not r.is_cancelled)
                         and (teacher_id is None or any(d.teacher_id == teacher_id for d in r.duties))),
                        key=lambda r: (r.starts_at.astimezone(timezone.utc), r.occurrence_key)))
