"""课程资源预占、课前确认及教学调整；API 负责提交，所有动作共用调用者事务。"""
from dataclasses import replace
from datetime import date, datetime, time, timedelta
from uuid import UUID

from app.auth.scope_filters import ensure_org_access, resolve_effective_data_scope
from app.core.exceptions import AppException
from app.framework.datetime_local import LOCAL_TIMEZONE, local_now, to_local_datetime
from app.framework.db.models import utc_now

from . import lesson_resource_repository as repo
from .lesson_resource_domain import Demand, ResourceWindow, assess, overlaps, mirrors_usage
from .lesson_resource_models import EduResLessonBooking as Booking, EduResLessonCheck as Check, EduResLessonCheckItem as CheckItem, EduResLessonFault as FaultLink
from .lesson_resource_schemas import BookingBody

RESERVE = 'education:lab:reserve'
CONFIRM = 'education:lab:confirm'
READ = 'education:lab:view'


class ResourceError(AppException):
    def __init__(self, message, status_code=409, reason_key='lesson_resource_conflict'):
        super().__init__(message, status_code)
        self.reason_key = reason_key


def authorize(user, org_id, permission, *, whole=False):
    if permission not in user.permissions:
        raise ResourceError('没有该课程资源操作权限', 403, 'permission_denied')
    ensure_org_access(user, org_id, permission)
    if whole and resolve_effective_data_scope(user, permission) not in {'all', 'organization'}:
        raise ResourceError('资源统筹需要本组织完整数据范围', 403, 'permission_denied')


async def require_ready(session):
    if not await repo.ready(session):
        raise ResourceError('课程资源保障结构尚未就绪，请先生成、审核并执行 EDU 数据库迁移', 409, 'lesson_resource_migration_required')


def _demands(items):
    return tuple(Demand(row.device_type_code, row.quantity, row.device_id, row.id) for row in items)


def _booking_map(bookings, items):
    details = {}
    for row in items:
        details.setdefault(row.booking_id, []).append(row)
    return {(row.entry_id, row.occurrence_key): (row, _demands(details.get(row.id, [])))
            for row in bookings if row.status_code == 'active'}


def _bound(window, mapping):
    bound = mapping.get((window.entry_id, window.key)) or mapping.get((window.entry_id, 'weekly'))
    if not bound:
        return window
    row, demands = bound
    return replace(window, demands=() if window.source and window.source.kind == 'self_study' else demands,
                   booking_id=row.id, version_no=row.version_no, requirements_confirmed=row.is_requirements_confirmed)


async def _actual(session, user, org_id, start, end):
    """已有父课次授权或组织统筹授权下的内部冲突契约；仅调用者选中的课次可以出站。"""
    from .teacher_lesson_calendar_service import _read, _Read
    from .schedule_occurrence_service import query_actual_occurrences
    from .schedule_release_service import legacy_notice
    token = _read.set(_Read(user, user.tenant_schema, org_id, UUID(int=0), 'school', org_id))
    try:
        if await legacy_notice(session, user, org_id, start, end, require_complete=True):
            raise ResourceError('该日期仍有缺少正式课次来源的旧课表，请先完成新版课表发布，不能据此判断资源空闲')
        return await query_actual_occurrences(session, current_user=user, org_id=org_id,
            date_from=start, date_to=end, include_cancelled=True)
    finally:
        _read.reset(token)


def _actual_window(row):
    version=getattr(getattr(row,'source',None),'version',None)
    return ResourceWindow(row.occurrence_key, row.entry_id, row.room_id, row.class_id, row.course_id,
        row.starts_at, row.ends_at, joint_group_no=row.joint_group_no, source=row,
        plan_id=getattr(version,'plan_id',None))


def lesson_token(lesson):
    """课程可变事实的乐观校验；标识不代替实际任课和组织授权。"""
    import hashlib
    parts = [str(lesson.source_request_id), lesson.occurrence_key, str(lesson.room_id),
             to_local_datetime(lesson.starts_at).isoformat(), to_local_datetime(lesson.ends_at).isoformat(),
             str(sorted((str(teacher), role) for teacher, role in lesson.duties))]
    return hashlib.sha256('|'.join(parts).encode()).hexdigest()


def require_current_lesson(lesson, body):
    if lesson_token(lesson) != body.expected_lesson_token:
        raise ResourceError('课程的场地、时间或实际任课已变化，请刷新后重新核实', 409, 'lesson_changed')


def _weekly(entry, term, slots, start, end):
    from .weekly_occurrence_domain import WeeklyEntry, WeeklySlot, expand_weekly_entry
    return expand_weekly_entry(term_start=term.start_date, term_end=term.end_date,
        date_from=max(start, term.start_date), date_to=min(end, term.end_date),
        entry=WeeklyEntry(entry.id, entry.weekday, entry.week_pattern_code, entry.start_slot_id, entry.consecutive_periods),
        # 起床/熄灯等非排课作息允许时间点或空结束时间，不属于周课表连排投影。
        # 保留可排课的非教学活动，继续校验教学/非教学边界和真实时间间隔。
        slots=tuple(WeeklySlot(s.id, s.sort_no, s.start_time, s.end_time, s.is_schedulable, s.is_teaching)
                    for s in slots if s.is_schedulable))


