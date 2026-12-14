"""统一整版发布：首次授权直接启用，后续整版独立审批。"""
from datetime import date, timedelta
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo
from app.core.exceptions import AppException
from app.framework.db.models import utc_now
from . import schedule_lifecycle_service as life
from .schedule_lifecycle_service import rows, one, repo, atomic, READ, WRITE, APPROVE
from .schedule_snapshot_service import freeze_schedule_plan, read_schedule_plan_snapshot, _authorize
from .schedule_snapshot_models import EduSchedulePlanSnapshot
from .schedule_source_models import EduSchedulePlanRevision, EduSchedulePlanApproval, EduSchedulePlanEffectivity
from .schedule_lifecycle_models import (EduScheduleRelease as Release, EduScheduleReleaseItem as Item,
    EduScheduleTermCalendar as TermCalendar, EduScheduleTermCalendarDay as TermDay, EduScheduleReviewRequest as Request)
from .schedule_release_repository import repository as release_repo
from .models import EduSchedulePlan, EduTerm
from .occurrence_calendar_domain import CalendarDayRule, resolve_calendar_day
from .occurrence_version_domain import ScheduleVersionScope
from .schedule_occurrence_service import project_schedule_period
from .schedule_personnel_policy import PERSONNEL_NOTICE

BUSINESS_TYPE='education_schedule_release'
Error=life.ScheduleLifecycleError

def today_in(timezone):
    return utc_now().astimezone(ZoneInfo(timezone)).date()

def display_state(release, today):
    if release.status_code!='approved':return release.status_code
    if release.valid_to is not None and today>=release.valid_to:return 'archived'
    return 'scheduled' if today<release.valid_from else 'active'

async def ensure_replacement_window_clear(session,user,org_id,term_id,start,end,timezone):
    counts=await release_repo.linked_business_counts(session,org_id,term_id,start,end,timezone)
    counts['calendar']=await release_repo.calendar_adjustment_count(session,org_id,term_id,start,end)
    labels={'leave':'张教师请假单','exam':'场考试','change':'项调代课申请','calendar':'项学校日期安排'}
    occupied='、'.join(f'{count}{labels[key]}' for key,count in counts.items() if count)
    if occupied:
        raise Error(f'从{start}至{end}已有{occupied}，不能替换课表。请先在请假、排考或调代课管理中处理这些安排，或选择其结束后的启用日期；原记录会保留。',
            409,'release_linked_business_exists')

async def configuration(session,user,org_id,term_id):
    await one(session,user,org_id,EduTerm,term_id)
    configs=await rows(session,user,org_id,TermCalendar,equals={'term_id':term_id})
    if not configs:return {'revision_no':0,'school_timezone':'Asia/Shanghai','exceptions':[]}
    config=configs[0]
    days=await rows(session,user,org_id,TermDay,equals={'term_calendar_id':config.id})
    return {'revision_no':config.revision_no,'school_timezone':config.school_timezone,
        'exceptions':[{k:getattr(d,k) for k in ('occurrence_date','action_code','teaching_date','reason')} for d in days]}

