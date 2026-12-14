"""考务日期课表契约；默认与日历一致，保留显式旧来源适配。"""

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .schedule_occurrence_service import query_actual_occurrences, require_approved_class_schedule
from .schedule_release_service import legacy_notice
from .schedule_snapshot_service import ScheduleSnapshotError, _authorize


async def read_formal_exam_calendar(session, *, current_user, org_id, day, view, resource_id, cache):
    """与日历页面共享唯一日期读取；缓存限于当前排考事务，不跨用户/租户。"""
    from .timetable_service import timetable_service
    await _authorize(current_user, org_id, ('education:exam-schedule:manage', 'education:schedule:view'))
    key = (day, view, str(resource_id))
    if key not in cache.setdefault('days', {}):
        payload = await timetable_service.published_daily_timetable(day, view, str(resource_id),
            current_user, requested_org_id=org_id, session=session,
            calendar_cache=cache.setdefault('projection', {'date_from':day, 'date_to':day}))
        if not payload.get('available') or not payload.get('plan'):
            raise ScheduleSnapshotError(f'{day}没有正式课表，请先发布覆盖该日期的课表再排考',
                409, 'exam_schedule_plan_missing')
        cache['days'][key] = payload
    return cache['days'][key]


async def require_formal_exam_window(session, *, current_user, org_id, term_id, date_from, date_to, class_ids, cache):
    if date_to < date_from or (date_to-date_from).days > 120:
        raise ScheduleSnapshotError('请选择不超过121天的排考日期范围',422,'exam_schedule_window_invalid')
    cache['projection'] = {'date_from':date_from, 'date_to':date_to}
    day = date_from
    while day <= date_to:
        for class_id in sorted(set(class_ids),key=str):
            payload=await read_formal_exam_calendar(session,current_user=current_user,org_id=org_id,day=day,
                view='class',resource_id=class_id,cache=cache)
            if str(payload['plan'].get('term_id'))!=str(term_id):
                raise ScheduleSnapshotError(f'{day}不在本次考试学期的正式课表范围，请核对考试日期',409,'exam_schedule_term_mismatch')
        day += timedelta(days=1)


async def check_formal_exam_candidate(session, *, current_user, org_id, term_id, exam_date, slots,
        class_id, teacher_ids, room_id, cache):
    """按真实日历课程比较完整钟表区间，停课/调出不占用；不伪造旧课表审批。"""
    from datetime import time
    zone = ZoneInfo('Asia/Shanghai')
    candidate = tuple((datetime.combine(exam_date,s.start_time,zone),
                       datetime.combine(exam_date,s.end_time,zone)) for s in slots)
    resources = [('class',class_id,'class_busy')]
    resources.extend(('teacher',teacher,'teacher_busy') for teacher in sorted(set(teacher_ids),key=str))
    if room_id is not None:resources.append(('room',room_id,'room_busy'))
    for view,resource_id,reason in resources:
        payload = await read_formal_exam_calendar(session,current_user=current_user,org_id=org_id,
            day=exam_date,view=view,resource_id=resource_id,cache=cache)
        if str(payload['plan'].get('term_id'))!=str(term_id):
            raise ScheduleSnapshotError(f'{exam_date}不在本次考试学期的正式课表范围，请核对考试日期',409,'exam_schedule_term_mismatch')
        for lesson in payload['lessons']:
            if lesson.get('occurrence_code') in {'cancelled','moved_out'}:continue
            try:
                if lesson.get('starts_at') and lesson.get('ends_at'):
                    start=datetime.fromisoformat(lesson['starts_at']).astimezone(zone)
                    end=datetime.fromisoformat(lesson['ends_at']).astimezone(zone)
                else:
                    start=datetime.combine(exam_date,time.fromisoformat(lesson['start_time']),zone)
                    end=datetime.combine(exam_date,time.fromisoformat(lesson['end_time']),zone)
                if start>=end:raise ValueError()
            except (KeyError,TypeError,ValueError):
                raise ScheduleSnapshotError(f'{exam_date}的课程时间不完整，请先维护课表节次后再排考',
                    409,'exam_schedule_time_incomplete') from None
            if any(a < end and start < b for a,b in candidate):
                return ExamScheduleConflictReport((reason,))
    return ExamScheduleConflictReport(())


@dataclass(frozen=True)
class ExamScheduleResource:
    """已批准计划占用，不代表实际授课/出勤；不包含人员档案或来源正文。"""

    occurrence_key: str
    execution_date: date
    starts_at: datetime
    ends_at: datetime
    class_id: UUID
    teacher_ids: frozenset[UUID]
    room_id: UUID | None


@dataclass(frozen=True)
class ExamScheduleResourceWindow:
    """明确标记仅含受管课次；空资源不证明全组织无课，不可直接准许排考。"""

    date_from: date
    date_to: date
    resources: tuple[ExamScheduleResource, ...]
    coverage_key: str = field(default='managed_only', init=False)