async def windows(session, user, org_id, start, end):
    if end < start or (end - start).days > 120:
        raise ResourceError('资源查询日期范围最多为 121 天', 422, 'invalid_query')
    actual = await _actual(session, user, org_id, start, end)
    bookings, items = await repo.bookings(session, org_id)
    mapping = _booking_map(bookings, items)
    actual_windows=[_actual_window(row) for row in actual if row.kind not in {'cancelled'}]
    terms=await repo.plan_terms(session,org_id,{w.plan_id for w in actual_windows if w.plan_id}) if any(w.plan_id for w in actual_windows) else {}
    result = [_bound(replace(w,term_id=terms.get(w.plan_id)),mapping) for w in actual_windows]
    pending, pending_slots = await repo.pending_changes(session, org_id)
    for booking, change, request in pending:
        if change.change_kind_code != 'move' or not start <= change.target_date <= end:
            continue
        origins = await _actual(session, user, org_id, change.source_date, change.source_date)
        origin = next((r for r in origins if r.entry_id == change.entry_id and r.source_request_id == booking.source_request_id), None)
        if origin is None:
            raise ResourceError('待审批资源调整的原课次已变化，请先撤回该申请')
        frozen = await repo.frozen_slots(session, org_id, request.snapshot_id)
        selected = {s.slot_id for s in pending_slots if s.change_id == change.id}
        clock = [s for s in frozen if s.slot_id in selected]
        if len(clock) != len(selected) or not clock:
            raise ResourceError('待审批调整的冻结节次不完整，不能判断资源空闲')
        proposal = ResourceWindow(f'proposal:{booking.id}', change.entry_id, change.target_room_id or origin.room_id,
            origin.class_id, origin.course_id,
            datetime.combine(change.target_date, min(s.start_time_snapshot for s in clock), origin.starts_at.tzinfo),
            datetime.combine(change.target_date, max(s.end_time_snapshot for s in clock), origin.ends_at.tzinfo),
            _demands([r for r in items if r.booking_id == booking.id]), origin.joint_group_no, booking.id, booking.version_no)
        result.append(proposal)
    slots = await repo.slots(session, org_id)
    for entry, plan, offering, term in await repo.draft_rows(session, org_id):
        if end < term.start_date or start > term.end_date:
            continue
        for candidate in _weekly(entry, term, slots, start, end):
            window = ResourceWindow(f'draft:{entry.id}:{candidate.candidate_date}', entry.id, entry.room_id,
                offering.class_id, offering.course_id,
                datetime.combine(candidate.candidate_date, candidate.local_start_time, LOCAL_TIMEZONE),
                datetime.combine(candidate.candidate_date, candidate.local_end_time, LOCAL_TIMEZONE),
                joint_group_no=offering.joint_group_no, plan_id=plan.id,term_id=term.id)
            result.append(_bound(window, mapping))
    # Keep the complete usage interval; suppress a mirrored booking only when
    # comparing its own lesson, never globally for other classes.
    from .lab_repository import _bounds_of, date_in_range
    slot_bounds = {s.sort_no: (s.start_time, s.end_time) for s in slots}
    for usage in await repo.usages(session, org_id):
        bounds = _bounds_of(usage, slot_bounds)
        bounds_known = bounds is not None
        if bounds is None:
            # 存量无法换算的占用只保守封锁它自己的场地和日期，不影响无关场地。
            bounds = (time.min, time.max)
        day = start
        while day <= end:
            applicable = (usage.use_date == day if usage.usage_type_code == 'temporary' else
                          usage.weekday == day.isoweekday() and date_in_range(day, usage.start_date, usage.end_date))
            if applicable:
                window = ResourceWindow(f'usage:{usage.id}:{day}', None, usage.room_id, usage.class_id, usage.course_id,
                    datetime.combine(day, bounds[0], LOCAL_TIMEZONE), datetime.combine(day, bounds[1], LOCAL_TIMEZONE),
                    usage_type_code=usage.usage_type_code if bounds_known else None)
                result.append(window)
            day += timedelta(days=1)
    return result


def _room_open(room_id, rooms, labs):
    room = next((r for r in rooms if r.id == room_id), None)
    return bool(room and room.is_active and all(l.open_status_code == 'open' for l in labs if l.room_id == room_id))


def state_signature(window, rooms, labs, devices):
    import hashlib
    def stamp(row):
        value = getattr(row, 'updated_at', None)
        return to_local_datetime(value).isoformat() if value else ''
    kinds = {d.device_type_code for d in window.demands}
    named = {d.device_id for d in window.demands if d.device_id}
    parts = [f'room:{r.id}:{r.is_active}:{stamp(r)}' for r in rooms if r.id == window.room_id]
    parts += [f'lab:{r.id}:{r.open_status_code}:{stamp(r)}' for r in labs if r.room_id == window.room_id]
    parts += [f'device:{d.id}:{d.room_id}:{d.status_code}:{d.current_fault_id}:{getattr(d,"allocation_status_code", "assigned")}:{stamp(d)}'
              for d in devices if (d.room_id == window.room_id and d.device_type_code in kinds) or d.id in named]
    return hashlib.sha256('|'.join(sorted(parts)).encode()).hexdigest()


async def validate_windows(session, user, org_id, candidates, others, *, inventory=None):
    rooms, labs, devices = inventory if inventory is not None else await repo.inventory(session, org_id)
    # Only overlapping dates can compete. Avoid scanning the whole semester for
    # each occurrence while keeping cross-midnight intervals in both date bins.
    by_day = {}
    for row in others:
        day = to_local_datetime(row.starts_at).date()
        last = to_local_datetime(row.ends_at - timedelta(microseconds=1)).date()
        while day <= last:
            by_day.setdefault(day, []).append(row)
            day += timedelta(days=1)
    for window in candidates:
        # 同班同课程的草稿替代版与正式版互斥；其他班级的资源占用不能被排除。
        nearby = {}
        day = to_local_datetime(window.starts_at).date()
        last = to_local_datetime(window.ends_at - timedelta(microseconds=1)).date()
        while day <= last:
            nearby.update((row.key, row) for row in by_day.get(day, ()))
            day += timedelta(days=1)
        compared = _compared(window, nearby.values())
        assessment = assess(window, compared, devices, room_open=_room_open(window.room_id, rooms, labs))
        if not assessment['ready']:
            room_name = next((r.room_name for r in rooms if r.id == window.room_id), '未设置场地')
            blockers = {('实训室固定使用安排' if w.usage_type_code == 'fixed' else '实训室临时使用安排')
                if w.key.startswith('usage:') else '其他课表或资源预占'
                for w in compared if w.key != window.key and w.room_id == window.room_id and overlaps(window, w)}
            detail = f"；请核对{'、'.join(sorted(blockers))}" if blockers else ''
            start, end = to_local_datetime(window.starts_at), to_local_datetime(window.ends_at)
            raise ResourceError(f"{room_name} · {start:%Y-%m-%d %H:%M}–{end:%H:%M}："
                                + '；'.join(assessment['issues']) + detail)