@atomic
async def save_configuration(session,*,current_user,org_id,term_id,revision_no,school_timezone,exceptions):
    user=current_user
    await _authorize(user,org_id,(READ,WRITE))
    term=await release_repo.lock_term(session,user,org_id,term_id,WRITE)
    if term is None:raise Error('找不到所选学期，请重新选择',404)
    try:ZoneInfo(school_timezone)
    except (ValueError,KeyError):raise Error('学校时区无效，请选择有效的IANA时区',422)
    scope=ScheduleVersionScope(org_id,term.id,term.id)
    seen=set()
    for d in exceptions:
        if d['occurrence_date'] in seen:raise Error('同一天只能设置一条学期安排，请合并重复日期',422)
        seen.add(d['occurrence_date'])
        resolve_calendar_day(scope=scope,term_start=term.start_date,term_end=term.end_date,
            occurrence_date=d['occurrence_date'],rules=(CalendarDayRule(scope,term.id,
            d['occurrence_date'],d['action_code'],d['teaching_date'],d['reason']),),coverage_complete=True)
    old=await rows(session,user,org_id,TermCalendar,equals={'term_id':term.id},lock=True)
    if (old[0].revision_no if old else 0)!=revision_no:
        raise Error('学期安排已被其他人修改，请刷新后再保存',409,'revision_conflict')
    today=today_in(old[0].school_timezone if old else school_timezone)
    existing_days=await rows(session,user,org_id,TermDay,equals={'term_calendar_id':old[0].id}) if old else []
    past_before={(d.occurrence_date,d.action_code,d.teaching_date,d.reason) for d in existing_days if d.occurrence_date<today}
    past_after={(d['occurrence_date'],d['action_code'],d['teaching_date'],d['reason']) for d in exceptions if d['occurrence_date']<today}
    if past_before!=past_after:
        raise Error('过去日期的停课、调休记录不能新增、修改或删除，请保留历史安排',409,'historical_schedule_locked')
    if old and school_timezone!=old[0].school_timezone:
        raise Error('学期已配置日期规则，不能更改时间基准；教务操作只需选择日期和节次',409,'historical_schedule_locked')
    if old:
        config=await repo.change(session,old[0],user.user_id,school_timezone=school_timezone,revision_no=revision_no+1)
        await release_repo.delete_days(session,config.id,org_id)
    else:
        config=await repo.add(session,TermCalendar(org_id=org_id,term_id=term.id,
            school_timezone=school_timezone,revision_no=1,created_by=user.user_id,updated_by=user.user_id))
    for d in exceptions:
        await repo.add(session,TermDay(org_id=org_id,term_calendar_id=config.id,
            created_by=user.user_id,updated_by=user.user_id,**d))
    return await configuration(session,user,org_id,term_id)

async def _history(session,user,org_id,term_id,*,lock=False):
    releases=await rows(session,user,org_id,Release,equals={'term_id':term_id},lock=lock)
    plans=await release_repo.plans(session,user,org_id,term_id,READ)
    revisions=await rows(session,user,org_id,EduSchedulePlanRevision,equals={'term_id':term_id})
    approved=await rows(session,user,org_id,EduSchedulePlanApproval)
    ids={r.id for r in revisions}
    has_history=any(r.status_code=='approved' or r.decided_by is not None for r in releases)
    has_history=has_history or any(p.published_at is not None for p in plans) or any(a.plan_revision_id in ids for a in approved)
    return releases,plans,has_history

async def preview(session,*,current_user,org_id,plan_id):
    user=current_user
    await _authorize(user,org_id,(READ,WRITE))
    plan=await one(session,user,org_id,EduSchedulePlan,plan_id,lock=False)
    _,_,history=await _history(session,user,org_id,plan.term_id)
    config=await configuration(session,user,org_id,plan.term_id)
    from .timetable_service import timetable_service
    validation=await timetable_service.validate_plan(str(plan.id),user,session=session,requested_org_id=org_id)
    return {'requires_review':history,'default_start':max(today_in(config['school_timezone'])+timedelta(days=1 if history else 0),
        (await one(session,user,org_id,EduTerm,plan.term_id)).start_date),
        'validation':validation,'calendar':config,
        'personnel_notice':PERSONNEL_NOTICE,
        'message':'已有发布记录，本次将整版送审；审核期间继续使用原课表' if history else '本学期首次发布，校验通过后直接启用'}

