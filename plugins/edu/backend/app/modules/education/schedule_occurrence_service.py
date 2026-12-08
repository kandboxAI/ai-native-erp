"""按真实批准来源展开课次，并拥有不可串链的批准变更明细。"""

from dataclasses import dataclass, replace
from collections import defaultdict
from datetime import date, datetime, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

from app.framework.db.models import utc_now
from . import schedule_lifecycle_service as lifecycle
from .schedule_lifecycle_service import one, rows, repo, Request, Change, ChangeSlot, Effectivity, Approval, Applicability
from .schedule_snapshot_service import READ, WRITE, _authorize, read_schedule_plan_snapshot
from .occurrence_calendar_domain import CalendarDayRule, resolve_calendar_day
from .occurrence_composition_domain import VersionedWeeklyEntry, compose_calendar_entry_day
from .occurrence_identity_domain import EntryAnchor, EntryOriginMapping, build_extra_identity
from .occurrence_version_domain import ScheduleVersionScope, EffectiveScheduleVersion
from .occurrence_move_domain import ApprovedOccurrenceMove, project_approved_move
from .occurrence_self_study_domain import ApprovedOccurrenceSelfStudy, project_approved_self_study
from .occurrence_substitution_service import OccurrenceTeacherRoster, TeacherDuty
from .weekly_occurrence_domain import WeeklySlot, WeeklyEntry, expand_weekly_entry, WeeklyCandidate
from .occurrence_time_domain import localize_weekly_candidate
from .teaching_reference_service import validate_teacher_schedule_at

Error = lifecycle.ScheduleLifecycleError
MAX_PROJECTED = 100000


@dataclass(frozen=True)
class ActualOccurrence:
    occurrence_key: str
    related_occurrence_key: str | None
    applicability_id: UUID
    source_request_id: UUID
    entry_id: UUID
    offering_id: UUID
    course_id: UUID
    class_id: UUID
    room_id: UUID | None
    execution_date: date
    starts_at: object
    ends_at: object
    duties: tuple
    scheduled_teaching_periods: int
    kind: str
    source: object
    joint_group_no: str | None = None
    delivery_mode: str = 'offline'
    class_major_id: UUID | None = None
    exam_label: str | None = None
    exam_original_kind: str | None = None


@dataclass(frozen=True)
class ScheduleFrame:
    """六项既有帧契约，加已核实整版授权的投影范围；不改变历史逐专业请求。"""
    values: tuple
    whole_class: bool = False

    def __iter__(self):
        return iter(self.values)

    def __getitem__(self, index):
        return self.values[index]


def _grouped(records, key):
    result = defaultdict(list)
    for record in records:
        result[getattr(record, key)].append(record)
    return result


def _required(records, row_id):
    row = records.get(row_id)
    if row is None:
        raise Error('课表来源不存在或无权访问', 404, 'schedule_source_unavailable')
    return row


async def _batch_rows(session, user, org_id, model, key, ids):
    ids = set(ids)
    if not ids:
        return ()
    # 批量合并不收紧原先“每个来源最多一万条”的限制，也不能静默截断。
    records = await repo.rows(session,user,READ,org_id,model,
        included={key:ids},limit=10001*len(ids))
    if any(len(group)>10000 for group in _grouped(records,key).values()):
        raise Error('来源数量超过单次处理上限',409,'schedule_limit_exceeded')
    return records


