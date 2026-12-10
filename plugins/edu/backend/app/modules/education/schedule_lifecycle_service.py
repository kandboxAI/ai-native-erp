"""真实校历与审批拥有者：可选新流程，不要求培养方案或自动生成开课。"""

from datetime import date, timedelta
from functools import wraps
from uuid import UUID
from zoneinfo import ZoneInfo

from app.core.exceptions import AppException
from app.framework.db.models import utc_now
from app.modules.workflow.runtime.service import workflow_runtime_service
from .schedule_snapshot_service import read_schedule_plan_snapshot, _authorize, READ, WRITE
from .schedule_lifecycle_repository import repository as repo
from .schedule_lifecycle_models import (
    EduScheduleCalendarRevision as Calendar, EduScheduleCalendarDay as Day,
    EduScheduleReviewRequest as Request, EduScheduleReviewAction as Action,
    EduScheduleOccurrenceChange as Change, EduScheduleChangeSlot as ChangeSlot,
    EduScheduleNoticeJob as Notice,
)
from .schedule_source_models import (EduScheduleApplicability as Applicability,
    EduSchedulePlanApproval as Approval, EduSchedulePlanEffectivity as Effectivity)
from .occurrence_calendar_domain import CalendarDayRule, resolve_calendar_day
from .occurrence_version_domain import ScheduleVersionScope

APPROVE = 'education:schedule:approve'
BUSINESS_TYPE = 'education_schedule_review'


class ScheduleLifecycleError(AppException):
    def __init__(self, message, code=409, reason_key='schedule_source_not_ready'):
        super().__init__(message, code)
        self.reason_key = reason_key


def atomic(fn):
    @wraps(fn)
    async def wrapper(session, *args, **kwargs):
        try:
            return await fn(session, *args, **kwargs)
        except Exception:
            await session.rollback()
            raise
    return wrapper


async def rows(session, user, org_id, model, *, permission=READ, **kwargs):
    result = await repo.rows(session, user, permission, org_id, model, **kwargs)
    if len(result) > 10000:
        raise ScheduleLifecycleError('来源数量超过单次处理上限', 409, 'schedule_limit_exceeded')
    return result


async def one(session, user, org_id, model, row_id, *, permission=READ, lock=True):
    from .teacher_lesson_calendar_service import owns_calendar_read
    if owns_calendar_read(user, org_id, (permission,)):
        lock = False
    result = await rows(session, user, org_id, model, permission=permission, equals={'id': row_id}, lock=lock)
    if len(result) != 1:
        raise ScheduleLifecycleError('课表来源不存在或无权访问', 404, 'schedule_source_unavailable')
    return result[0]


@atomic
async def create_calendar(session, *, current_user, org_id, snapshot_id, revision_no,
                          exceptions: tuple, explicitly_no_exceptions=False):
    user = current_user
    await _authorize(user, org_id, (READ, WRITE))
    frozen = await read_schedule_plan_snapshot(session, current_user=user, org_id=org_id, snapshot_id=snapshot_id)
    if (type(revision_no) is not int or revision_no < 1 or type(exceptions) is not tuple
            or len(exceptions) > 366 or type(explicitly_no_exceptions) is not bool
            or (not exceptions and not explicitly_no_exceptions)
            or (exceptions and explicitly_no_exceptions)):
        raise ScheduleLifecycleError('请明确完整校历，空例外须显式确认无例外', 422, 'invalid_calendar')
    start, end = frozen.revision.get('term_start_date_snapshot'), frozen.revision.get('term_end_date_snapshot')
    normalized = []
    seen = set()
    probe_scope = ScheduleVersionScope(org_id, frozen.revision.get('term_id'), snapshot_id)
    for item in exceptions:
        if (type(item) is not dict or set(item) != {'occurrence_date', 'action_code', 'teaching_date', 'reason'}
                or type(item['occurrence_date']) is not date or type(item['reason']) is not str
                or not 1 <= len(item['reason'].strip()) <= 2000 or item['occurrence_date'] in seen):
            raise ScheduleLifecycleError('校历日期、原因或重复例外无效', 422, 'invalid_calendar')
        seen.add(item['occurrence_date'])
        rule = CalendarDayRule(probe_scope, snapshot_id, item['occurrence_date'], item['action_code'],
                               item['teaching_date'], item['reason'])
        resolve_calendar_day(scope=probe_scope, term_start=start, term_end=end,
                             occurrence_date=item['occurrence_date'], rules=(rule,), coverage_complete=True)
        normalized.append(item)
    existing = await rows(session, user, org_id, Calendar,
                          equals={'snapshot_id': snapshot_id, 'revision_no': revision_no}, lock=True)
    if existing:
        old = await rows(session, user, org_id, Day, equals={'calendar_revision_id': existing[0].id})
        signature = lambda r: (r.occurrence_date, r.action_code, r.teaching_date, r.reason)
        if {signature(r) for r in old} != {(r['occurrence_date'], r['action_code'], r['teaching_date'], r['reason']) for r in normalized}:
            raise ScheduleLifecycleError('已有校历修订不可覆盖，请使用新修订号', 409, 'calendar_revision_conflict')
        return existing[0]
    calendar = await repo.add(session, Calendar(org_id=org_id, snapshot_id=snapshot_id, revision_no=revision_no,
        coverage_from_snapshot=start, coverage_to_snapshot=end,
        school_timezone_snapshot=frozen.header.get('school_timezone_snapshot'),
        exception_count_snapshot=len(normalized), created_by=user.user_id, updated_by=user.user_id))
    for item in normalized:
        await repo.add(session, Day(org_id=org_id, calendar_revision_id=calendar.id,
                                   created_by=user.user_id, updated_by=user.user_id, **item))
    return calendar