@atomic
async def publish(session,*,current_user,org_id,plan_id,request_key,valid_from=None,confirm_soft=False,
                  expected_calendar_revision=None,expected_updated_at=None,_historical_source=None):
    user=current_user
    await _authorize(user,org_id,(READ,WRITE))
    plan=await one(session,user,org_id,EduSchedulePlan,plan_id,lock=False)
    term=await release_repo.lock_term(session,user,org_id,plan.term_id,WRITE)
    if term is None:raise Error('所选学期不存在，请重新选择',404)
    plan=await one(session,user,org_id,EduSchedulePlan,plan_id)
    if plan.term_id!=term.id:raise Error('课表所属学期已变化，请刷新后再发布')
    releases,plans,history=await _history(session,user,org_id,term.id,lock=True)
    # 仅供拥有者的离线原件恢复使用；HTTP 发布入口不接受此参数。
    restoring = _historical_source is not None
    if restoring:
        import hashlib
        if history or plan.version_no != 1 or not isinstance(_historical_source, bytes) or not _historical_source:
            raise Error('历史原件只能用于无发布历史学期的V1首次恢复',409,'historical_restore_invalid')
        from .models import EduScheduleEntry
        source_entries=await rows(session,user,org_id,EduScheduleEntry,equals={'plan_id':plan.id})
        if not source_entries or any(e.source_code!='historical_import' for e in source_entries):
            raise Error('历史恢复必须全部来自已核对的原件导入条目',409,'historical_restore_invalid')
        digest=hashlib.sha256(_historical_source).hexdigest()
        await repo.change(session,plan,user.user_id,description=(plan.description or '')+'\n原件SHA256:'+digest)
    existing=[r for r in releases if r.request_key==request_key or r.plan_id==plan.id]
    if existing:
        r=existing[0]
        if r.plan_id!=plan.id or r.submitted_by!=user.user_id or (valid_from is not None and valid_from!=r.valid_from):
            raise Error('该发布请求对应的课表或生效日期已变化，请刷新状态',409)
        if r.status_code not in {'pending','approved'}:
            raise Error('这份发布申请已退回或撤销，请点击“调整课表”创建草稿后重新发布',409,'release_closed')
        return r
    if any(r.status_code=='pending' for r in releases):
        raise Error('本学期已有一份课表正在审批，请先完成或撤销该申请',409,'release_pending')
    config=await configuration(session,user,org_id,term.id)
    if any(r.status_code=='approved' and r.valid_from>today_in(config['school_timezone']) for r in releases):
        raise Error('本学期已有一份课表待启用，不能再提交新的发布审批，请等待该版本启用后再调整',409,'release_scheduled')
    pending=await rows(session,user,org_id,Request,equals={'request_kind_key':'schedule','status_code':'pending'})
    revisions=await rows(session,user,org_id,EduSchedulePlanRevision,equals={'term_id':term.id})
    revision_ids={r.id for r in revisions}
    headers=await rows(session,user,org_id,EduSchedulePlanSnapshot)
    snapshots={s.id for s in headers if s.plan_revision_id in revision_ids}
    if any(r.snapshot_id in snapshots for r in pending):
        raise Error('本学期还有旧的课表审批，请先在审批记录中撤销或退回，再从“发布课表”提交整版申请',409,'legacy_review_pending')
    if plan.status_code!='draft':raise Error('已发布的课表不能直接修改，请点击“调整课表”创建草稿')
    if expected_calendar_revision is not None and config['revision_no']!=expected_calendar_revision:
        raise Error('学期安排已更新，请重新打开发布窗口核对后再发布',409,'revision_conflict')
    from .schedule_snapshot_service import _one as source_one
    stored_plan=await source_one(session,user,(READ,WRITE),org_id,EduSchedulePlan,plan.id)
    if expected_updated_at is not None and stored_plan.updated_at!=expected_updated_at:
        raise Error('课表已被其他操作修改，请刷新并核对后再发布',409,'revision_conflict')
    earliest=term.start_date if restoring else today_in(config['school_timezone'])+timedelta(days=1 if history else 0)
    start=valid_from or max(earliest,term.start_date)
    if start<earliest or not term.start_date<=start<=term.end_date:
        raise Error('替换课表最早从明天启用，且须在本学期内' if history else '请选择今天或之后、且在本学期内的启用日期',422,'invalid_period')
    if history:
        await ensure_replacement_window_clear(session,user,org_id,term.id,start,term.end_date,config['school_timezone'])
    from .timetable_service import timetable_service
    validation=await timetable_service.validate_plan(str(plan.id),user,session=session,requested_org_id=org_id)
    if validation['summary']['hard']:
        error=Error(f'还有{validation["summary"]["hard"]}项必须修正的问题，请按校验清单处理后发布',409,'release_validation_failed')
        error.issues=validation['issues'];raise error
    if validation['summary']['soft'] and not confirm_soft:
        error=Error('课表有建议调整项，请查看清单并确认后发布',409,'soft_confirmation_required')
        error.issues=validation['issues'];raise error
    from .entry_origin_service import prepare_plan_origins
    await prepare_plan_origins(session,user,org_id,plan.id,for_publication=True)
    frozen=await freeze_schedule_plan(session,current_user=user,org_id=org_id,plan_id=plan.id,
        expected_version_no=stored_plan.version_no,expected_updated_at=stored_plan.updated_at,
        school_timezone=config['school_timezone'])
    previous_calendars=await rows(session,user,org_id,life.Calendar,equals={'snapshot_id':frozen.header.get('id')})
    calendar=await life.create_calendar(session,current_user=user,org_id=org_id,
        snapshot_id=frozen.header.get('id'),revision_no=max((c.revision_no for c in previous_calendars),default=0)+1,exceptions=tuple(config['exceptions']),
        explicitly_no_exceptions=not config['exceptions'])
    # 一班一份整版执行依据；专业是条目的授课范围，不是第二个班级发布对象。
    scopes={(e.get('class_id'),None) for e in frozen.entries}
    # Existing published classes may not silently disappear in a whole-version replacement.
    from .models import EduScheduleEntry,EduCourseOffering
    from .schedule_snapshot_repository import repository as source_repo
    prior_classes=set()
    from .timetable_repository import timetable_repository
    current=await timetable_repository.current_published_plan(session,org_id,term.id,on_date=start)
    for old in ([current] if current else []):
        if old.id!=plan.id:
            entries=await source_repo.rows(session,user,(READ,),org_id,EduScheduleEntry,equals={'plan_id':old.id},limit=2001)
            offers={e.offering_id for e in entries}
            if offers:
                records=await source_repo.rows(session,user,(READ,),org_id,EduCourseOffering,included={'id':offers},limit=2001)
                prior_classes.update(o.class_id for o in records)
    missing=prior_classes-{c for c,_ in scopes}
    if missing:
        choices=await repo.options(session,user,READ,org_id)
        names='、'.join(c['label'] for c in choices['classes'] if c['value'] in missing) or '原课表中的班级'
        raise Error(f'新课表缺少这些班级的安排：{names}。请补齐后再整版发布',409,'incomplete_release_scope')
    release=await repo.add(session,Release(org_id=org_id,request_key=request_key,plan_id=plan.id,
        term_id=term.id,snapshot_id=frozen.header.get('id'),calendar_revision_id=calendar.id,
        decision_kind_key='replacement' if history else 'initial',status_code='pending',valid_from=start,
        valid_to=term.end_date+timedelta(days=1) if term.end_date<date.max else None,
        submitted_by=user.user_id,created_by=user.user_id,updated_by=user.user_id))
    for class_id,group in sorted(scopes,key=lambda value:(value[0].int,str(value[1]))):
        try:
            app=await life._applicability(session,user,org_id,frozen,class_id,group,
                valid_from=start,valid_to=release.valid_to,whole_class=True)
        except Error as exc:
            if exc.reason_key in {'applicability_scope_conflict','applicability_period_incomplete'}:
                choices=await repo.options(session,user,READ,org_id)
                label=next((c['label'] for c in choices['classes'] if c['value']==class_id),None) or '所选班级'
                raise Error(f'{label}（从{start}启用）：{exc.message}',409,exc.reason_key) from exc
            raise
        request=Request(org_id=org_id,request_key=uuid4(),request_kind_key='schedule',
            snapshot_id=release.snapshot_id,calendar_revision_id=calendar.id,applicability_id=app.id,
            valid_from=start,valid_to=release.valid_to,status_code='pending',submitted_by=user.user_id,created_by=user.user_id,updated_by=user.user_id)
        try:
            project_schedule_period(org_id=org_id,request_id=request.id,frozen=frozen,calendar=calendar,
                days=await rows(session,user,org_id,life.Day,equals={'calendar_revision_id':calendar.id}),
                app=app,valid_from=start,valid_to=None,whole_class=True)
        except Error as exc:
            if exc.reason_key=='missing_lead_teacher_coverage':
                offer=await one(session,user,org_id,EduCourseOffering,exc.offering_id)
                raise Error(exc.message.replace(str(offer.id),offer.offering_no or str(offer.id)),reason_key=exc.reason_key) from exc
            raise
        await repo.add(session,request)
        await repo.add(session,Item(org_id=org_id,release_id=release.id,request_id=request.id,
            applicability_id=app.id,created_by=user.user_id,updated_by=user.user_id))
    if history:
        instance=await life.workflow_runtime_service.start(business_type_code=BUSINESS_TYPE,business_id=release.id,
            org_id=org_id,current_user=user,session=session,variables={},start_comment='提交整版课表替换审批')
        await repo.change(session,release,user.user_id,wf_instance_id=instance.id)
    else:
        await _activate(session,user,release,historical_restore=restoring)
    return release