def _compared(window, others):
    return tuple(w for w in others if not mirrors_usage(window, w) and not (w.class_id == window.class_id and w.course_id == window.course_id and (
        (w.entry_id == window.entry_id and (w.key.startswith('proposal:') or window.key.startswith('proposal:')))
        or (w.entry_id is not None and window.entry_id is not None and w.entry_id != window.entry_id
            and (w.key.startswith('draft:') != window.key.startswith('draft:')))
        or (w.plan_id and window.plan_id and w.plan_id != window.plan_id))))


async def entry_plan(session, user, entry_id):
    if 'education:schedule:view' not in user.permissions:
        raise ResourceError('缺少课表查看权限', 403, 'permission_denied')
    context = await repo.entry(session, entry_id, user, 'education:schedule:view')
    if context is None:
        raise ResourceError('课表条目不存在或无权维护', 404, 'source_unavailable')
    authorize(user, context[0].org_id, RESERVE, whole=True)
    await require_ready(session)
    return context


async def read_entry(session, user, entry_id):
    entry, plan, offering, term = await entry_plan(session, user, entry_id)
    bookings, items = await repo.bookings(session, entry.org_id)
    row = next((b for b in bookings if b.entry_id == entry.id and b.occurrence_key == 'weekly'), None)
    rooms, labs, devices = await repo.inventory(session, entry.org_id)
    from .lab_repository import dictionaries
    return {'version_no': row.version_no if row else 0, 'status_code': row.status_code if row else 'unconfigured',
        'device_types': await dictionaries(session, 'edu_lab_device_type'),
        'requirements': [dict(device_type_code=r.device_type_code, quantity=r.quantity, device_id=r.device_id)
                         for r in items if row and r.booking_id == row.id],
        'devices': [dict(id=d.id, room_id=d.room_id, asset_no=d.asset_no, machine_no=d.machine_no,
                        device_type_code=d.device_type_code, status_code=d.status_code) for d in devices if d.room_id == entry.room_id]}


async def _store(session, user, entry_id, org_id, key, body, *, lesson=None, change_request_id=None):
    from app.modules.dictionary.service import validate_dictionary_item_reference
    for item in body.requirements:
        if not await validate_dictionary_item_reference(session, current_user=user,
                dict_code='edu_lab_device_type', item_code=item.device_type_code):
            raise ResourceError('设备类型不存在或已停用', 422, 'invalid_reference')
    row = await repo.get_booking(session, org_id, entry_id, key, for_update=True)
    if (row.version_no if row else 0) != body.expected_version_no:
        raise ResourceError('资源需求已变化，请刷新后重试', 409, 'version_conflict')
    if row is None:
        row = Booking(org_id=org_id, entry_id=entry_id, occurrence_key=key,
            source_request_id=lesson.source_request_id if lesson else None,
            execution_date=lesson.execution_date if lesson else None, created_by=user.user_id, updated_by=user.user_id)
        session.add(row)
        await session.flush()
    else:
        row.version_no += 1
    row.status_code = 'proposed' if change_request_id else 'active'
    row.change_request_id = change_request_id
    row.is_requirements_confirmed = True
    row.updated_by = user.user_id
    row.updated_at = utc_now()
    await repo.replace_requirements(session, row, [r.model_dump() for r in body.requirements], user.user_id)
    return row


async def save_entry(session, user, entry_id, body):
    entry, plan, offering, term = await entry_plan(session, user, entry_id)
    if plan.status_code not in {'draft', 'validated'}:
        raise ResourceError('已送审或发布的课表不能改周默认资源，请选择具体课次调整')
    await repo.require_unfrozen(session, plan.id)
    await repo.lock(session, entry.org_id)
    demands = tuple(Demand(r.device_type_code, r.quantity, r.device_id) for r in body.requirements)
    # 一次校验完整学期，逐窗读取正式课次，避免截断学期后误放行。
    start = max(local_now().date(), term.start_date)
    found = False
    while start <= term.end_date:
        end = min(start + timedelta(days=6), term.end_date)
        others = await windows(session, user, entry.org_id, start, end)
        targets = [replace(w, demands=demands) for w in others if w.entry_id == entry.id]
        found = found or bool(targets)
        for target in targets:
            await validate_windows(session, user, entry.org_id, [target], [w for w in others if w.entry_id != entry.id])
        start = end + timedelta(days=1)
    if not found:
        raise ResourceError('该条目没有未来可预占课次，请核对学期、周规则和作息')
    row = await _store(session, user, entry.id, entry.org_id, 'weekly', body)
    return {'id': row.id, 'version_no': row.version_no}


async def _teacher(session, user, org_id):
    authorize(user, org_id, CONFIRM)
    from .teacher_lesson_calendar_service import resolve_teaching_actor
    identity = await resolve_teaching_actor(session, user, CONFIRM)
    if identity[0].org_id != org_id:
        raise ResourceError('不能确认其他组织的课程', 403, 'permission_denied')
    return identity[0]


async def own_lesson(session, user, ref, *, manage=False):
    await require_ready(session)
    teacher = None
    if manage:
        authorize(user, ref.org_id, RESERVE, whole=True)
    else:
        teacher = await _teacher(session, user, ref.org_id)
    actual = await _actual(session, user, ref.org_id, ref.day, ref.day)
    row = next((r for r in actual if r.occurrence_key == ref.occurrence_key and r.kind not in {'cancelled', 'self_study'}), None)
    if row is None or (teacher is not None and teacher.id not in {t for t, _ in row.duties}):
        raise ResourceError('课次不存在、已调整或不是本人实际授课课程', 404, 'source_unavailable')
    return row, teacher