async def load_frames(session, user, org_id):
    requests = await rows(session, user, org_id, Request,
                           equals={'request_kind_key': 'schedule', 'status_code': 'approved'})
    if not requests:
        return []
    from .schedule_lifecycle_models import EduScheduleRelease as Release, EduScheduleReleaseItem as Item
    managed_available = await repo.available(session, 'edu_sched_release_item')
    links = await _batch_rows(session,user,org_id,Item,'request_id',[r.id for r in requests]) if managed_available else []
    releases = await _batch_rows(session,user,org_id,Release,'id',[r.release_id for r in links])
    items = await _batch_rows(session,user,org_id,Item,'release_id',[r.id for r in releases])
    app_ids = {r.applicability_id for r in requests} | {r.applicability_id for r in items}
    apps = {r.id:r for r in await _batch_rows(session,user,org_id,Applicability,'id',app_ids)}
    approvals = _grouped(await _batch_rows(session,user,org_id,Approval,
        'applicability_id',[r.applicability_id for r in requests]),'applicability_id')
    effects = _grouped(await _batch_rows(session,user,org_id,Effectivity,
        'approval_id',[a.id for group in approvals.values() for a in group]),'approval_id')
    calendars = {r.id:r for r in await _batch_rows(session,user,org_id,lifecycle.Calendar,
        'id',[r.calendar_revision_id for r in requests])}
    calendar_days = _grouped(await _batch_rows(session,user,org_id,lifecycle.Day,
        'calendar_revision_id',calendars),'calendar_revision_id')
    workflows = await repo.workflows(session,org_id,
        {r.wf_instance_id for r in [*requests,*releases] if r.wf_instance_id})
    evidence = dict(links=_grouped(links,'request_id'),releases={r.id:r for r in releases},
        items=_grouped(items,'release_id'),apps=apps,workflows=workflows)
    frames, intervals, frozen_cache, calendar_cache = [], {}, {}, {}
    release_scope_cache={}
    adjustment_cache={}
    for request in requests:
        if request.snapshot_id not in frozen_cache:
            frozen_cache[request.snapshot_id] = await read_schedule_plan_snapshot(session,
                current_user=user,org_id=org_id,snapshot_id=request.snapshot_id)
        frozen = frozen_cache[request.snapshot_id]
        if request.calendar_revision_id not in calendar_cache:
            calendar = _required(calendars,request.calendar_revision_id)
            days = calendar_days[calendar.id]
            lifecycle.validate_calendar(calendar,days,frozen)
            calendar_cache[calendar.id] = calendar,days
        calendar, days = calendar_cache[request.calendar_revision_id]
        if calendar.snapshot_id!=frozen.header.get('id'):
            raise Error('学期安排与发布版本不一致')
        from .schedule_calendar_adjustment_service import effective_days
        term_id=frozen.revision.get('term_id')
        if term_id not in adjustment_cache:
            adjustment_cache[term_id]=await effective_days(session,user,org_id,term_id)
        combined={d.occurrence_date:d for d in days}
        for day,rule in adjustment_cache[term_id].items():
            if rule.base_plan_id==frozen.revision.get('plan_id'):combined[day]=rule
        days=tuple(combined.values())
        app = _required(apps,request.applicability_id)
        if app.term_id != frozen.revision.get('term_id'):
            raise Error('适用对象与课表冻结学期不一致')
        request_approvals = [a for a in approvals[app.id] if a.plan_revision_id==frozen.revision.get('id')]
        if len(request_approvals) != 1 or request_approvals[0].submitted_by != request.submitted_by:
            raise Error('批准依据缺失或与申请不一致')
        from .schedule_release_service import verify_release_evidence
        managed = False
        if managed_available:
            managed = await verify_release_evidence(session,user,org_id,request,request_approvals[0],frozen=frozen,
                scope_cache=release_scope_cache,evidence=evidence)
        whole_class=managed and app.class_major_id is None
        if not any(e.get('class_id')==app.class_id
                   and (whole_class or e.get('class_major_id')==app.class_major_id) for e in frozen.entries):
            raise Error('发布班级不在这份课表中，请核对版本记录')
        wf = workflows.get(request.wf_instance_id)
        if not managed and (request_approvals[0].authorization_kind_key != 'review'
                or request_approvals[0].submitted_by == request_approvals[0].approved_by
                or wf is None or wf.status_code != 'completed' or wf.business_id != request.id
                or wf.org_id != org_id or wf.business_type_code != lifecycle.BUSINESS_TYPE
                or wf.started_by != request.submitted_by):
            raise Error('缺少对应申请的真实流程批准证据')
        request_effects = effects[request_approvals[0].id]
        if not request_effects or any(e.status_code not in {'active','withdrawn'} for e in request_effects):
            raise Error('批准课表缺少生效或撤回依据')
        for effect in request_effects:
            if (effect.applicability_id != app.id or effect.plan_revision_id != request_approvals[0].plan_revision_id
                    or effect.valid_from < app.valid_from
                    or (effect.valid_to is not None and effect.valid_to <= effect.valid_from)):
                raise Error('批准与生效区间绑定错误')
            if effect.status_code=='withdrawn':
                continue
            for previous in intervals.setdefault(app.id, []):
                if effect.valid_from < (previous.valid_to or date.max) and previous.valid_from < (effect.valid_to or date.max):
                    raise Error('同一范围存在重叠的批准生效版本')
            intervals[app.id].append(effect)
            frames.append(ScheduleFrame((request, frozen, calendar, days, app, effect),whole_class))
    return frames


def _slots(frozen):
    return tuple(WeeklySlot(s.get('slot_id'), s.get('sort_no_snapshot'), s.get('start_time_snapshot'),
        s.get('end_time_snapshot'), s.get('is_schedulable_snapshot'), s.get('is_teaching_snapshot')) for s in frozen.slots)


def project_frame(frame, *, execution_dates=None):
    request, frozen, calendar, days, app, effect = frame
    return project_schedule_period(org_id=request.org_id, request_id=request.id,
        frozen=frozen, calendar=calendar, days=days, app=app,
        valid_from=effect.valid_from, valid_to=effect.valid_to,whole_class=getattr(frame,'whole_class',False),
        execution_dates=execution_dates)