async def _activate(session,user,release,*,historical_restore=False):
    frozen=await read_schedule_plan_snapshot(session,current_user=user,org_id=release.org_id,snapshot_id=release.snapshot_id)
    if historical_restore and release.decision_kind_key!='initial':
        raise Error('历史恢复不能用于替换已发布课表',409,'historical_restore_invalid')
    if not historical_restore and release.valid_from<today_in(frozen.header.get('school_timezone_snapshot')):
        raise Error('原定启用日期已经过去，请退回后重新选择今天或之后的日期')
    if release.decision_kind_key=='replacement':
        await ensure_replacement_window_clear(session,user,release.org_id,release.term_id,
            release.valid_from,frozen.revision.get('term_end_date_snapshot'),frozen.header.get('school_timezone_snapshot'))
    items=await rows(session,user,release.org_id,Item,equals={'release_id':release.id})
    if not items:raise Error('整版课表缺少班级范围，无法启用')
    await life.validate_legacy_constraints(session,user,release.org_id,frozen.revision.get('plan_id'))
    for item in items:
        request=await one(session,user,release.org_id,Request,item.request_id)
        await life._approve_schedule(session,user,request,frozen,
            initial_publication=release.decision_kind_key=='initial',validate_constraints=False,historical_restore=historical_restore)
        await repo.change(session,request,user.user_id,status_code='approved')
    previous=await rows(session,user,release.org_id,Release,equals={'term_id':release.term_id,'status_code':'approved'},lock=True)
    for old in previous:
        if old.id==release.id:continue
        if old.valid_to is None or old.valid_to>release.valid_from:
            if old.valid_from>=release.valid_from:
                await repo.change(session,old,user.user_id,status_code='cancelled')
            else:
                await repo.change(session,old,user.user_id,valid_to=release.valid_from)
    await repo.change(session,release,user.user_id,status_code='approved',decided_by=user.user_id)
    from .schedule_occurrence_service import _project,check_conflicts,validate_teacher_schedule_at
    projected=await _project(session,user,release.org_id)
    from .timetable_repository import timetable_repository
    check_conflicts(projected,await timetable_repository.parallel_sports_pairs(session,user,release.org_id,projected))
    request_ids={item.request_id for item in items}
    qualifications={(teacher,item.course_id,item.execution_date) for item in projected
        if item.source_request_id in request_ids and item.kind!='cancelled' for teacher,_ in item.duties}
    if historical_restore:
        # 历史原件不补造人员入职日期；恢复动作审核当前任教资格，保留过去授课事实。
        current_day=today_in(frozen.header.get('school_timezone_snapshot'))
        qualifications={(teacher,course,max(day,current_day)) for teacher,course,day in qualifications}
    for teacher,course,day in sorted(qualifications,key=lambda value:(value[0].int,value[1].int,value[2])):
        try:
            await validate_teacher_schedule_at(session,current_user=user,permission_key=READ,
                org_id=release.org_id,teacher_id=teacher,course_id=course,business_date=day,usage='regular')
        except AppException as exc:
            if getattr(exc,'reason_key',None)=='personnel_permission_denied':
                raise Error(exc.message,exc.status_code,exc.reason_key) from exc
            from .models import EduTeacher, EduCourse
            record=await one(session,user,release.org_id,EduTeacher,teacher)
            label=record.teacher_no or '未填写编号'
            courses=await rows(session,user,release.org_id,EduCourse,equals={'id':course},lock=False)
            course_label=f'，课程“{courses[0].course_name}”（{courses[0].course_no}）' if courses else '，对应课程'
            raise Error(f'教师编号{label}在{day}{course_label}的任课校验未通过：{exc.message}',
                exc.status_code,getattr(exc,'reason_key','teacher_appointment_invalid')) from exc
    for item in [] if historical_restore else items:
        request=await one(session,user,release.org_id,Request,item.request_id)
        await life._notice(session,user,request,'published')
    await release_repo.publication_fields(session,user,release.org_id,release.plan_id,
        status_code='published',is_current=release.valid_from<=today_in(frozen.header.get('school_timezone_snapshot')),
        published_at=utc_now(),published_by=user.user_id)
    from .lesson_resource_service import validate_published_resources
    await validate_published_resources(session, user, release.org_id, release.valid_from, release.valid_to,
        entry_ids={e.get('entry_id') for e in frozen.entries})
    # Immediate switches update legacy flags too; future reads resolve by date.
    if release.valid_from<=today_in(frozen.header.get('school_timezone_snapshot')):
        plans=await release_repo.plans(session,user,release.org_id,release.term_id,READ)
        for old in plans:
            if old.id!=release.plan_id and old.published_at is not None:
                await release_repo.publication_fields(session,user,release.org_id,old.id,status_code='archived',is_current=False)
    from .lesson_resource_todos import changed
    await changed(session, release.org_id)

