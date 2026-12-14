"""可信周条目的纯日期候选展开；调用者另负责授权、版本、校历和时区。

返回本地钟表时间，不是带时区的可执行课次，也不是授课事实。
"""

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from uuid import UUID

from app.core.exceptions import AppException


class WeeklyOccurrenceError(AppException):
    def __init__(self, message: str, status_code: int, reason_key: str):
        super().__init__(message, status_code)
        self.reason_key = reason_key


@dataclass(frozen=True)
class WeeklyEntry:
    entry_id: UUID
    weekday: int
    week_pattern_code: str
    start_slot_id: UUID
    consecutive_periods: int


@dataclass(frozen=True)
class WeeklySlot:
    slot_id: UUID
    sort_no: int
    start_time: time | None
    end_time: time | None
    is_schedulable: bool
    is_teaching: bool


@dataclass(frozen=True)
class WeeklyCandidate:
    entry_id: UUID
    candidate_date: date
    week_no: int
    occupied_slot_ids: tuple[UUID, ...]
    local_start_time: time
    local_end_time: time
    teaching_periods: int


def _not_ready():
    return WeeklyOccurrenceError("周课表或节次配置未就绪，请核对周规则和完整连排时间", 409,
                                 "source_not_ready")


def expand_weekly_entry(
    *, term_start: date, term_end: date, date_from: date, date_to: date,
    entry: WeeklyEntry, slots: tuple[WeeklySlot, ...],
) -> tuple[WeeklyCandidate, ...]:
    """闭区间最多121日；先完整验证配置，再返回单条目的候选（可能为空）。

    slots为调用者选定的同一作息完整投影；此处不查询或推断组织/版本。
    空结果只表示合法配置在合法窗口没有匹配日期。
    """
    if any(type(value) is not date for value in (term_start, term_end, date_from, date_to)):
        raise WeeklyOccurrenceError("请提供显式日期，不能使用时间点或空值", 422, "invalid_payload")
    if not (term_start <= date_from <= date_to <= term_end) or (date_to - date_from).days > 120:
        raise WeeklyOccurrenceError("日期窗须在学期内、顺序正确且不超过121天", 400,
                                     "invalid_date_window")
    if (not isinstance(entry, WeeklyEntry) or not isinstance(entry.entry_id, UUID)
            or not isinstance(entry.start_slot_id, UUID) or not isinstance(slots, tuple)
            or any(not isinstance(slot, WeeklySlot) for slot in slots)):
        raise WeeklyOccurrenceError("请提供条目和完整节次投影及内部UUID", 422, "invalid_payload")
    if (type(entry.weekday) is not int or not 1 <= entry.weekday <= 7
            or type(entry.consecutive_periods) is not int or entry.consecutive_periods < 1
            or entry.week_pattern_code not in ("every", "odd", "even")):
        raise _not_ready()
    seen = set()
    for slot in slots:
        if (not isinstance(slot.slot_id, UUID) or slot.slot_id in seen
                or type(slot.sort_no) is not int
                or type(slot.is_schedulable) is not bool or type(slot.is_teaching) is not bool
                or type(slot.start_time) is not time or type(slot.end_time) is not time
                or slot.start_time.tzinfo is not None or slot.end_time.tzinfo is not None
                or slot.start_time >= slot.end_time):
            raise _not_ready()
        seen.add(slot.slot_id)
    ordered = sorted((slot for slot in slots if slot.is_schedulable),
                     key=lambda slot: (slot.start_time, slot.sort_no))
    start = next((i for i, slot in enumerate(ordered) if slot.slot_id == entry.start_slot_id), None)
    if start is None:
        raise _not_ready()
    selected = ordered[start:start + entry.consecutive_periods]
    if (len(selected) != entry.consecutive_periods
            or any(slot.is_teaching != selected[0].is_teaching for slot in selected)):
        raise _not_ready()
    for left, right in zip(selected, selected[1:]):
        left_start, left_end, right_start, right_end = (
            datetime.combine(date.min, value)
            for value in (left.start_time, left.end_time, right.start_time, right.end_time)
        )
        if right_start < left_end or right_start - left_end > max(
                left_end - left_start, right_end - right_start):
            raise _not_ready()
    occupied = tuple(slot.slot_id for slot in selected)
    items = []
    # Use a bounded offset instead of incrementing date.max after the final day.
    for offset in range((date_to - date_from).days + 1):
        day = date_from + timedelta(days=offset)
        week_no = (day - term_start).days // 7 + 1
        if day.isoweekday() != entry.weekday:
            continue
        if entry.week_pattern_code == "odd" and week_no % 2 != 1:
            continue
        if entry.week_pattern_code == "even" and week_no % 2 != 0:
            continue
        items.append(WeeklyCandidate(entry.entry_id, day, week_no, occupied,
                                     selected[0].start_time, selected[-1].end_time,
                                     len(selected) if selected[0].is_teaching else 0))
    return tuple(items)