async def load_calendar(session, user, org_id, calendar_id, frozen):
    calendar = await one(session, user, org_id, Calendar, calendar_id, lock=False)
    days = await rows(session, user, org_id, Day, equals={'calendar_revision_id': calendar.id})
    validate_calendar(calendar, days, frozen)
    return calendar, days


def validate_calendar(calendar, days, frozen):
    if (calendar.snapshot_id != frozen.header.get('id')
            or calendar.coverage_from_snapshot != frozen.revision.get('term_start_date_snapshot')
            or calendar.coverage_to_snapshot != frozen.revision.get('term_end_date_snapshot')
            or calendar.school_timezone_snapshot != frozen.header.get('school_timezone_snapshot')):
        raise ScheduleLifecycleError('校历与课表冻结基线不一致')
    if len(days) != calendar.exception_count_snapshot:
        raise ScheduleLifecycleError('校历明细缺失，不能作为完整基线')


async def _applicability(session, user, org_id, frozen, class_id, class_major_id, *, valid_from=None, valid_to=None,
                         whole_class=False):
    start, end = frozen.revision.get('term_start_date_snapshot'), frozen.revision.get('term_end_date_snapshot')
    effective_from=valid_from or start
    effective_to=valid_to or (end+timedelta(days=1) if end<date.max else None)
    if whole_class and class_major_id is not None:
        raise ScheduleLifecycleError('整班发布不能指定单独的专业范围',422,'invalid_applicability')
    matching = [e for e in frozen.entries if e.get('class_id') == class_id
                and (whole_class or e.get('class_major_id') == class_major_id)]
    if not matching:
        raise ScheduleLifecycleError('课表冻结中没有所选班级范围', 422, 'invalid_applicability')
    # Serialize creation/switches by the existing real term, before peer lookup.
    from .models import EduTerm
    await one(session, user, org_id, EduTerm, frozen.revision.get('term_id'))
    peers = await rows(session, user, org_id, Applicability,
        equals={'term_id': frozen.revision.get('term_id'), 'class_id': class_id}, lock=True)
    has_history=bool(peers)
    # 适用关系允许按时间分段；已经结束的历史范围不参与本次发布冲突。
    peers=[p for p in peers if (p.valid_to is None or p.valid_to>effective_from)
           and (effective_to is None or p.valid_from<effective_to)]
    if peers:
        if len(peers) != 1 or peers[0].class_major_id != class_major_id:
            raise ScheduleLifecycleError('启用期间的班级教学范围不一致或跨越多个有效分段。请核对开课计划是否混用了“全班”和“班级专业”，以及班级范围的起止日期；历史已结束的范围无需删除',
                409,'applicability_scope_conflict')
        app = peers[0]
        if app.valid_from>effective_from or (app.valid_to is not None
                and (effective_to is None or app.valid_to<effective_to)):
            raise ScheduleLifecycleError('班级教学范围的有效日期未覆盖本次启用日至学期结束，请核对班级范围起止日期后重新发布',
                409,'applicability_period_incomplete')
        if (app.term_start_date_snapshot, app.term_end_date_snapshot) != (start, end):
            raise ScheduleLifecycleError('适用关系与冻结学期不一致')
        return app
    return await repo.add(session, Applicability(org_id=org_id, term_id=frozen.revision.get('term_id'),
        class_id=class_id, class_major_id=class_major_id, term_start_date_snapshot=start,
        term_end_date_snapshot=end, valid_from=effective_from if has_history else start,
        valid_to=valid_to if has_history else None,
        created_by=user.user_id, updated_by=user.user_id))