async def workflow_event(ctx,event):
    try:
        return await _workflow_event(ctx,event)
    except Exception:
        await ctx.session.rollback()
        raise

async def _workflow_event(ctx,event):
    user=ctx.current_user
    await _authorize(user,ctx.org_id,(READ,WRITE if event in {'started','cancelled'} else APPROVE))
    release=await one(ctx.session,user,ctx.org_id,Release,ctx.business_id,lock=False)
    await release_repo.lock_term(ctx.session,user,ctx.org_id,release.term_id,READ)
    release=await one(ctx.session,user,ctx.org_id,Release,ctx.business_id)
    wf=await repo.workflow(ctx.session,ctx.instance_id)
    if (wf is None or wf.business_id!=release.id or wf.org_id!=release.org_id
            or wf.business_type_code!=BUSINESS_TYPE or wf.started_by!=release.submitted_by
            or release.wf_instance_id not in (None,wf.id)):
        raise Error('审批任务与课表不匹配，请刷新后重新打开',409)
    if event=='started':
        if user.user_id!=release.submitted_by or release.status_code!='pending':raise Error('无权启动该课表审批',403)
        await repo.change(ctx.session,release,user.user_id,wf_instance_id=wf.id);return
    if wf.status_code!={'completed':'completed','rejected':'rejected','cancelled':'cancelled'}[event]:
        raise Error('审批任务尚未完成，请刷新审批状态')
    if event!='cancelled' and user.user_id==release.submitted_by:raise Error('请由另一位具有审批权限的人员审核此课表',403,'self_approval_denied')
    if event=='cancelled' and user.user_id!=release.submitted_by:raise Error('只能撤销本人提交的课表',403)
    target={'completed':'approved','rejected':'returned','cancelled':'cancelled'}[event]
    if release.status_code==target:return
    if release.status_code!='pending':raise Error('此申请已经结束，请刷新状态')
    if event=='completed':await _activate(ctx.session,user,release)
    else:
        await repo.change(ctx.session,release,user.user_id,status_code=target)
        for item in await rows(ctx.session,user,ctx.org_id,Item,equals={'release_id':release.id}):
            request=await one(ctx.session,user,ctx.org_id,Request,item.request_id)
            await repo.change(ctx.session,request,user.user_id,status_code=target)

