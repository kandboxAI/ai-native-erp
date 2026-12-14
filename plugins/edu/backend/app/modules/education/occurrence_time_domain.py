"""单个可信周候选的显式学校时区转换；不解析授权、版本或授课事实。"""

from dataclasses import dataclass
from datetime import date, datetime, time, timezone
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .weekly_occurrence_domain import WeeklyCandidate, WeeklyOccurrenceError


@dataclass(frozen=True)
class TimedWeeklyCandidate:
    candidate: WeeklyCandidate
    school_timezone: str
    starts_at: datetime
    ends_at: datetime


def _not_ready():
    return WeeklyOccurrenceError("学校时区或课次本地时间未就绪，请核对配置及夏令时边界", 409,
                                 "source_not_ready")


def _unique_local_time(day: date, clock: time, zone: ZoneInfo) -> datetime:
    naive = datetime.combine(day, clock).replace(fold=0)
    interpretations = {}
    try:
        for fold in (0, 1):
            local = naive.replace(tzinfo=zone, fold=fold)
            instant = local.astimezone(timezone.utc)
            back = instant.astimezone(zone)
            if back.replace(tzinfo=None, fold=0) == naive:
                interpretations.setdefault(instant, back)
    except (OverflowError, ValueError) as exc:
        raise _not_ready() from exc
    if len(interpretations) != 1:
        raise _not_ready()
    return next(iter(interpretations.values()))


def localize_weekly_candidate(
    *, candidate: WeeklyCandidate, school_timezone: str,
) -> TimedWeeklyCandidate:
    """起止均为候选当日；拒绝跨夜、缺失配置及不唯一的本地时间。

    调用者负责来源授权、学校时区选择及上游完整日期/节次校验。
    结果区间为[starts_at, ends_at)，涉及偏移变化时须按UTC比较。
    """
    if (not isinstance(candidate, WeeklyCandidate)
            or not isinstance(candidate.entry_id, UUID)
            or type(candidate.candidate_date) is not date
            or type(candidate.week_no) is not int or candidate.week_no < 1
            or type(candidate.occupied_slot_ids) is not tuple
            or not candidate.occupied_slot_ids
            or any(not isinstance(item, UUID) for item in candidate.occupied_slot_ids)
            or len(set(candidate.occupied_slot_ids)) != len(candidate.occupied_slot_ids)
            or type(candidate.teaching_periods) is not int
            or candidate.teaching_periods not in (0, len(candidate.occupied_slot_ids))):
        raise WeeklyOccurrenceError("请提供完整的周课次候选投影", 422, "invalid_payload")
    if (type(school_timezone) is not str or not school_timezone
            or school_timezone != school_timezone.strip()
            or any(type(clock) is not time or clock.tzinfo is not None
                   for clock in (candidate.local_start_time, candidate.local_end_time))
            or candidate.local_start_time >= candidate.local_end_time):
        raise _not_ready()
    try:
        zone = ZoneInfo(school_timezone)
    except (ZoneInfoNotFoundError, ValueError, OSError) as exc:
        raise _not_ready() from exc
    start = _unique_local_time(candidate.candidate_date, candidate.local_start_time, zone)
    end = _unique_local_time(candidate.candidate_date, candidate.local_end_time, zone)
    if start.astimezone(timezone.utc) >= end.astimezone(timezone.utc):
        raise _not_ready()
    return TimedWeeklyCandidate(candidate, school_timezone, start, end)