async def _start(session, user, request):
    instance = await workflow_runtime_service.start(business_type_code=BUSINESS_TYPE,
        business_id=request.id, org_id=request.org_id, variables={'request_kind_key': request.request_kind_key},
        current_user=user, session=session, start_comment='提交绑定真实课表及校历修订的审批')
    await repo.change(session, request, user.user_id, wf_instance_id=instance.id)
    return request


@atomic
async def submit_schedule(session, *, current_user, org_id, request_key, snapshot_id, calendar_id,
                          class_id, class_major_id, valid_from, valid_to=None):
    user = current_user
    await _authorize(user, org_id, (READ, WRITE))
    frozen = await read_schedule_plan_snapshot(session, current_user=user, org_id=org_id, snapshot_id=snapshot_id)
    calendar, days = await load_calendar(session, user, org_id, calendar_id, frozen)
    start, end = frozen.revision.get('term_start_date_snapshot'), frozen.revision.get('term_end_date_snapshot')
    if (not isinstance(request_key, UUID) or type(valid_from) is not date or not start <= valid_from <= end
            or (valid_to is not None and (type(valid_to) is not date or valid_to <= valid_from
                                          or (valid_to - end).days > 1))):
        raise ScheduleLifecycleError('审批生效日期必须在冻结学期内', 422, 'invalid_period')
    app = await _applicability(session, user, org_id, frozen, class_id, class_major_id,
        valid_from=valid_from,valid_to=valid_to)
    old = await rows(session, user, org_id, Request, equals={'request_key': request_key}, lock=True)
    if old:
        r = old[0]
        if (r.submitted_by, r.request_kind_key, r.snapshot_id, r.calendar_revision_id, r.applicability_id,
                r.valid_from, r.valid_to) != (user.user_id, 'schedule', snapshot_id, calendar_id, app.id,
                                            valid_from, valid_to):
            raise ScheduleLifecycleError('幂等键已用于不同提交内容', 409, 'request_key_conflict')
        return r
    existing=await rows(session,user,org_id,Request,equals={'snapshot_id':snapshot_id,
        'applicability_id':app.id,'request_kind_key':'schedule'})
    if any(r.status_code in {'pending','approved'} for r in existing):
        raise ScheduleLifecycleError('该范围的冻结版本已经送审或批准；请查看原申请，内容或校历调整请复制为新版本')
    request = Request(org_id=org_id, request_key=request_key, request_kind_key='schedule',
        snapshot_id=snapshot_id, calendar_revision_id=calendar_id, applicability_id=app.id,
        valid_from=valid_from, valid_to=valid_to, status_code='pending', submitted_by=user.user_id,
        created_by=user.user_id, updated_by=user.user_id)
    # Validate only the explicitly requested execution interval, with the real
    # frozen calendar and duties. This does not publish or fabricate approval.
    from .schedule_occurrence_service import project_schedule_period
    try:
        project_schedule_period(org_id=org_id, request_id=request.id, frozen=frozen,
            calendar=calendar, days=days, app=app, valid_from=valid_from, valid_to=valid_to)
    except ScheduleLifecycleError as exc:
        if exc.reason_key == 'missing_lead_teacher_coverage':
            from .models import EduCourseOffering
            offering = await one(session, user, org_id, EduCourseOffering, exc.offering_id)
            raise ScheduleLifecycleError(exc.message.replace(str(offering.id), offering.offering_no or str(offering.id)),
                reason_key=exc.reason_key) from exc
        raise
    await repo.add(session, request)
    return await _start(session, user, request)


async def _notice(session, user, request, event):
    key = f'schedule:{request.id}:{event}'
    existing = await rows(session, user, request.org_id, Notice, equals={'event_key': key})
    if not existing:
        await repo.add(session, Notice(org_id=request.org_id, request_id=request.id, event_key=key,
            status_code='pending', attempt_count=0, created_by=user.user_id, updated_by=user.user_id))