def project_schedule_period(*, org_id, request_id, frozen, calendar, days, app, valid_from, valid_to,
                            whole_class=False, execution_dates=None):
    """内部日期投影；送审预检也使用它，返回值本身不代表已获批准。"""
    scope = ScheduleVersionScope(org_id, app.term_id, app.id)
    start, end = frozen.revision.get('term_start_date_snapshot'), frozen.revision.get('term_end_date_snapshot')
    versions = (EffectiveScheduleVersion(scope, frozen.revision.get('plan_id'),
        frozen.revision.get('version_no_snapshot'), valid_from, valid_to),)
    slots = _slots(frozen)
    origins = {(r.get('entry_id'), r.get('planned_date_snapshot')): r for r in frozen.origins}
    rules = {r.occurrence_date: CalendarDayRule(scope, r.id, r.occurrence_date, r.action_code,
                                               r.teaching_date, r.reason) for r in days}
    result = []
    scoped_entries=[entry for entry in frozen.entries if entry.get('class_id')==app.class_id
                    and (whole_class or entry.get('class_major_id')==app.class_major_id)]
    teachers_by_offering={}
    for teacher in frozen.teachers:
        teachers_by_offering.setdefault(teacher.get('offering_id'),[]).append(teacher)
    dates=(start+timedelta(days=i) for i in range((end-start).days+1)) if execution_dates is None else sorted(
        day for day in execution_dates if start<=day<=end)
    for day in dates:
        if not valid_from <= day or (valid_to is not None and day >= valid_to):
            continue
        rule_tuple = (rules[day],) if day in rules else ()
        cal = resolve_calendar_day(scope=scope, term_start=start, term_end=end, occurrence_date=day,
                                   rules=rule_tuple, coverage_complete=True)
        for entry in scoped_entries:
            weekly = WeeklyEntry(entry.get('entry_id'), entry.get('weekday_snapshot'),
                entry.get('week_pattern_code_snapshot'), entry.get('start_slot_id'), entry.get('consecutive_periods_snapshot'))
            if not expand_weekly_entry(term_start=start, term_end=end, date_from=cal.teaching_date,
                                        date_to=cal.teaching_date, entry=weekly, slots=slots):
                continue
            origin = origins.get((weekly.entry_id, cal.teaching_date))
            if origin is None:
                raise Error('校历教学模板缺少真实首次来源')
            candidate = compose_calendar_entry_day(scope=scope, term_start=start, term_end=end,
                occurrence_date=day, versions=versions, versions_complete=True, calendar_rules=rule_tuple,
                calendar_complete=True, source=VersionedWeeklyEntry(scope, frozen.revision.get('plan_id'),
                frozen.revision.get('version_no_snapshot'), weekly), slots=slots,
                origin_mapping=EntryOriginMapping(weekly.entry_id, cal.teaching_date,
                    EntryAnchor(origin.get('origin_entry_id'), origin.get('origin_date_snapshot'))),
                school_timezone=calendar.school_timezone_snapshot, include_cancelled=True)[0]
            duties = tuple(sorted({(r.get('teacher_id'), r.get('teacher_role_code_snapshot')) for r in teachers_by_offering.get(entry.get('offering_id'),())
                if r.get('valid_from_snapshot') <= day
                and (r.get('valid_to_snapshot') is None or day < r.get('valid_to_snapshot'))}, key=lambda p:(p[0].int,p[1])))
            if cal.is_cancelled:
                duties = ()
            elif not any(role == 'lead' for _, role in duties):
                error = Error(f'开课计划（{entry.get("offering_id")}）在{day.isoformat()}没有有效主讲任课；'
                    '请核对生效起日和任课有效期（结束日期当天已失效）',
                    reason_key='missing_lead_teacher_coverage')
                error.offering_id = entry.get('offering_id')
                raise error
            result.append(ActualOccurrence(candidate.identity.occurrence_key, None, app.id, request_id,
                weekly.entry_id, entry.get('offering_id'), entry.get('course_id'), app.class_id,
                entry.get('room_id'), day, candidate.starts_at, candidate.ends_at, duties,
                candidate.scheduled_teaching_periods, 'cancelled' if cal.is_cancelled else 'regular', candidate,
                entry.get('joint_group_no_snapshot'),entry.get('delivery_mode_code_snapshot'),
                entry.get('class_major_id')))
            if len(result) > MAX_PROJECTED:
                raise Error('实际课次数量超过单次处理上限', 409, 'schedule_limit_exceeded')
    # A teaching-template replacement can consume an explicitly cancelled
    # original day. It is one logical occurrence, with the calendar exception
    # retained as evidence, never an additional lesson or duplicate stable key.
    unique = {}
    for item in result:
        previous = unique.get(item.occurrence_key)
        if previous is not None:
            if previous.kind != 'cancelled' and item.kind != 'cancelled':
                raise Error('校历将同一模板课次执行两次，请明确取消原日')
            if item.kind == 'cancelled':
                continue
        unique[item.occurrence_key] = item
    return list(unique.values())


async def _base(session, user, org_id):
    frames = await load_frames(session, user, org_id)
    projected = [item for frame in frames for item in project_frame(frame)]
    if len(projected) > MAX_PROJECTED:
        raise Error('实际课次数量超过单次处理上限', 409, 'schedule_limit_exceeded')
    return frames, projected