async def workspace(session, user, org_id, day):
    await require_ready(session)
    manager = RESERVE in user.permissions and resolve_effective_data_scope(user, RESERVE) in {'all', 'organization'}
    if manager:
        authorize(user, org_id, RESERVE, whole=True)
        from .homework_repository import homework_repository
        identity = await homework_repository.current_teacher(session, user) if CONFIRM in user.permissions else None
        teacher = identity[0] if identity and identity[0].org_id == org_id else None
    else:
        teacher = await _teacher(session, user, org_id)
    all_windows = await windows(session, user, org_id, day, day)
    rooms, labs, devices = await repo.inventory(session, org_id)
    selected = [w for w in all_windows if w.source is not None and w.source.kind not in {'cancelled', 'self_study'}
        and (w.booking_id is not None or any(l.room_id == w.room_id for l in labs))
        and (manager or teacher.id in {t for t, _ in w.source.duties})]
    class_names, course_names = await repo.names(session, org_id)
    checks = await repo.checks(session, org_id, [w.key for w in selected])
    links = await repo.fault_links(session, org_id, [w.key for w in selected])
    active_faults = await repo.active_faults(session, org_id, {w.room_id for w in selected if w.room_id})
    pending_changes, _ = await repo.pending_changes(session, org_id)
    own_faults = await repo.own_course_fault_ids(session, org_id, user.user_id) if CONFIRM in user.permissions else set()
    result = []
    for window in selected:
        assessment = assess(window, _compared(window, all_windows), devices, room_open=_room_open(window.room_id, rooms, labs))
        if not window.requirements_confirmed:
            assessment['ready'] = False
            assessment['issues'].insert(0, '课程设备需求尚未明确，请先由教务配置；无需设备时也须明确确认')
        check = next((c for c in checks if c.occurrence_key == window.key), None)
        valid_check = bool(check and check.booking_id == window.booking_id and check.booking_version_no == window.version_no
            and check.room_id == window.room_id and to_local_datetime(check.starts_at_snapshot) == window.starts_at
            and to_local_datetime(check.ends_at_snapshot) == window.ends_at)
        historical = window.starts_at <= utc_now()
        unchanged = bool(check and check.resource_state_hash_snapshot == state_signature(window, rooms, labs, devices))
        check_status = (check.status_code if historical or unchanged else 'unconfirmed') if valid_check else 'unconfirmed'
        if not historical and not assessment['ready']:
            check_status = 'shortage'
        faults = {f.id: dict(id=f.id, fault_no=f.fault_no, status_code=f.status_code,
                  lesson_ref=dict(org_id=org_id, day=link.execution_date, occurrence_key=link.occurrence_key))
                  for link, f in links if link.occurrence_key == window.key}
        kinds = {d.device_type_code for d in window.demands}
        named = {d.device_id for d in window.demands if d.device_id}
        if not historical:
            for fault in active_faults:
                if fault.room_id == window.room_id and (fault.device_id is None or fault.device_id in named or fault.device_type_code in kinds):
                    faults.setdefault(fault.id, dict(id=fault.id, fault_no=fault.fault_no, status_code=fault.status_code))
        for item in faults.values():
            item['can_view_progress'] = manager or (item['id'] in own_faults and 'lesson_ref' in item)
        result.append({'occurrence_key': window.key, 'entry_id': window.entry_id,
            'source_request_id': window.source.source_request_id, 'class_id': window.class_id, 'course_id': window.course_id,
            'lesson_token': lesson_token(window.source),
            'room_id': window.room_id, 'room_name': next((r.room_name for r in rooms if r.id == window.room_id), '原场地'),
            'lab_id': next((l.id for l in labs if l.room_id == window.room_id), None),
            'class_name': class_names.get(window.class_id, '原班级'), 'course_name': course_names.get(window.course_id, '原课程'),
            'starts_at': window.starts_at, 'ends_at': window.ends_at,
            'booking_id': window.booking_id, 'version_no': window.version_no,
            'is_requirements_confirmed': window.requirements_confirmed,
            'assessment': assessment, 'check_status': check_status,
            'last_check_at': check.created_at if check else None,
            'can_confirm': CONFIRM in user.permissions and window.starts_at > utc_now()
                           and teacher is not None and teacher.id in {t for t, _ in window.source.duties}
                           and window.booking_id is not None and window.requirements_confirmed,
            'can_report_fault': teacher is not None and teacher.id in {t for t, _ in window.source.duties}
                                and any(l.room_id == window.room_id for l in labs),
            'faults': list(faults.values()),
            'pending_adjustments': [dict(request_id=request.id, status_code=request.status_code)
                for _, change, request in pending_changes if change.entry_id == window.entry_id
                and change.source_date == window.source.execution_date]})
    return {'day': day, 'org_id': org_id, 'can_reserve': manager, 'lessons': result,
        'rooms': [dict(value=r.id, label=r.room_name) for r in rooms if r.is_active] if manager else [],
        'devices': [dict(id=d.id, room_id=d.room_id, device_type_code=d.device_type_code,
                        label=d.machine_no or d.asset_no, status_code=d.status_code)
                    for d in devices if manager or any(w.room_id == d.room_id for w in selected)]}


async def save_occurrence(session, user, body):
    lesson, _ = await own_lesson(session, user, body, manage=True)
    if lesson.starts_at <= utc_now():
        raise ResourceError('课程已经开始，不能覆盖原资源计划')
    await repo.lock(session, body.org_id)
    lesson, _ = await own_lesson(session, user, body, manage=True)
    require_current_lesson(lesson, body)
    all_windows = await windows(session, user, body.org_id, body.day, body.day)
    current = next(w for w in all_windows if w.key == lesson.occurrence_key)
    # 第一次覆盖以当前生效需求版本为前置条件，而不是让客户端绕过默认需求版本。
    if current.version_no != body.expected_version_no or current.booking_id != body.expected_booking_id:
        raise ResourceError('资源需求已变化，请刷新后重试', 409, 'version_conflict')
    demands = tuple(Demand(r.device_type_code, r.quantity, r.device_id) for r in body.requirements)
    await validate_windows(session, user, body.org_id, [replace(current, demands=demands)], all_windows)
    existing = await repo.get_booking(session, body.org_id, lesson.entry_id, lesson.occurrence_key)
    store_body = BookingBody(requirements=body.requirements, expected_version_no=existing.version_no if existing else 0)
    row = await _store(session, user, lesson.entry_id, body.org_id, lesson.occurrence_key, store_body, lesson=lesson)
    await notify_resources(session, user, lesson, '课程设备安排已调整')
    from .lesson_resource_todos import changed
    await changed(session, body.org_id)
    return {'id': row.id, 'version_no': row.version_no}