async def verify_release_evidence(session,user,org_id,request,approval,*,frozen=None,scope_cache=None,evidence=None):
    links=(evidence['links'].get(request.id,[]) if evidence is not None else
        await rows(session,user,org_id,Item,equals={'request_id':request.id}))
    if not links:return False
    if len(links)!=1:raise Error('课表发布范围重复，无法确认生效依据')
    cache_key=(org_id,links[0].release_id,request.snapshot_id)
    cached=scope_cache.get(cache_key) if scope_cache is not None else None
    if cached is not None:
        release=cached
    elif evidence is not None:
        release=evidence['releases'].get(links[0].release_id)
    else:
        release=await one(session,user,org_id,Release,links[0].release_id,lock=False)
    if release is None:raise Error('课表来源不存在或无权访问',404,'schedule_source_unavailable')
    if frozen is None:
        frozen=await read_schedule_plan_snapshot(session,current_user=user,org_id=org_id,snapshot_id=request.snapshot_id)
    if (release.plan_id!=frozen.revision.get('plan_id') or release.term_id!=frozen.revision.get('term_id')):
        raise Error('发布记录的课表或学期与定稿内容不一致')
    if cached is None:
        covered=(evidence['items'].get(release.id,[]) if evidence is not None else
            await rows(session,user,org_id,Item,equals={'release_id':release.id}))
        apps=([evidence['apps'].get(item.applicability_id) for item in covered] if evidence is not None else
            [await one(session,user,org_id,life.Applicability,item.applicability_id,lock=False) for item in covered])
        if any(a is None for a in apps):raise Error('课表来源不存在或无权访问',404,'schedule_source_unavailable')
        expected={(e.get('class_id'),e.get('class_major_id')) for e in frozen.entries}
        actual={(a.class_id,a.class_major_id) for a in apps}
        class_scopes={(class_id,None) for class_id,_ in expected}
        if (len(actual)!=len(apps) or actual not in (class_scopes,expected)
                or any(a.term_id!=release.term_id for a in apps)):
            raise Error('整版课表的班级发布范围不完整，无法确认生效安排')
    if (release.status_code not in {'approved','cancelled'} or release.snapshot_id!=request.snapshot_id
            or release.calendar_revision_id!=request.calendar_revision_id
            or release.submitted_by!=request.submitted_by or release.decided_by!=approval.approved_by
            or release.valid_from!=request.valid_from or links[0].applicability_id!=request.applicability_id):
        raise Error('课表发布依据与生效安排不一致')
    if release.decision_kind_key=='initial':
        if (release.wf_instance_id is not None or release.decided_by!=release.submitted_by
                or approval.authorization_kind_key!='initial_publication'):
            raise Error('首次发布的授权记录不完整')
    elif release.decision_kind_key=='replacement':
        if approval.authorization_kind_key!='review':raise Error('替换版本必须独立审批')
        if evidence is not None:
            wf=evidence['workflows'].get(release.wf_instance_id)
        else:
            wf=await repo.workflow(session,release.wf_instance_id,lock=False) if release.wf_instance_id else None
        if (wf is None or wf.status_code!='completed' or wf.business_id!=release.id or wf.org_id!=org_id
                or wf.business_type_code!=BUSINESS_TYPE or wf.started_by!=release.submitted_by
                or release.decided_by==release.submitted_by):
            raise Error('缺少整版课表的独立审核记录')
    else:raise Error('未知的课表发布方式')
    if scope_cache is not None:scope_cache[cache_key]=release
    return True