async def _apply_change(session, user, change, source, frame, *, selected_slots, validate_current=False):
    request, frozen, calendar, days, app, effect = frame
    if source.kind != 'regular':
        raise Error('已取消或已变更课次不能串链变更')
    kind = change.change_kind_code
    if kind == 'cancelled':
        return replace(source, kind='cancelled', duties=(), scheduled_teaching_periods=0)
    if kind == 'self_study':
        scope = ScheduleVersionScope(request.org_id,app.term_id,app.id)
        duties = tuple(TeacherDuty(t,r) for t,r in source.duties)
        project_approved_self_study(scope=scope,
            term_start=frozen.revision.get('term_start_date_snapshot'),
            term_end=frozen.revision.get('term_end_date_snapshot'),
            roster=OccurrenceTeacherRoster(scope,source.source,source.offering_id,source.course_id,duties),
            roster_complete=True, changes=(ApprovedOccurrenceSelfStudy(scope,change.id,source.entry_id,
                source.source.version,source.source.identity,source.execution_date,source.offering_id,
                source.course_id,next(d for d in duties if d.role=='lead'),change.reason),),changes_complete=True)
        return replace(source, kind='self_study', duties=(), scheduled_teaching_periods=0)
    if kind == 'substitute':
        old = (change.replaced_teacher_id, change.teacher_role_code)
        if old not in source.duties or change.target_teacher_id == change.replaced_teacher_id:
            raise Error('代课必须明确被替换的原教师及职责')
        if validate_current:
            await validate_teacher_schedule_at(session, current_user=user, permission_key=READ,
                org_id=request.org_id, teacher_id=change.target_teacher_id, course_id=source.course_id,
                business_date=source.execution_date, usage='substitution')
        duties = tuple((change.target_teacher_id, role) if (teacher,role)==old else (teacher,role)
                       for teacher,role in source.duties)
        if len(set(duties)) != len(duties):
            raise Error('代课后教师职责重复')
        return replace(source, kind='substituted', duties=duties)
    if kind not in {'move', 'extra'} or change.target_date is None:
        raise Error('课次变更类型或目标日期无效')
    if not effect.valid_from <= change.target_date or (effect.valid_to is not None and change.target_date >= effect.valid_to):
        raise Error('目标日不在本批准版本生效区间，请基于目标日有效版本重新申请')
    slots = _slots(frozen)
    ids = tuple(s.slot_id for s in sorted(selected_slots, key=lambda s:s.sort_no))
    ordered = sorted((s for s in slots if s.is_schedulable),key=lambda s:(s.start_time,s.sort_no))
    begin = next((i for i,s in enumerate(ordered) if ids and s.slot_id==ids[0]),None)
    if (begin is None or len(ids) != len(source.source.occupied_slot_ids)
            or ids != tuple(s.slot_id for s in ordered[begin:begin+len(ids)])):
        raise Error('目标必须选择完整且连续的冻结节次')
    scope = ScheduleVersionScope(request.org_id, app.term_id, app.id)
    rules = tuple(CalendarDayRule(scope,d.id,d.occurrence_date,d.action_code,d.teaching_date,d.reason)
                  for d in days if d.occurrence_date==change.target_date)
    start,end = frozen.revision.get('term_start_date_snapshot'),frozen.revision.get('term_end_date_snapshot')
    target_cal = resolve_calendar_day(scope=scope,term_start=start,term_end=end,
        occurrence_date=change.target_date,rules=rules,coverage_complete=True)
    if target_cal.is_cancelled:
        raise Error('目标日已停课，不能迁入或补课')
    # Reuse the complete move projection's time/calendar/slot validation.
    moved = project_approved_move(scope=scope,term_start=start,term_end=end,
        source=source.source,moves=(ApprovedOccurrenceMove(scope,change.id,source.entry_id,
        source.source.version,source.source.identity,source.execution_date,change.target_date,ids[0],change.reason),),
        moves_complete=True,
        target_slots=slots,target_calendar_rules=rules,target_calendar_complete=True,
        school_timezone=calendar.school_timezone_snapshot)
    if validate_current:
        for teacher,_ in source.duties:
            await validate_teacher_schedule_at(session,current_user=user,permission_key=READ,
                org_id=request.org_id,teacher_id=teacher,course_id=source.course_id,
                business_date=change.target_date,usage='regular')
        if change.target_room_id is not None:
            from .models import EduRoom
            rooms=await rows(session,user,request.org_id,EduRoom,equals={'id':change.target_room_id,'is_active':True})
            if len(rooms)!=1 or rooms[0].deleted_at is not None:
                raise Error('目标场地不存在、停用或不在授权范围')
    key,related = source.occurrence_key,source.related_occurrence_key
    if kind=='extra':
        origin=source.source.identity.occurrence_key.split(':')
        identity=build_extra_identity(source_id=change.id,origin_date=change.target_date,
            related_origin=EntryAnchor(UUID(origin[1]),date.fromisoformat(origin[2])))
        key,related=identity.occurrence_key,identity.related_occurrence_key
    return replace(source,occurrence_key=key,related_occurrence_key=related,kind='extra' if kind=='extra' else 'moved',
        execution_date=change.target_date,starts_at=moved.starts_at,ends_at=moved.ends_at,
        room_id=change.target_room_id if change.target_room_id is not None else source.room_id,
        scheduled_teaching_periods=moved.scheduled_teaching_periods)