async def confirm(session, user, body):
    lesson, teacher = await own_lesson(session, user, body)
    if utc_now() >= lesson.starts_at:
        raise ResourceError('请在课程开始前确认资源；已开始课程不能补写课前确认')
    await repo.lock(session, body.org_id)
    lesson, teacher = await own_lesson(session, user, body)
    require_current_lesson(lesson, body)
    if utc_now() >= lesson.starts_at:
        raise ResourceError('课程已经开始，请刷新后核对实际安排')
    all_windows = await windows(session, user, body.org_id, body.day, body.day)
    current = next(w for w in all_windows if w.key == lesson.occurrence_key)
    if current.booking_id != body.booking_id or current.version_no != body.expected_version_no:
        raise ResourceError('课程或资源需求已变化，请刷新后重新确认', 409, 'version_conflict')
    if not current.requirements_confirmed:
        raise ResourceError('请先由教务明确本次课程的设备需求，不能把未配置当作无需设备')
    values = {r.requirement_id: r.available_quantity for r in body.quantities}
    if len(values) != len(body.quantities) or set(values) != {r.id for r in current.demands}:
        raise ResourceError('请逐项确认当前完整设备需求，不能遗漏或引用其他课次需求', 422, 'invalid_confirmation')
    if any(r.device_id and values[r.id] > 1 for r in current.demands):
        raise ResourceError('关键设备的可用数量只能为 0 或 1', 422, 'invalid_confirmation')
    rooms, labs, devices = await repo.inventory(session, body.org_id)
    for demand in current.demands:
        maximum = (1 if demand.device_id else sum(1 for d in devices if d.room_id == current.room_id
                   and d.device_type_code == demand.device_type_code) - sum(1 for d in current.demands
                   if d.device_id and d.device_type_code == demand.device_type_code))
        if values[demand.id] > maximum:
            raise ResourceError('现场确认数量超过本场地对应设备台账，请核对设备和关键设备分项', 422, 'invalid_confirmation')
    assessment = assess(current, _compared(current, all_windows), devices, room_open=_room_open(current.room_id, rooms, labs))
    enough = assessment['ready'] and all(values[r.id] >= r.quantity for r in current.demands)
    if not enough and not body.note.strip():
        raise ResourceError('资源异常时请填写现场情况，并及时上报具体故障', 422, 'invalid_confirmation')
    row = Check(org_id=body.org_id, booking_id=current.booking_id, entry_id=lesson.entry_id,
        source_request_id=lesson.source_request_id, occurrence_key=lesson.occurrence_key, execution_date=lesson.execution_date,
        room_id=lesson.room_id, starts_at_snapshot=lesson.starts_at, ends_at_snapshot=lesson.ends_at,
        booking_version_no=current.version_no, resource_state_hash_snapshot=state_signature(current, rooms, labs, devices),
        teacher_id=teacher.id, status_code='ready' if enough else 'shortage',
        note=body.note.strip() or None, created_by=user.user_id, updated_by=user.user_id)
    session.add(row)
    await session.flush()
    session.add_all([CheckItem(org_id=body.org_id, check_id=row.id, requirement_id=r.id, device_type_code=r.device_type_code,
        device_id=r.device_id, required_quantity_snapshot=r.quantity, available_quantity=values[r.id],
        created_by=user.user_id, updated_by=user.user_id) for r in current.demands])
    if not enough:
        await notify_resources(session, user, lesson, '课前资源确认发现异常', include_students=False)
    from .lesson_resource_todos import finish_confirmation
    await finish_confirmation(session, user, body, row.status_code)
    return {'id': row.id, 'status_code': row.status_code}


async def notify_resources(session, user, lesson, title, *, include_students=True):
    from .schedule_notice_service import send_schedule_update
    from .schedule_lifecycle_repository import repository as schedules
    teachers = {t for t, _ in lesson.duties}
    org_id = await lesson_org(session, lesson)
    if include_students:
        recipients, _ = await schedules.notice_recipients(session, org_id,
            lesson.class_id, teachers, lesson.execution_date)
    else:
        recipients = await repo.teacher_users(session, org_id, teachers)
    rooms, _, devices = await repo.inventory(session, org_id)
    room_name = next((r.room_name for r in rooms if r.id == lesson.room_id), '原场地')
    bookings, items = await repo.bookings(session, org_id)
    resource = _bound(_actual_window(lesson), _booking_map(bookings, items))
    device_map = {d.id: d for d in devices}
    parts = [f'关键设备 {device_map[d.device_id].machine_no or device_map[d.device_id].asset_no}' if d.device_id in device_map
             else f'{d.device_type_code} {d.quantity} 台' for d in resource.demands]
    content = (f'{lesson.execution_date} {to_local_datetime(lesson.starts_at):%H:%M}–{to_local_datetime(lesson.ends_at):%H:%M}，'
               f'场地：{room_name}。{title}。'
               + ('设备需求：' + '；'.join(parts) + '。' if parts else '') + '请查看最新课表及课程资源保障信息。')[:1800]
    # 组织使用已验证的课次来源；跨部门教师的 sys_user.org_id 可以不同于教学组织。
    await send_schedule_update(session, org_id=org_id, recipients=recipients,
        business_type='education_lesson_resource', business_id=lesson.source_request_id,
        event_key=f'resources:{lesson.occurrence_key}:{title}:{utc_now().isoformat()}', actor_id=user.user_id,
        title=title, content=content,
        redirect_url=f'/education/timetable-query?day={lesson.execution_date}' if include_students else
                     f'/education/training-room/lesson-resources?day={lesson.execution_date}')