async def plan_states(session,user,org_id,plans):
    if not await repo.available(session,'edu_sched_release'):return {}
    releases=await rows(session,user,org_id,Release)
    snapshots=await rows(session,user,org_id,EduSchedulePlanSnapshot)
    revisions=await rows(session,user,org_id,EduSchedulePlanRevision)
    frozen_ids={r.plan_id for r in revisions if any(s.plan_revision_id==r.id for s in snapshots)}
    zones={s.id:s.school_timezone_snapshot for s in snapshots}
    result={p.id:{'publication_status':'finalized' if p.id in frozen_ids else
        ('active' if p.is_current and p.status_code=='published' else p.status_code)} for p in plans}
    for r in releases:
        if r.plan_id in result:
            result[r.plan_id]={'publication_status':display_state(r,today_in(zones.get(r.snapshot_id,'Asia/Shanghai'))),
                'release_id':str(r.id),'can_cancel_publication':r.status_code=='pending' and r.submitted_by==user.user_id,'effective_from':r.valid_from.isoformat(),
                'effective_to':r.valid_to.isoformat() if r.valid_to else None}
    # Once a managed release becomes active, pre-existing legacy versions are
    # historical in the same term, even if a future switch left old flags set.
    for p in plans:
        if p.id not in {r.plan_id for r in releases} and p.published_at is not None:
            if any(r.term_id==p.term_id and r.status_code=='approved' and r.valid_from<=today_in(zones.get(r.snapshot_id,'Asia/Shanghai')) for r in releases):
                result[p.id]['publication_status']='archived'
    return result