async def _project(session, user, org_id, *, extra_changes=(), exclude_request=None, validate_current=False, date_window=None):
    frames = await load_frames(session,user,org_id)
    frame_by_request={f[0].id:f for f in frames}
    changes=await repo.approved_changes(session,user,READ,org_id,
        applicability_ids={f[4].id for f in frames}) if frames else ()
    # 保留全部批准变更的证据，跨窗调课仍需原日及目标日；只合并数据库往返。
    requests = {r.id:r for r in await _batch_rows(session,user,org_id,Request,
        'id',[c.request_id for c in (*changes,*extra_changes)])}
    change_counts=defaultdict(int)
    for change in changes:
        change_counts[_required(requests,change.request_id).applicability_id]+=1
    if any(count>10000 for count in change_counts.values()):
        raise Error('变更来源数量超过处理上限')
    changes=[c for c in changes if c.request_id!=exclude_request]+list(extra_changes)
    workflows = await repo.workflows(session,org_id,{r.wf_instance_id for r in requests.values() if r.wf_instance_id})
    selected_slots = _grouped(await _batch_rows(session,user,org_id,ChangeSlot,
        'change_id',[c.id for c in changes if c.change_kind_code in {'move','extra'}]),'change_id')
    execution_dates=None
    if date_window is not None:
        begin,end=date_window
        execution_dates={begin+timedelta(days=i) for i in range((end-begin).days+1)}
        # 保留所有批准变更的原日/目标日和校历例外的执行日/模板日，
        # 跨窗调课、停课调休去重及批准来源复验仍使用完整证据。
        for change in changes:
            execution_dates.add(change.source_date)
            if change.target_date is not None:execution_dates.add(change.target_date)
        for frame in frames:
            for rule in frame[3]:
                execution_dates.add(rule.occurrence_date)
                if rule.teaching_date is not None:execution_dates.add(rule.teaching_date)
    projected=[item for frame in frames for item in project_frame(frame,execution_dates=execution_dates)]
    if len(projected)>MAX_PROJECTED:
        raise Error('实际课次数量超过单次处理上限',409,'schedule_limit_exceeded')
    used=set()
    for change in changes:
        request=_required(requests,change.request_id)
        if change not in extra_changes:
            wf=workflows.get(request.wf_instance_id)
            if (request.request_kind_key!='change' or request.status_code!='approved' or wf is None
                    or wf.status_code!='completed' or wf.business_type_code!=lifecycle.BUSINESS_TYPE
                    or wf.business_id!=request.id or wf.org_id!=org_id or wf.started_by!=request.submitted_by):
                raise Error('变更缺少对应的真实流程批准证据')
        candidates=[(i,r) for i,r in enumerate(projected) if r.applicability_id==request.applicability_id
                    and r.entry_id==change.entry_id and r.kind!='extra'
                    and r.source.calendar.occurrence_date==change.source_date]
        if len(candidates)!=1:
            if not candidates and change not in extra_changes:
                baseline=await read_schedule_plan_snapshot(session,current_user=user,org_id=org_id,
                    snapshot_id=request.snapshot_id)
                matching=[f for f in frames if f[4].id==request.applicability_id
                    and f[0].snapshot_id==request.snapshot_id and f[0].calendar_revision_id==request.calendar_revision_id]
                if (any(e.get('entry_id')==change.entry_id for e in baseline.entries)
                        and not any(f[5].valid_from<=change.source_date
                            and (f[5].valid_to is None or change.source_date<f[5].valid_to) for f in matching)):
                    # A later real withdrawal/replacement closes this version.
                    # Keep its approved change as history, never apply to a new baseline.
                    continue
            raise Error('变更原课次缺失或不唯一；请刷新有效版本')
        index,source=candidates[0]
        token=(request.applicability_id,change.entry_id,change.source_date)
        if change.change_kind_code!='extra' and token in used:
            raise Error('同一课次存在多项批准变更，不能按优先级覆盖')
        if change.change_kind_code!='extra':
            used.add(token)
        if source.source_request_id not in frame_by_request:
            raise Error('变更原课次没有真实批准版本')
        frame=frame_by_request[source.source_request_id]
        if frame[0].snapshot_id!=request.snapshot_id or frame[0].calendar_revision_id!=request.calendar_revision_id:
            raise Error('变更申请的冻结基线已过期')
        if change not in extra_changes and change.change_kind_code in {'move','extra'}:
            effect=frame[5]
            if change.target_date is None:
                raise Error('批准变更缺少目标日期')
            if (change.target_date<effect.valid_from or
                    (effect.valid_to is not None and change.target_date>=effect.valid_to)):
                if change.change_kind_code=='move':
                    projected.pop(index)
                continue
        applied=await _apply_change(session,user,change,source,frame,
            validate_current=validate_current and change.request_id==exclude_request,
            selected_slots=selected_slots.get(change.id,()))
        if change.change_kind_code=='extra':
            projected.append(applied)
        else:
            projected[index]=applied
    keys=set()
    for item in projected:
        if item.occurrence_key in keys:
            raise Error('真实课次身份重复，不能重复计量')
        keys.add(item.occurrence_key)
    return projected