async def lesson_org(session, lesson):
    return await repo.source_org(session, lesson.source_request_id)


async def submit_adjustment(session, user, body):
    """设备方案与课次变更共事务提交；原课次预占保留，目标资源先占候选位。"""
    lesson, _ = await own_lesson(session, user, body, manage=True)
    require_current_lesson(lesson, body)
    if utc_now() >= lesson.starts_at:
        raise ResourceError('已开始课程不能作计划调整')
    authorize(user, body.org_id, 'education:schedule:publish', whole=True)
    original = next(w for w in await windows(session, user, body.org_id, body.day, body.day) if w.key == lesson.occurrence_key)
    if original.version_no != body.expected_version_no or original.booking_id != body.expected_booking_id:
        raise ResourceError('资源需求已变化，请刷新后重新调整', 409, 'version_conflict')
    from .schedule_occurrence_service import submit_occurrence_change
    from .schedule_lifecycle_models import EduScheduleReviewRequest
    change = dict(entry_id=lesson.entry_id, source_date=body.day, change_kind_code=body.change_kind_code, reason=body.reason)
    if body.change_kind_code == 'move':
        change.update(target_date=body.target_date, target_room_id=body.target_room_id, target_slot_ids=body.target_slot_ids)
    request = await submit_occurrence_change(session, current_user=user, org_id=body.org_id,
        source_request_id=lesson.source_request_id, request_key=body.request_key, changes=(change,))
    await repo.lock(session, body.org_id)
    latest = next(w for w in await windows(session, user, body.org_id, body.day, body.day) if w.key == lesson.occurrence_key)
    require_current_lesson(latest.source, body)
    if latest.version_no != body.expected_version_no or latest.booking_id != body.expected_booking_id:
        raise ResourceError('送审期间资源需求已变化，请刷新后重新调整', 409, 'version_conflict')
    # 同一个请求键仅复用完全相同的资源方案，不能借重试修改已送审数据。
    existing = await repo.proposal_bookings(session, body.org_id, request.id)
    if existing:
        _, items = await repo.bookings(session, body.org_id)
        actual = sorted((r.device_type_code, r.quantity, str(r.device_id or '')) for r in items if r.booking_id == existing[0].id)
        expected = sorted((r.device_type_code, r.quantity, str(r.device_id or '')) for r in body.requirements)
        if actual != expected:
            raise ResourceError('该请求已提交，不能覆盖其设备方案', 409, 'version_conflict')
        return {'request_id': request.id, 'status_code': request.status_code}
    ref_body = BookingBody(requirements=body.requirements, expected_version_no=0)
    row = await _store(session, user, lesson.entry_id, body.org_id, f'proposal:{request.id}', ref_body,
                       lesson=lesson, change_request_id=request.id)
    row.based_on_booking_id = original.booking_id
    row.based_on_version_no = original.version_no
    row.based_on_occurrence_key = original.key
    if body.change_kind_code == 'move':
        all_windows = await windows(session, user, body.org_id, body.target_date, body.target_date)
        candidate = next(w for w in all_windows if w.key == f'proposal:{row.id}')
        if candidate.starts_at <= utc_now():
            raise ResourceError('调整目标时间已经开始或过去，请选择未来的上课时段')
        await validate_windows(session, user, body.org_id, [candidate],
            [w for w in all_windows if w.key not in {candidate.key, lesson.occurrence_key}])
    return {'request_id': request.id, 'status_code': request.status_code}


async def settle_change(session, user, request):
    """由真实课次审批回调调用，拒绝、撤销释放候选资源，批准才替代原课次需求。"""
    if not await repo.ready(session):
        return
    await repo.lock(session, request.org_id)
    proposals = await repo.proposal_bookings(session, request.org_id, request.id)
    approved_lessons = []
    for row in proposals:
        if request.status_code != 'approved':
            row.status_code = 'released'
            continue
        base = await repo.booking_by_id(session, request.org_id, row.based_on_booking_id) if row.based_on_booking_id else None
        selected = await repo.get_booking(session, request.org_id, row.entry_id, row.based_on_occurrence_key)
        if selected is None or selected.status_code != 'active':
            selected = await repo.get_booking(session, request.org_id, row.entry_id)
        if ((base.version_no if base else 0) != row.based_on_version_no or (base is not None and base.status_code != 'active')
                or (selected.id if selected and selected.status_code == 'active' else None) != row.based_on_booking_id):
            raise ResourceError('送审后原课程资源需求发生变化，请退回并重新提交调整', 409, 'version_conflict')
        # 变更后的正式来源是唯一事实；不能把客户端目标或批准标志当成生效结果。
        changes = await repo.changes_for_request(session, request.org_id, request.id)
        change = next(c for c in changes if c.entry_id == row.entry_id)
        if change.change_kind_code == 'cancelled':
            row.status_code = 'released'
            continue
        actual = await _actual(session, user, request.org_id, change.target_date, change.target_date)
        matching = [r for r in actual if r.entry_id == row.entry_id and r.execution_date == change.target_date and r.kind != 'cancelled']
        if len(matching) != 1:
            raise ResourceError('调整后的正式课次未能唯一定位，请核对后再审批')
        lesson = matching[0]
        old = await repo.get_booking(session, request.org_id, row.entry_id, lesson.occurrence_key, for_update=True)
        if old is not None and old.id != row.id:
            old.status_code = 'released'
            old.occurrence_key = f'released:{old.id}'
            old.updated_by = user.user_id
            await session.flush()
        row.occurrence_key, row.execution_date = lesson.occurrence_key, lesson.execution_date
        row.status_code, row.version_no = 'active', row.version_no + 1
        row.updated_by, row.updated_at = user.user_id, utc_now()
        approved_lessons.append(lesson)
    await session.flush()
    if request.status_code == 'approved':
        changes = await repo.changes_for_request(session, request.org_id, request.id)
        pairs = {(c.entry_id, d) for c in changes for d in (c.source_date, c.target_date) if d}
        days = [d for _, d in pairs]
        if days:
            await validate_published_resources(session, user, request.org_id, min(days), max(days) + timedelta(days=1),
                occurrence_pairs=pairs, require_declared=bool(proposals))
        for lesson in approved_lessons:
            await notify_resources(session, user, lesson, '课程场地、时间及设备安排已按审批结果更新')
    from .lesson_resource_todos import changed
    await changed(session, request.org_id)