async def verify_initial_approval(session,user,org_id,approval):
    if approval.authorization_kind_key!='initial_publication':return False
    if not await repo.available(session,'edu_sched_release_item'):return False
    links=await rows(session,user,org_id,Item,equals={'applicability_id':approval.applicability_id})
    for link in links:
        request=await one(session,user,org_id,Request,link.request_id)
        if request.status_code!='approved':continue
        snapshot=await one(session,user,org_id,EduSchedulePlanSnapshot,request.snapshot_id)
        if snapshot.plan_revision_id==approval.plan_revision_id:
            return await verify_release_evidence(session,user,org_id,request,approval)
    return False


async def legacy_notice(session,user,org_id,date_from,date_to,*,require_complete=False):
    """旧提示默认保留；严格资源读取额外拒绝截断及未覆盖的日期区间。

    无提示仅表示未发现旧源缺口，不证明所有班级已发布或批准证据完整。
    """
    from .schedule_snapshot_repository import repository as source_repo
    plans=await source_repo.rows(session,user,(READ,),org_id,EduSchedulePlan,limit=2001,
                                 lock=not require_complete)
    if require_complete and len(plans)>2000:
        raise Error('旧课表来源超过核对上限，不能确认资源查询完整',409,'schedule_limit_exceeded')
    if require_complete:
        releases=await rows(session,user,org_id,Release,lock=False)
    else:
        releases=await rows(session,user,org_id,Release)
    managed={r.plan_id for r in releases if not require_complete
             or (r.status_code in {'approved','cancelled'} and r.decided_by is not None)}
    for plan in plans:
        if plan.id in managed or plan.published_at is None:continue
        term=await one(session,user,org_id,EduTerm,plan.term_id,lock=False)
        start=max(term.start_date,plan.published_at.astimezone(ZoneInfo('Asia/Shanghai')).date(),date_from)
        end=min(term.end_date,date_to)
        if require_complete:
            # A historic switch date is a display hint, not full-window coverage.
            # Only adjoining/overlapping approved half-open intervals can mask
            # legacy sources. Projection still verifies the actual approval evidence.
            cursor=start
            covered=start>end
            intervals=sorted((r for r in releases if r.term_id==term.id
                and r.status_code=='approved' and r.decided_by is not None),
                key=lambda r:r.valid_from)
            for r in intervals:
                if covered or r.valid_from>cursor:break
                if r.valid_to is None or r.valid_to>end:
                    covered=True
                    break
                cursor=max(cursor,r.valid_to)
            if covered:continue
        else:
            cutoff=min((r.valid_from for r in releases if r.term_id==term.id and r.decided_by is not None),default=date.max)
            if start>end or start>=cutoff:continue
        if start<=end:
            return '所选日期包含旧版课表记录。旧记录保留在“周安排与打印”中；新版本启用后按日期展示新安排。'
    return None
