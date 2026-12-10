"""已提交审批的本地可靠待发任务；读取/确认复用公共站内信。"""

from dataclasses import dataclass
from contextlib import asynccontextmanager
from contextvars import ContextVar
from datetime import date
from uuid import UUID

from app.modules.notification_center.service import notify, resolve_scene_recipients
from app.modules.notification_center.scene_policies import register_scene_policies
from . import schedule_lifecycle_service as lifecycle
from .schedule_lifecycle_service import rows,one,repo,Request,Notice,Applicability
from .schedule_snapshot_service import READ,_authorize,read_schedule_plan_snapshot

# The plugin owns this critical scene. Reuse the existing public policy
# extension so an approval requiring confirmation always has an in-app inbox.
register_scene_policies({'education.schedule.version'}, set(), None)

_batch = ContextVar('schedule_notice_batch', default=None)


@asynccontextmanager
async def batch_schedule_updates(session, *, org_id, business_type, business_id, event_key, actor_id, title,
                                 observer_scene_key=None):
    """同一业务事务按收件人合并明细；每人仅收到一条，且不暴露其他班级明细。"""
    if _batch.get() is not None:
        yield
        return
    pending = {'recipients': {}, 'lines': []}
    token = _batch.set(pending)
    try:
        yield
    finally:
        _batch.reset(token)
    if observer_scene_key and pending['lines']:
        observers = await resolve_scene_recipients(session, scene_key=observer_scene_key, org_id=org_id)
        for observer in observers:
            pending['recipients'][observer] = pending['lines']
    groups = {}
    for recipient, lines in pending['recipients'].items():
        groups.setdefault(tuple(dict.fromkeys(lines)), []).append(recipient)
    if pending['lines'] and not groups:
        groups[tuple(dict.fromkeys(pending['lines']))] = []
    for index, (lines, recipients) in enumerate(sorted(groups.items(), key=lambda item: item[0])):
        await send_schedule_update(session, org_id=org_id, recipients=recipients,
            business_type=business_type, business_id=business_id, event_key=f'{event_key}:group:{index}',
            actor_id=actor_id, title=title, content='\n'.join(lines))


@dataclass(frozen=True)
class _NoticeOccurrence:
    class_id: UUID
    execution_date: date
    duties: tuple


async def notice_occurrences(session, *, user, org_id, day, actual):
    """旧版课表尚无正式课次记录时，同样从共享日期投影确定通知范围。"""
    if actual:
        return actual
    from .teacher_lesson_calendar_service import _Read, _read
    from .timetable_service import timetable_service
    await _authorize(user, org_id, (READ, lifecycle.APPROVE))
    token = _read.set(_Read(user, user.tenant_schema, org_id, UUID(int=0), 'school', org_id))
    try:
        payload = await timetable_service.published_daily_timetable(
            day, 'school', str(org_id), user, requested_org_id=org_id, session=session)
    finally:
        _read.reset(token)
    return tuple(_NoticeOccurrence(UUID(row['class_id']), day, tuple(
        (UUID(row[key]), role) for key, role in (('lead_teacher_id', 'lead'), ('assistant_teacher_id', 'assistant'))
        if row.get(key))) for row in payload.get('lessons', []))


async def send_schedule_update(session, *, org_id, recipients, business_type, business_id,
                               event_key, actor_id, title, content, redirect_url='/education/timetable-query'):
    """只通知本次已定位的有效账号；空收件人保留零收件审计，不伪造送达。"""
    recipients = sorted(set(recipients), key=str)
    pending = _batch.get()
    if pending is not None:
        pending['lines'].append(content)
        for recipient in recipients:
            pending['recipients'].setdefault(recipient, []).append(content)
        return None
    return await notify(session, scene_key='education.schedule.version', recipients=recipients,
        recipient_limit=recipients, actors={'affected': recipients},
        business_type_code=business_type, business_id=business_id, org_id=org_id,
        event_key=event_key, source_module_code='education', created_by=actor_id,
        requires_confirmation=True, record_without_recipients=True,
        payload={'title': title, 'content': content}, redirect_url=redirect_url)


async def notify_calendar_adjustment(session, *, adjustment, days, before, after, actor_id):
    """学校日期审批后通知变更前后实际任课教师及关联班级；取消课次也保留原教师。"""
    async with batch_schedule_updates(session, org_id=adjustment.org_id,
        business_type='education_calendar_adjustment', business_id=adjustment.id,
        event_key=f'calendar:{adjustment.id}:approved', actor_id=actor_id, title='学校课表安排已调整'):
        await _notify_calendar_adjustment_items(session, adjustment=adjustment, days=days,
            before=before, after=after, actor_id=actor_id)