def check_conflicts(items, parallel_sports_pairs=()):
    active=sorted((r for r in items if r.kind!='cancelled'),key=lambda r:r.starts_at)
    for i,left in enumerate(active):
        for right in active[i+1:]:
            if right.starts_at>=left.ends_at:
                break
            shared={d[0] for d in left.duties}&{d[0] for d in right.duties}
            synchronized=(left.joint_group_no and left.joint_group_no==right.joint_group_no
                and left.course_id==right.course_id and left.delivery_mode==right.delivery_mode
                and left.starts_at==right.starts_at and left.ends_at==right.ends_at
                and {t for t,r in left.duties if r=='lead'}=={t for t,r in right.duties if r=='lead'}
                and any(r=='lead' for _,r in left.duties))
            physical=synchronized and left.delivery_mode=='offline' and left.room_id==right.room_id
            allowed_shared=({t for t,r in left.duties if r=='lead'} if synchronized
                and left.delivery_mode=='online_joint' else set(t for t,_ in left.duties) if physical else set())
            same_class=(left.class_id==right.class_id and
                (left.class_major_id is None or right.class_major_id is None
                 or left.class_major_id==right.class_major_id))
            shared_playground=((left.course_id,left.room_id) in parallel_sports_pairs and (right.course_id,right.room_id) in parallel_sports_pairs)
            same_resource=(same_class
                or (left.room_id is not None and left.room_id==right.room_id and not physical and not shared_playground)
                or bool(shared-allowed_shared))
            if same_resource:
                raise Error('实际课次的班级、教师或场地发生时间冲突',409,'schedule_resource_conflict')


async def require_approved_class_schedule(session, *, current_user, org_id, term_id,
                                          class_id, execution_date, school_timezone):
    """验证具体班级当日唯一批准范围；停课/无课日也须有真实版本依据。

    只证明该班级与学期的批准覆盖，不证明全学校发布或考生名单完整。
    资源消费者仍须查询全组织批准资源及核对未纳管的旧发布来源。
    """
    await _authorize(current_user, org_id, (READ,))
    if (type(execution_date) is not date or not isinstance(term_id, UUID)
            or not isinstance(class_id, UUID) or not isinstance(school_timezone, str)):
        raise Error('请提供明确班级、学期、日期及学校时区', 422, 'invalid_query')
    with session.no_autoflush:
        frames = await load_frames(session, current_user, org_id)
        applicable = [frame for frame in frames
            if frame[4].class_id == class_id and frame[4].term_id == term_id
            and frame[4].class_major_id is None
            and frame[4].valid_from <= execution_date
            and (frame[4].valid_to is None or execution_date < frame[4].valid_to)
            and frame[1].revision.get('term_start_date_snapshot') <= execution_date
            <= frame[1].revision.get('term_end_date_snapshot')
            and frame[5].valid_from <= execution_date
            and (frame[5].valid_to is None or execution_date < frame[5].valid_to)]
        if len(applicable) != 1:
            raise Error('考试班级当日缺少唯一批准课表范围，请先核对发布及生效日期',
                        409, 'exam_schedule_coverage_missing')
        if applicable[0][2].school_timezone_snapshot != school_timezone:
            raise Error('考试学校时区与批准课表不一致，请核对后重试',
                        409, 'exam_schedule_timezone_mismatch')


async def query_actual_occurrences(session, *, current_user, org_id, date_from, date_to,
                                   class_id=None, teacher_id=None, room_id=None, include_cancelled=False):
    user=current_user
    await _authorize(user,org_id,(READ,))
    if (type(date_from) is not date or type(date_to) is not date or date_to<date_from
            or (date_to-date_from).days>120 or type(include_cancelled) is not bool
            or any(v is not None and not isinstance(v,UUID) for v in (class_id,teacher_id,room_id))):
        raise Error('请提供明确的最多121日日期窗及合法资源ID',422,'invalid_query')
    with session.no_autoflush:
        projected=await _project(session,user,org_id,date_window=(date_from,date_to))
        from .exam_register_calendar import events,cancel_occurrences
        projected=cancel_occurrences(projected,await events(session,org_id,date_from,date_to))
        result=tuple(r for r in projected if date_from<=r.execution_date<=date_to
            and (include_cancelled or r.kind!='cancelled') and (class_id is None or r.class_id==class_id)
            and (teacher_id is None or any(t==teacher_id for t,_ in r.duties))
            and (room_id is None or r.room_id==room_id))
        if len(result)>10000:
            raise Error('查询结果过多，请缩小日期或资源范围',409,'schedule_limit_exceeded')
        return tuple(sorted(result,key=lambda r:(r.starts_at,r.occurrence_key)))