async def apply_workflow_event(ctx, event):
    """只有公共流程的真实实例/当前动作人才能形成批准，不接受客户端批准标志。"""
    user = ctx.current_user
    if user is None:
        raise ScheduleLifecycleError('审批动作缺少真实操作人', 403, 'permission_denied')
    required = WRITE if event == 'started' else APPROVE
    if event == 'cancelled':
        required = WRITE
    await _authorize(user, ctx.org_id, (READ, required))
    request = await one(ctx.session, user, ctx.org_id, Request, ctx.business_id)
    instance = await repo.workflow(ctx.session, ctx.instance_id)
    if (instance is None or instance.business_id != request.id or instance.business_type_code != BUSINESS_TYPE
            or instance.org_id != request.org_id or instance.started_by != request.submitted_by
            or request.wf_instance_id not in (None, instance.id)):
        raise ScheduleLifecycleError('审批实例与冻结申请不一致')
    if event == 'started':
        if user.user_id != request.submitted_by or request.status_code != 'pending':
            raise ScheduleLifecycleError('无权为该申请启动流程', 403, 'permission_denied')
        await repo.change(ctx.session, request, user.user_id, wf_instance_id=instance.id)
        return
    expected = {'completed': 'completed', 'rejected': 'rejected', 'cancelled': 'cancelled'}[event]
    if instance.status_code != expected:
        raise ScheduleLifecycleError('审批实例尚未完成对应动作')
    if event != 'cancelled' and user.user_id == request.submitted_by:
        raise ScheduleLifecycleError('申请人不能审批自己的课表或变更', 403, 'self_approval_denied')
    if event == 'cancelled' and user.user_id != request.submitted_by:
        raise ScheduleLifecycleError('只能撤销本人未完成申请', 403, 'permission_denied')
    target = 'approved' if event == 'completed' else 'returned' if event == 'rejected' else 'cancelled'
    if request.status_code == target:
        return
    if request.status_code != 'pending':
        raise ScheduleLifecycleError('申请已结束，不能覆盖原审批结果')
    frozen = await read_schedule_plan_snapshot(ctx.session, current_user=user, org_id=ctx.org_id,
                                                snapshot_id=request.snapshot_id)
    await load_calendar(ctx.session, user, ctx.org_id, request.calendar_revision_id, frozen)
    if target == 'approved':
        if request.request_kind_key == 'schedule':
            if await repo.available(ctx.session,'edu_sched_release'):
                from .schedule_lifecycle_models import EduScheduleRelease
                managed=await rows(ctx.session,user,ctx.org_id,EduScheduleRelease,
                    equals={'term_id':frozen.revision.get('term_id')})
                if managed:
                    raise ScheduleLifecycleError('本学期已采用整版发布，请退回此旧申请，并从课表编制页面重新发布')
            await _approve_schedule(ctx.session, user, request, frozen)
        else:
            from .schedule_occurrence_service import validate_change_approval
            await validate_change_approval(ctx.session, user, request)
    await repo.change(ctx.session, request, user.user_id, status_code=target)
    if target == 'approved' and request.request_kind_key == 'schedule':
        from .schedule_occurrence_service import validate_schedule_approval
        await validate_schedule_approval(ctx.session, user, request)
    if request.request_kind_key == 'change':
        from .lesson_resource_service import settle_change
        await settle_change(ctx.session, user, request)
    elif target == 'approved':
        from .lesson_resource_service import validate_published_resources
        await validate_published_resources(ctx.session, user, request.org_id, request.valid_from, request.valid_to,
            source_request_ids={request.id})
    await repo.add(ctx.session, Action(org_id=ctx.org_id, request_id=request.id, action_key=target,
        actor_user_id=user.user_id, reason=ctx.comment, created_by=user.user_id, updated_by=user.user_id))
    if target == 'approved':
        await _notice(ctx.session, user, request, 'approved')
        if request.request_kind_key == 'schedule':
            from .lesson_resource_todos import changed
            await changed(ctx.session, request.org_id)