async def _notify_calendar_adjustment_items(session, *, adjustment, days, before, after, actor_id):
    affected = {d.occurrence_date: d for d in days}
    groups = {}
    for occurrence in (*before, *after):
        if occurrence.execution_date not in affected:
            continue
        teachers = groups.setdefault((occurrence.class_id, occurrence.execution_date), set())
        teachers.update(teacher for teacher, _ in occurrence.duties)
    for (class_id, day), teachers in sorted(groups.items(), key=lambda item: tuple(map(str, item[0]))):
        recipients, _ = await repo.notice_recipients(session, adjustment.org_id, class_id, teachers, day)
        change = affected[day]
        action = ('停课' if change.action_code == 'cancelled' else
                  '恢复正常上课' if change.teaching_date == day else f'调休，上{change.teaching_date}的课')
        await send_schedule_update(session, org_id=adjustment.org_id, recipients=recipients,
            business_type='education_calendar_adjustment', business_id=adjustment.id,
            event_key=f'calendar:{adjustment.id}:{class_id}:{day}', actor_id=actor_id,
            title=f'{day}学校课表安排已调整', content=f'{day}：{action}。教师、班级和教室课表已更新，请查看最新课表。')


async def notify_legacy_schedule_change(session, change, context, entry_map, actor_id):
    """现行调代课管理的批准结果，覆盖调出/调入双方班级及任课教师。"""
    groups = {}
    for entry_id, day in ((change.original_entry_id, change.original_date),
                          (change.target_entry_id, change.target_date)):
        entry = entry_map.get(entry_id)
        offering = context.offerings.get(entry.offering_id) if entry else None
        if offering is None or day is None:
            continue
        teachers = groups.setdefault((offering.class_id, day), set())
        teachers.update(t for t in (context.lead_of(offering.id), context.assistant_of(offering.id),
                                    change.applicant_teacher_id, change.counterpart_teacher_id) if t)
    label = {'swap': '调课', 'substitute': '代课', 'self_study': '改自习'}.get(change.change_type_code, '课表变更')
    for (class_id, day), teachers in sorted(groups.items(), key=lambda item: tuple(map(str, item[0]))):
        recipients, _ = await repo.notice_recipients(session, change.org_id, class_id, teachers, day)
        klass = context.classes.get(class_id)
        class_name = klass.class_name if klass else '关联班级'
        course_names = list(dict.fromkeys(
            context.courses[offering.course_id].course_name
            for entry_id in (change.original_entry_id, change.target_entry_id)
            if (entry := entry_map.get(entry_id)) is not None
            and (offering := context.offerings.get(entry.offering_id)) is not None
            and offering.class_id == class_id
            and offering.course_id in context.courses))
        entry = next((entry_map[identity] for identity, on_date in (
            (change.original_entry_id, change.original_date), (change.target_entry_id, change.target_date))
            if identity in entry_map and on_date == day
            and context.offerings[entry_map[identity].offering_id].class_id == class_id), None)
        slot = context.slots.get(entry.start_slot_id) if entry else None
        at = slot.start_time.strftime('%H:%M') if slot and slot.start_time else ''
        await send_schedule_update(session, org_id=change.org_id, recipients=recipients,
            business_type='edu_sched_change', business_id=change.id,
            event_key=f'change:{change.id}:{class_id}:{day}', actor_id=actor_id,
            title=f'{class_name}{label}已生效',
            content=f'{day} {at} {class_name} · {"、".join(course_names)}：{label}已批准，请查看最新课表。')