@lifecycle.atomic
async def submit_occurrence_change(session, *, current_user, org_id, source_request_id, request_key, changes:tuple):
    user=current_user
    await _authorize(user,org_id,(READ,WRITE))
    source_request=await one(session,user,org_id,Request,source_request_id,lock=False)
    if source_request.status_code!='approved' or source_request.request_kind_key!='schedule':
        raise Error('请基于已批准课表申请变更')
    if type(changes) is not tuple or not 1<=len(changes)<=2 or not isinstance(request_key,UUID):
        raise Error('一次申请支持一项变更或互换两侧',422,'invalid_change')
    frozen=await read_schedule_plan_snapshot(session,current_user=user,org_id=org_id,snapshot_id=source_request.snapshot_id)
    from .schedule_release_repository import repository as release_repo
    await release_repo.lock_term(session,user,org_id,frozen.revision.get('term_id'),WRITE)
    source_request=await one(session,user,org_id,Request,source_request_id)
    old=await rows(session,user,org_id,Request,equals={'request_key':request_key},lock=True)
    if old:
        previous=old[0]
        stored=await rows(session,user,org_id,Change,equals={'request_id':previous.id})
        def canonical(values):
            return tuple((k, values.get(k)) for k in ('entry_id','source_date','change_kind_code','reason',
                'target_date','target_room_id','replaced_teacher_id','target_teacher_id','teacher_role_code','target_slot_ids'))
        expected=[]
        for item in stored:
            selected=await rows(session,user,org_id,ChangeSlot,equals={'change_id':item.id})
            values={k:getattr(item,k) for k in ('entry_id','source_date','change_kind_code','reason',
                'target_date','target_room_id','replaced_teacher_id','target_teacher_id','teacher_role_code')}
            values['target_slot_ids']=tuple(s.slot_id for s in sorted(selected,key=lambda s:s.sort_no))
            expected.append(canonical(values))
        incoming=[canonical({**dict(c),'target_slot_ids':dict(c).get('target_slot_ids',())}) for c in changes]
        if (previous.submitted_by!=user.user_id or previous.request_kind_key!='change'
                or previous.snapshot_id!=source_request.snapshot_id
                or previous.calendar_revision_id!=source_request.calendar_revision_id
                or previous.applicability_id!=source_request.applicability_id
                or sorted(expected,key=str)!=sorted(incoming,key=str)):
            raise Error('幂等键已用于不同变更内容',409,'request_key_conflict')
        return previous
    request=await repo.add(session,Request(org_id=org_id,request_key=request_key,request_kind_key='change',
        snapshot_id=source_request.snapshot_id,calendar_revision_id=source_request.calendar_revision_id,
        applicability_id=source_request.applicability_id,valid_from=source_request.valid_from,
        valid_to=source_request.valid_to,status_code='pending',submitted_by=user.user_id,
        created_by=user.user_id,updated_by=user.user_id))
    today=utc_now().astimezone(ZoneInfo(frozen.header.get('school_timezone_snapshot'))).date()
    for item in changes:
        values=dict(item)
        slots=values.pop('target_slot_ids',())
        required={'entry_id','source_date','change_kind_code','reason'}
        allowed=required|{'target_date','target_room_id','replaced_teacher_id','target_teacher_id','teacher_role_code'}
        if (not required<=set(values) or not set(values)<=allowed or type(values['source_date']) is not date
                or not values['reason'] or len(values['reason'])>2000
                or values['change_kind_code'] not in {'move','extra','substitute','self_study','cancelled'}
                or type(slots) is not tuple or len(slots)>200):
            raise Error('课次变更字段无效',422,'invalid_change')
        kind=values['change_kind_code']
        if (not isinstance(values['entry_id'],UUID)
                or values['entry_id'] not in {e.get('entry_id') for e in frozen.entries}
                or any(not isinstance(s,UUID) for s in slots) or len(set(slots))!=len(slots)
                or not set(slots)<={s.get('slot_id') for s in frozen.slots}
                or values.get('teacher_role_code') not in {None,'lead','assistant'}):
            raise Error('原条目、节次或教师职责不在冻结安排内',422,'invalid_change')
        from .schedule_snapshot_repository import repository as source_repo
        from .models import EduTeacher,EduRoom
        for field,model in (('target_teacher_id',EduTeacher),('replaced_teacher_id',EduTeacher),('target_room_id',EduRoom)):
            reference=values.get(field)
            if reference is not None:
                found=await source_repo.rows(session,user,(READ,),org_id,model,
                    equals={'id':reference,**({'is_active':True} if field!='replaced_teacher_id' else {})},limit=2)
                if len(found)!=1:
                    raise Error('目标或原资源不可用，或不在授权组织范围',422,'invalid_change')
        if kind!='extra' and values['source_date']<today:
            raise Error('已发生的课次不能被计划变更覆盖')
        if kind in {'move','extra'} and (type(values.get('target_date')) is not date or values['target_date']<today or not slots):
            raise Error('调课或补课须指定今日或未来的目标日期及完整节次')
        if kind not in {'move','extra'} and (slots or values.get('target_date') is not None or values.get('target_room_id') is not None):
            raise Error('本变更类型不能附带调课目标')
        if kind=='substitute' and any(values.get(k) is None for k in ('replaced_teacher_id','target_teacher_id','teacher_role_code')):
            raise Error('代课必须明确原教师、代课教师和职责')
        if kind!='substitute' and any(values.get(k) is not None for k in ('replaced_teacher_id','target_teacher_id','teacher_role_code')):
            raise Error('非代课变更不能附带教师替换')
        change=await repo.add(session,Change(org_id=org_id,request_id=request.id,**values,
            created_by=user.user_id,updated_by=user.user_id))
        for order,slot_id in enumerate(slots,1):
            await repo.add(session,ChangeSlot(org_id=org_id,change_id=change.id,slot_id=slot_id,sort_no=order,
                created_by=user.user_id,updated_by=user.user_id))
    if len(changes)==2 and (any(c['change_kind_code']!='move' for c in changes)
            or changes[0]['target_date']!=changes[1]['source_date']
            or changes[1]['target_date']!=changes[0]['source_date']):
        raise Error('互换两侧必须完整且目标日期相互对应')
    await validate_change_approval(session,user,request)
    return await lifecycle._start(session,user,request)