async def validate_published_resources(session, user, org_id, valid_from, valid_to, *,
        entry_ids=None, source_request_ids=None, occurrence_pairs=None, require_declared=False):
    if not await repo.ready(session):
        return
    bookings, _ = await repo.bookings(session, org_id)
    if not require_declared and not any(b.status_code == 'active' and b.is_requirements_confirmed for b in bookings):
        return
    start = max(valid_from, local_now().date())
    end = valid_to - timedelta(days=1) if valid_to else await repo.last_term_day(session, org_id, start)
    if end < start:
        return
    await repo.lock(session, org_id)
    _, labs, _ = await repo.inventory(session, org_id)
    while start <= end:
        stop = min(end, start + timedelta(days=6))
        all_windows = await windows(session, user, org_id, start, stop)
        # 正式课次与尚未发布的同班版本不能同时作为两次真实教学占用。
        actual = [w for w in all_windows if w.source is not None and w.source.kind not in {'cancelled','self_study'}
            and any(l.room_id == w.room_id for l in labs) and (entry_ids is None or w.entry_id in entry_ids)
            and (source_request_ids is None or w.source.source_request_id in source_request_ids)
            and (occurrence_pairs is None or (w.entry_id, w.source.execution_date) in occurrence_pairs)]
        replaced_by_plan={}
        for w in all_windows:
            if w.source is not None and w.plan_id is not None and w.term_id is not None:
                replaced_by_plan.setdefault((w.plan_id,w.term_id),set()).add(w.class_id)
        for window in actual:
            if require_declared and not window.requirements_confirmed:
                raise ResourceError('实训课程尚未明确设备需求，请先配置普通设备数量和关键设备；无需设备也须明确保存')
            alternatives=(plan_replacement_windows(all_windows,window.plan_id,window.term_id,
                replaced_by_plan.get((window.plan_id,window.term_id),set()))
                if window.plan_id is not None and window.term_id is not None else all_windows)
            others = [w for w in alternatives if w.key != window.key and not (
                w.source is None and w.entry_id is not None and w.class_id == window.class_id
                and w.course_id == window.course_id and w.key.startswith('draft:'))]
            await validate_windows(session, user, org_id, [window], others)
        start = stop + timedelta(days=1)


async def ensure_plan_bookings(session, user, org_id, plan_id):
    """排课保存/自动排课后同事务预占场地；设备数量由明确需求配置，不根据容量猜测。"""
    if not await repo.ready(session):
        return
    await repo.lock(session, org_id)
    inventory = await repo.inventory(session, org_id)
    _, labs, _ = inventory
    lab_rooms = {l.room_id for l in labs}
    plan_rows=[r for r in await repo.draft_rows(session,org_id) if r[1].id==plan_id]
    replaced_classes={r[2].class_id for r in plan_rows if getattr(r[2],'class_id',None) is not None}
    rows = [r for r in plan_rows if r[0].room_id in lab_rooms]
    bookings, _ = await repo.bookings(session, org_id)
    configured = {(r.entry_id, r.occurrence_key) for r in bookings}
    for entry, _, _, _ in rows:
        if (entry.id, 'weekly') not in configured:
            session.add(Booking(org_id=org_id, entry_id=entry.id, created_by=user.user_id, updated_by=user.user_id))
    await session.flush()
    if not rows:
        return
    term = rows[0][3]
    ids = {r[0].id for r in rows}
    start = max(local_now().date(), term.start_date)
    while start <= term.end_date:
        end = min(term.end_date, start + timedelta(days=120))
        all_windows = await windows(session, user, org_id, start, end)
        candidates = [w for w in all_windows if w.entry_id in ids and w.key.startswith('draft:')]
        compared=plan_replacement_windows(all_windows,plan_id,getattr(term,'id',None),replaced_classes)
        await validate_windows(session, user, org_id, candidates, compared, inventory=inventory)
        start = end + timedelta(days=1)


def plan_replacement_windows(all_windows,plan_id,term_id,replaced_classes):
    """整版草稿替换范围内的旧常规课/其他草稿互斥；独立占用必须保留。"""
    if plan_id is None or term_id is None:return list(all_windows)
    return [w for w in all_windows if not (
        w.plan_id is not None and w.plan_id!=plan_id and w.term_id==term_id
        and w.class_id in replaced_classes
        and (w.key.startswith('draft:') or (w.source is not None and w.source.kind=='regular')))]


async def copy_plan_resources(session, user, org_id, mapping):
    if not await repo.ready(session) or not mapping:
        return
    await repo.lock(session, org_id)
    bookings, items = await repo.bookings(session, org_id)
    for source in bookings:
        if source.entry_id not in mapping or source.occurrence_key != 'weekly' or source.status_code != 'active':
            continue
        target = Booking(org_id=org_id, entry_id=mapping[source.entry_id], is_requirements_confirmed=source.is_requirements_confirmed,
                         created_by=user.user_id, updated_by=user.user_id)
        session.add(target)
        await session.flush()
        await repo.replace_requirements(session, target, [dict(device_type_code=r.device_type_code, quantity=r.quantity,
            device_id=r.device_id) for r in items if r.booking_id == source.id], user.user_id)


async def validate_usage(session, user, usage):
    if usage.status_code == 'cancelled' or not await repo.ready(session):
        return
    await repo.lock(session, usage.org_id)
    from .lab_repository import _bounds_of
    slots = await repo.slots(session, usage.org_id)
    if _bounds_of(usage, {s.sort_no: (s.start_time, s.end_time) for s in slots}) is None:
        raise ResourceError('使用登记的节次无法换算，请先补齐作息或修正节次后再保存')
    start = max(local_now().date(), usage.use_date or usage.start_date)
    end = usage.use_date or usage.end_date
    while start <= end:
        stop = min(end, start + timedelta(days=6))
        all_windows = await windows(session, user, usage.org_id, start, stop)
        for window in [w for w in all_windows if w.key.startswith(f'usage:{usage.id}:')]:
            await validate_windows(session, user, usage.org_id, [window], all_windows)
        start = stop + timedelta(days=1)