async def _approve_schedule(session, user, request, frozen, *, initial_publication=False, validate_constraints=True,historical_restore=False):
    await one(session, user, request.org_id, Applicability, request.applicability_id)
    if validate_constraints:
        await validate_legacy_constraints(session,user,request.org_id,frozen.revision.get('plan_id'))
    previous=await rows(session,user,request.org_id,Approval,equals={
        'applicability_id':request.applicability_id,'plan_revision_id':frozen.revision.get('id')})
    if previous:
        raise ScheduleLifecycleError('该范围的冻结版本已有批准依据，请复制新版本后重新送审')
    today = utc_now().astimezone(ZoneInfo(frozen.header.get('school_timezone_snapshot'))).date()
    if historical_restore and not initial_publication:
        raise ScheduleLifecycleError('历史恢复不能替代正常的课表审批')
    if request.valid_from < today and not historical_restore:
        raise ScheduleLifecycleError('不能追溯生效并覆盖已发生教学，请选择今日或未来日期')
    effects = await rows(session, user, request.org_id, Effectivity,
                         equals={'applicability_id': request.applicability_id, 'status_code': 'active'}, lock=True)
    new_end = request.valid_to or date.max
    for effect in effects:
        if effect.valid_from < new_end and (effect.valid_to is None or effect.valid_to > request.valid_from):
            # Preserve original approved evidence; retain closure as an action.
            await repo.add(session, Action(org_id=request.org_id, request_id=request.id, action_key='replaced',
                actor_user_id=user.user_id, effective_on=request.valid_from,
                previous_valid_to_snapshot=effect.valid_to, reason=f'原生效关系:{effect.id}',
                created_by=user.user_id, updated_by=user.user_id))
            if effect.valid_from >= request.valid_from:
                await repo.change(session, effect, user.user_id, status_code='withdrawn')
            else:
                await repo.change(session, effect, user.user_id, valid_to=request.valid_from)
    approval = await repo.add(session, Approval(org_id=request.org_id, applicability_id=request.applicability_id,
        plan_revision_id=frozen.revision.get('id'), submitted_by=request.submitted_by, approved_by=user.user_id,
        authorization_kind_key='initial_publication' if initial_publication else 'review',
        approved_at=utc_now(), created_by=user.user_id, updated_by=user.user_id))
    await repo.add(session, Effectivity(org_id=request.org_id, applicability_id=request.applicability_id,
        plan_revision_id=approval.plan_revision_id, approval_id=approval.id,
        valid_from=request.valid_from, valid_to=request.valid_to, created_by=user.user_id, updated_by=user.user_id))


async def validate_legacy_constraints(session,user,org_id,plan_id):
    """复用既有编排拥有者硬规则，不通过新审批绕过旧开课/排课合法性。"""
    from .timetable_service import timetable_service
    result=await timetable_service.validate_plan(str(plan_id),user,session=session,requested_org_id=org_id)
    if not result['valid'] or result['summary']['hard']:
        messages=[i['message'] for i in result['issues'] if i['severity']=='hard'][:3]
        raise ScheduleLifecycleError('课表未通过现有硬规则校验：'+'；'.join(messages),409,'schedule_validation_failed')


@atomic
async def withdraw_schedule(session, *, current_user, org_id, request_id, effective_on, reason):
    user = current_user
    await _authorize(user, org_id, (READ, APPROVE))
    request = await one(session, user, org_id, Request, request_id)
    if await repo.available(session,'edu_sched_release_item'):
        from .schedule_lifecycle_models import EduScheduleReleaseItem
        if await rows(session,user,org_id,EduScheduleReleaseItem,equals={'request_id':request.id}):
            raise ScheduleLifecycleError('这份课表按整版发布，请通过“调整课表”发布替换版本，不能单独撤回一个班级')
    if request.request_kind_key != 'schedule' or request.status_code != 'approved':
        raise ScheduleLifecycleError('只能撤回已批准的课表版本')
    frozen = await read_schedule_plan_snapshot(session, current_user=user, org_id=org_id, snapshot_id=request.snapshot_id)
    today = utc_now().astimezone(ZoneInfo(frozen.header.get('school_timezone_snapshot'))).date()
    if type(effective_on) is not date or effective_on < today or not reason or not reason.strip():
        raise ScheduleLifecycleError('撤回须有明确原因，且不能覆盖历史', 422, 'invalid_withdrawal')
    await one(session, user, org_id, Applicability, request.applicability_id)
    effects = await rows(session, user, org_id, Effectivity,
        equals={'applicability_id': request.applicability_id, 'plan_revision_id': frozen.revision.get('id'),
                'status_code': 'active'}, lock=True)
    if not effects:
        return request
    effect = effects[0]
    if effect.valid_to is not None and effective_on >= effect.valid_to:
        return request
    await repo.add(session, Action(org_id=org_id, request_id=request.id, action_key='withdrawn',
        actor_user_id=user.user_id, effective_on=effective_on, previous_valid_to_snapshot=effect.valid_to,
        reason=reason, created_by=user.user_id, updated_by=user.user_id))
    if effective_on <= effect.valid_from:
        await repo.change(session, effect, user.user_id, status_code='withdrawn')
    elif effect.valid_to is None or effective_on < effect.valid_to:
        await repo.change(session, effect, user.user_id, valid_to=effective_on)
    await _notice(session, user, request, f'withdrawn:{effective_on}')
    from .lesson_resource_todos import changed
    await changed(session, org_id)
    return request