async def validate_change_approval(session,user,request):
    frozen=await read_schedule_plan_snapshot(session,current_user=user,org_id=request.org_id,snapshot_id=request.snapshot_id)
    await one(session,user,request.org_id,Applicability,request.applicability_id)
    changes=await rows(session,user,request.org_id,Change,equals={'request_id':request.id})
    if not changes:
        raise Error('课次变更没有真实明细')
    if len(changes)==2:
        _,base=await _base(session,user,request.org_id)
        originals=[]
        for change in changes:
            matches=[r for r in base if r.applicability_id==request.applicability_id
                and r.entry_id==change.entry_id and r.execution_date==change.source_date]
            if len(matches)!=1:
                raise Error('互换两侧须各有唯一、未变更的原课次')
            originals.append(matches[0])
        for i,change in enumerate(changes):
            other=originals[1-i]
            selected=await rows(session,user,request.org_id,ChangeSlot,equals={'change_id':change.id})
            ids=tuple(s.slot_id for s in sorted(selected,key=lambda s:s.sort_no))
            if (change.change_kind_code!='move' or change.target_date!=other.execution_date
                    or ids!=other.source.occupied_slot_ids
                    or (change.target_room_id if change.target_room_id is not None else originals[i].room_id)!=other.room_id):
                raise Error('互换两侧的目标日期、完整节次和场地必须互相对应')
    today=utc_now().astimezone(ZoneInfo(frozen.header.get('school_timezone_snapshot'))).date()
    if any((c.change_kind_code!='extra' and c.source_date<today)
           or (c.target_date is not None and c.target_date<today) for c in changes):
        raise Error('审批时课次已发生，请重新提交未来安排')
    projected=await _project(session,user,request.org_id,extra_changes=changes,
        exclude_request=request.id,validate_current=True)
    from .timetable_repository import timetable_repository
    check_conflicts(projected,await timetable_repository.parallel_sports_pairs(session,user,request.org_id,projected))


async def validate_schedule_approval(session,user,request):
    """公共流程事务中复核完整生效图；异常由拥有者回滚整个审批。"""
    projected=await _project(session,user,request.org_id)
    from .timetable_repository import timetable_repository
    check_conflicts(projected,await timetable_repository.parallel_sports_pairs(session,user,request.org_id,projected))
    for item in projected:
        if item.source_request_id==request.id and item.kind!='cancelled':
            for teacher,_ in item.duties:
                await validate_teacher_schedule_at(session,current_user=user,permission_key=READ,
                    org_id=request.org_id,teacher_id=teacher,course_id=item.course_id,
                    business_date=item.execution_date,usage='regular')


@dataclass(frozen=True)
class ScheduleResourceUsage:
    """批准课次的最小资源投影；时间为课次起止包络，不代表授课事实。"""

    occurrence_key: str
    execution_date: date
    starts_at: datetime
    ends_at: datetime
    class_id: UUID
    room_id: UUID | None
    teacher_ids: tuple[UUID, ...]
    kind: str


async def query_schedule_resource_usage(session, *, current_user, org_id, date_from, date_to):
    """供排考等消费者显式读取；完整组织、最多121日，无旧周模板回退。

    沿用实际课次的带时区时间包络（含课次内部休息），消费者须明确其
    预约策略。自习保留班级与场地，停课无占用；空结果仅表示批准源中
    没有活动课次，不证明已发布所有班级或具备考试名单/考生冲突覆盖。
    调用者负责自身动作权限，本入口仍要求真实课表查看授权。
    """
    await _authorize(current_user, org_id, (READ,))
    if (type(date_from) is not date or type(date_to) is not date
            or date_to < date_from or (date_to - date_from).days > 120):
        raise Error('请提供明确的最多121日日期窗', 422, 'invalid_query')
    with session.no_autoflush:
        if not await repo.ready(session):
            raise Error('课表发布结构尚未就绪，请管理员检查并更新当前租户数据库',
                        409, 'schedule_migration_required')
        from .schedule_release_service import legacy_notice
        if await legacy_notice(session, current_user, org_id, date_from, date_to, require_complete=True):
            raise Error('所选日期包含缺少批准课次来源的旧版课表，不能据此确认资源空闲；'
                        '请先完成新版发布或使用原排考流程核对',
                        409, 'legacy_schedule_source_missing')
        actual = await query_actual_occurrences(session, current_user=current_user,
            org_id=org_id, date_from=date_from, date_to=date_to)
        return tuple(ScheduleResourceUsage(r.occurrence_key, r.execution_date,
            r.starts_at, r.ends_at, r.class_id, r.room_id,
            tuple(sorted({teacher for teacher, _ in r.duties}, key=lambda value: value.int)),
            r.kind) for r in actual)