async def lesson_options(session, user, ref):
    from app.auth.scope_filters import resolve_effective_data_scope
    manager = RESERVE in user.permissions and resolve_effective_data_scope(user, RESERVE) in {'all', 'organization'}
    lesson, _ = await own_lesson(session, user, ref, manage=manager)
    request = await repo.source_request(session, ref.org_id, lesson.source_request_id)
    frozen_slots = await repo.frozen_slots(session, ref.org_id, request.snapshot_id)
    _, _, devices = await repo.inventory(session, ref.org_id)
    from . import lab_repository
    _, person = await lab_repository.user_profile(session, user.user_id)
    phone = await lab_repository.mobile_of_person(session, UUID(str(person.party_id)) if person else None)
    return {'slots': [dict(value=s.slot_id, label=f'第{s.sort_no_snapshot}节 {s.start_time_snapshot}–{s.end_time_snapshot}')
                      for s in frozen_slots if s.is_schedulable_snapshot],
            'device_types': await lab_repository.dictionaries(session, 'edu_lab_device_type'),
            'fault_types': await lab_repository.dictionaries(session, 'edu_lab_fault_type'),
            'contact': {'contact_name': user.display_name or '', 'contact_phone': phone or ''},
            'devices': [dict(id=d.id, label=d.machine_no or d.asset_no, device_type_code=d.device_type_code,
                             status_code=d.status_code) for d in devices if d.room_id == lesson.room_id]}


async def link_fault(session, user, lesson, fault):
    org_id = await lesson_org(session, lesson)
    if fault.org_id != org_id or fault.room_id != lesson.room_id:
        raise ResourceError('故障不属于本次课程场地', 403, 'permission_denied')
    session.add(FaultLink(org_id=org_id, fault_id=fault.id, source_request_id=lesson.source_request_id,
        occurrence_key=lesson.occurrence_key, execution_date=lesson.execution_date,
        created_by=user.user_id, updated_by=user.user_id))
    await notify_resources(session, user, lesson, '课程设备已报修，请核对教学安排', include_students=False)


async def authorized_fault(session, user, ref, fault_id):
    await require_ready(session)
    manager = RESERVE in user.permissions and resolve_effective_data_scope(user, RESERVE) in {'all','organization'}
    permission = RESERVE if manager else CONFIRM
    authorize(user, ref.org_id, permission, whole=manager)
    fault = await repo.fault(session, ref.org_id, fault_id)
    if fault is None or fault.repair_order_id is None:
        raise ResourceError('课程故障不存在或尚未关联维修工单',404,'source_unavailable')
    # 原报修人保留自己已登记课次的查询和验收入口，不因后来换教室/代课而转移验收权。
    if (manager or fault.reporter_user_id == user.user_id) and await repo.linked_to_lesson(session, fault.id, ref):
        return fault, permission
    if not manager:
        raise ResourceError('只能查看本人课程报障的完整进度，其他故障仅提供影响摘要',403,'permission_denied')
    lesson, _ = await own_lesson(session,user,ref,manage=True)
    if lesson.room_id != fault.room_id:
        raise ResourceError('故障不属于本课程场地',404,'source_unavailable')
    return fault, permission


async def my_faults(session, user, org_id, *, page=1, page_size=20, pending_only=False, order_id=None):
    """本人课程报障的移动待验收入口；不要求后勤台账或详情权限。"""
    authorize(user, org_id, CONFIRM)
    await require_ready(session)
    rows, total, pending_count = await repo.own_fault_page(session, org_id, user.user_id,
        page=page, page_size=page_size, pending_only=pending_only, order_id=order_id)
    return {'items': [dict(id=fault.id, fault_no=fault.fault_no, status_code=fault.status_code,
                          device_name=fault.device_name_snapshot or '课程设备', reported_at=fault.reported_at,
                          lesson_ref=dict(org_id=org_id, day=link.execution_date, occurrence_key=link.occurrence_key))
                      for link, fault in rows],
            'total': total, 'pending_count': pending_count, 'page': page, 'page_size': page_size}


async def fault_progress(session, user, ref, fault_id):
    fault, permission = await authorized_fault(session,user,ref,fault_id)
    from app.modules.repair_order.service import service as repairs
    result = await repairs.linked_progress(session,fault.repair_order_id,fault.org_id,user,permission=permission)
    return {**result,'fault_description':fault.description}


async def fault_decision(user, ref, fault_id, *, approved):
    from app.framework.db.session import get_session_context
    from app.modules.repair_order.service import service as repairs
    authorize(user,ref.org_id,'repair_order:accept')
    if not approved and not ref.note.strip():
        raise ResourceError('退回维修必须填写原因',422,'invalid_confirmation')
    async with get_session_context() as session:
        fault, _ = await authorized_fault(session,user,ref,fault_id)
        order_id = fault.repair_order_id
    # 复用所有者的事务、原报修人、状态和版本校验；不返回其联系人/费用等完整模型。
    await repairs.reporter_decision(order_id,{'version_no':ref.version_no,'note':ref.note.strip()},user,approved=approved)
    return {'id':fault_id,'approved':approved}


async def can_read_repair_file(session, order_id, user, org_id):
    manager = RESERVE in user.permissions and resolve_effective_data_scope(user,RESERVE) in {'all','organization'}
    if not manager and CONFIRM not in user.permissions:
        return False
    try:
        authorize(user,org_id,RESERVE if manager else CONFIRM,whole=manager)
        if not await repo.ready(session):
            return False
        fault = await repo.fault_for_order(session,org_id,order_id)
        if fault is None:
            return False
        return manager or (fault.reporter_user_id == user.user_id and fault.id in await repo.own_course_fault_ids(session,org_id,user.user_id))
    except AppException:
        return False