async def _schedule_notice_recipients(session, user, org_id, job):
    request=await one(session,user,org_id,Request,job.request_id)
    permission=lifecycle.APPROVE
    if job.event_key.endswith(':published') and request.submitted_by==user.user_id:
        from .schedule_lifecycle_models import EduScheduleRelease, EduScheduleReleaseItem
        if await repo.available(session,'edu_sched_release_item'):
            links=await rows(session,user,org_id,EduScheduleReleaseItem,equals={'request_id':request.id})
            if len(links)==1:
                release=await one(session,user,org_id,EduScheduleRelease,links[0].release_id)
                if (release.decision_kind_key=='initial' and release.status_code=='approved'
                        and release.decided_by==user.user_id):
                    permission=lifecycle.WRITE
    await _authorize(user,org_id,(READ,permission))
    frozen=await read_schedule_plan_snapshot(session,current_user=user,org_id=org_id,snapshot_id=request.snapshot_id)
    app=await one(session,user,org_id,Applicability,request.applicability_id)
    offers={e.get('offering_id') for e in frozen.entries if e.get('class_id')==app.class_id
            and (app.class_major_id is None or e.get('class_major_id')==app.class_major_id)}
    teachers={r.get('teacher_id') for r in frozen.teachers if r.get('offering_id') in offers
              and r.get('valid_from_snapshot') <= frozen.revision.get('term_end_date_snapshot')
              and (r.get('valid_to_snapshot') is None or r.get('valid_to_snapshot')>request.valid_from)}
    # Change notices additionally include the actual replacement teacher.
    from .schedule_lifecycle_models import EduScheduleOccurrenceChange
    changes=await rows(session,user,org_id,EduScheduleOccurrenceChange,equals={'request_id':request.id})
    teachers.update(c.target_teacher_id for c in changes if c.target_teacher_id is not None)
    if changes:
        # A swap/move can cross a class/guardian relationship boundary. Include
        # both real source and target days instead of only the earliest day.
        dates={c.source_date for c in changes}|{c.target_date for c in changes if c.target_date is not None}
        source_offers={e.get('entry_id'):e.get('offering_id') for e in frozen.entries}
        teachers={r.get('teacher_id') for c in changes for r in frozen.teachers
            if r.get('offering_id')==source_offers.get(c.entry_id)
            and r.get('valid_from_snapshot')<=c.source_date
            and (r.get('valid_to_snapshot') is None or c.source_date<r.get('valid_to_snapshot'))}
        teachers.update(c.target_teacher_id for c in changes if c.target_teacher_id is not None)
    else:
        from datetime import date
        dates={date.fromisoformat(job.event_key.rsplit(':',1)[1])
            if ':withdrawn:' in job.event_key else request.valid_from}
    recipients=set()
    for day in sorted(dates):
        at_day,_=await repo.notice_recipients(session,org_id,app.class_id,teachers,day)
        recipients.update(at_day)
    return request, recipients


async def deliver_schedule_notice(session, *, current_user, org_id, job_id):
    user = current_user
    await _authorize(user, org_id, (READ,))
    job = await one(session, user, org_id, Notice, job_id)
    if job.status_code == 'sent':
        return job
    release_id, jobs = await repo.release_notice_jobs(session, user, org_id, job)
    recipients = set()
    for member in jobs:
        request, members = await _schedule_notice_recipients(session, user, org_id, member)
        recipients.update(members)
    event_key = f'schedule-release:{release_id}:{job.event_key.rsplit(":", 1)[-1]}' if release_id else job.event_key
    for member in jobs:
        member.attempt_count += 1
    try:
        async with session.begin_nested():
            result=await send_schedule_update(session,org_id=org_id,recipients=recipients,
                business_type='education_schedule_release' if release_id else lifecycle.BUSINESS_TYPE,
                business_id=release_id or request.id,event_key=event_key,
                actor_id=user.user_id,title='课表生效或课次安排变更',
                content='您关联的课表已发布或调整，请按生效日期查看课表并确认。')
        if result.notification_id and (result.created or result.skipped_reason=='duplicate_event'):
            for member in jobs:
                await repo.change(session,member,user.user_id,status_code='sent',
                    notification_id=result.notification_id,last_error_key=None)
        else:
            for member in jobs:
                await repo.change(session,member,user.user_id,status_code='needs_attention',
                    last_error_key=result.skipped_reason or 'notification_not_created')
    except Exception:
        for member in jobs:
            await repo.change(session,member,user.user_id,status_code='failed',last_error_key='notification_delivery_failed')
    return job


async def retry_pending_schedule_notices():
    """由已有按租户job机制调用；当前账号授权失效不静默放行。"""
    from app.framework.db.session import get_session_context
    from app.auth.service import build_authenticated_user
    async with get_session_context() as session:
        if not await repo.available(session,'edu_sched_notice_job'):
            return
        jobs=await repo.pending_jobs(session)
        pending=[(j.id,j.org_id,j.created_by) for j in jobs]
    for job_id,org_id,actor_id in pending:
        async with get_session_context() as session:
            identity=await repo.operator_identity(session,actor_id)
        if identity is None:
            async with get_session_context() as session:
                await repo.fail_job_operator(session,job_id)
                await session.commit()
            continue
        try:
            user=await build_authenticated_user({'sub':str(identity[0]),'tenant_id':str(identity[1])})
            async with get_session_context() as session:
                await deliver_schedule_notice(session,current_user=user,org_id=org_id,job_id=job_id)
                await session.commit()
        except Exception:
            # Bound retries and current-scope refusal remain visible to the
            # management retry endpoint. Never convert a failure into delivery.
            async with get_session_context() as session:
                await repo.fail_job_operator(session,job_id)
                await session.commit()