async def read_exam_schedule_resources(session, *, current_user, org_id, date_from, date_to):
    """只消费完整组织范围的真实批准课次，旧来源或拥有者错误明确外传。

    调用者保有事务；一次最多121日，与公开课次查询相同。没有学期/班级
    过滤，因为同组织其它学期/班级也可能占用教师与场地。后续新排考入口
    必须先证明旧来源覆盖，再同时替换预占用与最终校验。严格旧源检查
    拒绝截断和日期空隙；它不证明所有班级已发布，无提示仍只返回
    managed_only窗口，不能直接作为排考空闲许可。
    """
    await _authorize(current_user, org_id, ('education:exam-schedule:manage',))
    occurrences = await query_actual_occurrences(session, current_user=current_user,
        org_id=org_id, date_from=date_from, date_to=date_to)
    hint = await legacy_notice(session, current_user, org_id, date_from, date_to,
                               require_complete=True)
    if hint:
        raise ScheduleSnapshotError('所选日期包含未纳入实际课次的旧课表，暂不能使用实际课次排考；请先核对发布范围',
            409, 'exam_schedule_source_incomplete')
    resources = tuple(ExamScheduleResource(row.occurrence_key, row.execution_date,
        row.starts_at, row.ends_at, row.class_id,
        frozenset(teacher_id for teacher_id, _ in row.duties), row.room_id)
        for row in occurrences)
    return ExamScheduleResourceWindow(date_from, date_to, resources)


@dataclass(frozen=True)
class ExamScheduleConflictReport:
    """仅报告受管来源的冲突；无冲突不代表可保存或已检查考生/其它考试。"""

    conflicts: tuple[str, ...]
    coverage_key: str = field(default='managed_only', init=False)


async def require_approved_exam_window(session, *, current_user, org_id, term_id,
        date_from, date_to, class_ids, school_timezone):
    """自动写入前验证完整候选窗；缺覆盖/旧来源错误不能当作候选冲突吞掉。"""
    # 先走真实公开读取的权限、日期限额及严格旧源检查，再逐班逐日核对覆盖。
    await read_exam_schedule_resources(session, current_user=current_user, org_id=org_id,
        date_from=date_from, date_to=date_to)
    day = date_from
    while day <= date_to:
        if day.isoweekday() <= 5:
            for class_id in sorted(set(class_ids), key=str):
                await require_approved_class_schedule(session, current_user=current_user,
                    org_id=org_id, term_id=term_id, class_id=class_id,
                    execution_date=day, school_timezone=school_timezone)
        day += timedelta(days=1)


async def check_approved_exam_candidate(session, *, current_user, org_id, term_id,
        exam_date, school_timezone, slots, class_id, teacher_ids, room_id):
    """显式排考候选入口：先验证班级批准覆盖，再查全组织已发布来源。

    不把managed_only零冲突本身当成覆盖证明；调用者另查持久考试。
    """
    from .weekly_occurrence_domain import WeeklyCandidate
    from .occurrence_time_domain import localize_weekly_candidate

    await _authorize(current_user, org_id, ('education:exam-schedule:manage',))
    await require_approved_class_schedule(session, current_user=current_user, org_id=org_id,
        term_id=term_id, class_id=class_id, execution_date=exam_date,
        school_timezone=school_timezone)
    intervals = []
    for slot in slots:
        timed = localize_weekly_candidate(candidate=WeeklyCandidate(slot.id, exam_date, 1,
            (slot.id,), slot.start_time, slot.end_time, int(slot.is_teaching)),
            school_timezone=school_timezone)
        intervals.append((timed.starts_at, timed.ends_at))
    return await check_exam_schedule_conflicts(session, current_user=current_user, org_id=org_id,
        exam_date=exam_date, school_timezone=school_timezone, intervals=tuple(intervals),
        class_id=class_id, teacher_ids=frozenset(teacher_ids), room_id=room_id)


async def check_exam_schedule_conflicts(session, *, current_user, org_id,
        exam_date: date, school_timezone: str, intervals: tuple[tuple[datetime, datetime], ...],
        class_id: UUID, teacher_ids: frozenset[UUID], room_id: UUID | None):
    """读取真实批准来源后检查一个候选，不写入、不授予排考许可。

    intervals由消费者的完整有效节次产生，必须显式带时区、同学校日且有序
    不重叠。逐段比较保留考试内部休息；批准课次整体包络沿拥有者契约。
    时刻统一到UTC，不能直接比较同ZoneInfo的夏令时重复墙钟。
    """
    def invalid():
        return ScheduleSnapshotError('考试候选时间或学校时区无效，请核对完整节次及日期',
            422, 'exam_schedule_candidate_invalid')

    try:
        if not isinstance(school_timezone, str) or not school_timezone:
            raise invalid()
        zone = ZoneInfo(school_timezone)
    except (ZoneInfoNotFoundError, ValueError):
        raise invalid() from None
    if type(exam_date) is not date or not intervals:
        raise invalid()
    normalized = []
    for start, end in intervals:
        if (not isinstance(start, datetime) or not isinstance(end, datetime)
                or start.utcoffset() is None or end.utcoffset() is None):
            raise invalid()
        a, b = start.astimezone(timezone.utc), end.astimezone(timezone.utc)
        if (a >= b or start.astimezone(zone).date() != exam_date
                or end.astimezone(zone).date() != exam_date
                or (normalized and a < normalized[-1][1])):
            raise invalid()
        normalized.append((a, b))
    window = await read_exam_schedule_resources(session, current_user=current_user,
        org_id=org_id, date_from=exam_date, date_to=exam_date)
    reasons = set()
    for resource in window.resources:
        start = resource.starts_at.astimezone(timezone.utc)
        end = resource.ends_at.astimezone(timezone.utc)
        if not any(a < end and start < b for a, b in normalized):
            continue
        if resource.class_id == class_id:
            reasons.add('class_busy')
        if resource.teacher_ids & teacher_ids:
            reasons.add('teacher_busy')
        if room_id is not None and resource.room_id == room_id:
            reasons.add('room_busy')
    return ExamScheduleConflictReport(tuple(key for key in
        ('class_busy', 'teacher_busy', 'room_busy') if key in reasons))
