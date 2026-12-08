"""停课、调休及恢复正常的独立审批；日期规则只追加，不改发布快照。"""
from datetime import date
from uuid import UUID
from zoneinfo import ZoneInfo
from app.framework.db.models import utc_now
from .schedule_snapshot_service import _authorize,READ,WRITE
from .schedule_lifecycle_service import atomic,APPROVE,ScheduleLifecycleError as Error
from .schedule_lifecycle_repository import repository as life_repo
from .schedule_calendar_adjustment_models import EduScheduleCalendarAdjustment as Adjustment, EduScheduleCalendarAdjustmentDay as Day
from .schedule_calendar_adjustment_repository import repository as repo
from .schedule_release_repository import repository as release_repo
from .timetable_repository import timetable_repository

BUSINESS_TYPE='education_calendar_adjustment'
ZONE='Asia/Shanghai'

def today():return utc_now().astimezone(ZoneInfo(ZONE)).date()

async def require_ready(session):
    if not await repo.available(session):
        raise Error('学期安排需要更新数据库，请管理员完成教育插件升级后重试',409,'calendar_adjustment_migration_required')

async def records(session,user,org_id,term_id):
    values=await repo.records(session,user,org_id,term_id)
    if len(values)>10000:raise Error('学期调整记录超过查询上限，请联系教务核对',409,'schedule_limit_exceeded')
    return values

async def effective_days(session,user,org_id,term_id):
    """只承认真实独立审批链；供所有日期课次消费者使用。旧环境无新记录可返回空。"""
    if not await repo.available(session):return {}
    approved=[(a,d) for a,d in await records(session,user,org_id,term_id) if a.status_code=='approved']
    workflows=await life_repo.workflows(session,org_id,{a.wf_instance_id for a,_ in approved if a.wf_instance_id})
    return validated_days(approved,workflows,org_id)


def validated_days(approved,workflows,org_id):
    cache={};result={};by_date={}
    for a,d in approved:
        if a.id not in cache:
            wf=workflows.get(a.wf_instance_id)
            if (wf is None or wf.status_code!='completed' or wf.business_id!=a.id or wf.org_id!=org_id
                    or wf.business_type_code!=BUSINESS_TYPE or wf.started_by!=a.submitted_by
                    or a.decided_by is None or a.decided_by==a.submitted_by or a.decided_at is None):
                raise Error('日期调整缺少对应的真实审批记录，不能显示为已生效',409,'calendar_approval_invalid')
            cache[a.id]=True
        by_date.setdefault(d.occurrence_date,[]).append(d)
    # 依据不可变的显式替代链选择当前记录，不依赖时间戳排序或最后写入覆盖。
    for day,chain in by_date.items():
        previous=None;remaining=list(chain)
        while remaining:
            next_days=[d for d in remaining if d.supersedes_day_id==(previous.id if previous else None)]
            if len(next_days)!=1:
                raise Error('同一天的日期调整历史不连续或出现分叉，请联系教务核对',409,'calendar_history_conflict')
            previous=next_days[0];remaining.remove(previous)
        result[day]=previous
    return result


async def reminder_rule_for_date(session,org_id,term_id,plan_id,day):
    """后台定时提醒的学校日期规则，不构造或冒用用户身份。"""
    if not await repo.available(session):return None
    approved=await repo.reminder_records(session,org_id,term_id)
    if len(approved)>10000:raise Error('学期调整记录超过查询上限',409,'schedule_limit_exceeded')
    workflows=await life_repo.workflows(session,org_id,{a.wf_instance_id for a,_ in approved if a.wf_instance_id})
    rule=validated_days(approved,workflows,org_id).get(day)
    if rule and rule.base_plan_id!=plan_id:raise Error('学校日期安排与当日正式课表不一致',409,'calendar_plan_changed')
    return rule

async def rule_for_date(session,user,org_id,term_id,plan_id,day,*,calendar_cache=None):
    key=('calendar_rules',id(user),user.tenant_schema,org_id,term_id)
    if calendar_cache is not None and key in calendar_cache:
        rules=calendar_cache[key]
    else:
        rules=await effective_days(session,user,org_id,term_id)
        if calendar_cache is not None:calendar_cache[key]=rules
    rule=rules.get(day)
    if rule and rule.base_plan_id!=plan_id:
        raise Error('学校日期安排与当日正式课表不一致，请联系教务核对版本',409,'calendar_plan_changed')
    return rule

async def state(session,*,current_user,org_id,term_id):
    await _authorize(current_user,org_id,(READ,))
    await require_ready(session)
    from .schedule_release_service import configuration
    config=await configuration(session,current_user,org_id,term_id)
    plans=await release_repo.plans(session,current_user,org_id,term_id,READ)
    approved=await effective_days(session,current_user,org_id,term_id)
    grouped={}
    for a,d in await records(session,current_user,org_id,term_id):
        group=grouped.setdefault(a.id,{'id':a.id,'status_code':a.status_code,'created_at':a.created_at,
            'decided_at':a.decided_at,'decided_by':a.decided_by,'can_cancel':a.status_code=='pending' and a.submitted_by==current_user.user_id,'days':[]})
        group['days'].append(day_payload(d)|{'is_current':approved.get(d.occurrence_date) is not None and approved[d.occurrence_date].id==d.id})
    return {'has_published':any(p.published_at is not None and p.status_code=='published' for p in plans),'configuration':config,
        'requests':list(reversed(list(grouped.values())))}

def day_payload(d):
    return {key:getattr(d,key) for key in ('id','occurrence_date','action_code','teaching_date','reason','base_plan_id','base_version_no_snapshot','supersedes_day_id')}

async def validate_days(session,user,org_id,term,days,effective,*,check_links=True):
    for d in days:
        if d.occurrence_date<today():raise Error(f'{d.occurrence_date}已经过去，不能新增、修改或批准历史日期安排',422,'historical_schedule_locked')
        if not term.start_date<=d.occurrence_date<=term.end_date:raise Error('调整日期须在所选学期内',422,'invalid_period')
        if not d.reason.strip():raise Error('请填写每一天调整的原因',422,'invalid_calendar')
        if d.action_code not in {'cancelled','teaching_date'} or (d.action_code=='cancelled' and d.teaching_date is not None) or (
                d.action_code=='teaching_date' and (d.teaching_date is None or not term.start_date<=d.teaching_date<=term.end_date)):
            raise Error('停课不能指定教学日，调休或恢复正常须指定本学期教学日期',422,'invalid_calendar')
        plan=await timetable_repository.current_published_plan(session,org_id,term.id,on_date=d.occurrence_date)
        if plan is None or plan.id!=d.base_plan_id or plan.version_no!=d.base_version_no_snapshot:
            raise Error(f'{d.occurrence_date}的正式课表已变化，请重新提交该日期安排',409,'calendar_plan_changed')
        previous=effective.get(d.occurrence_date)
        if d.supersedes_day_id!=(previous.id if previous else None):
            raise Error(f'{d.occurrence_date}已有新的批准安排，请刷新后重新提交',409,'calendar_revision_conflict')
        if check_links:
            counts=await release_repo.linked_business_counts(session,org_id,term.id,d.occurrence_date,d.occurrence_date,ZONE)
            if any(counts.values()):raise Error(f'{d.occurrence_date}已有请假、考试或调代课安排，请先处理关联业务再调整学校日期安排',409,'calendar_linked_business_exists')

@atomic
async def submit(session,*,current_user,org_id,term_id,request_key,exceptions):
    user=current_user
    await _authorize(user,org_id,(READ,WRITE));await require_ready(session)
    term=await release_repo.lock_term(session,user,org_id,term_id,WRITE)
    if term is None:raise Error('学期不存在或无权访问',404)
    plans=await release_repo.plans(session,user,org_id,term_id,READ)
    if not any(p.published_at is not None and p.status_code=='published' for p in plans):
        raise Error('本学期尚无正式课表，请先发布课表后再添加日期调整',409,'calendar_plan_missing')
    if not 1<=len(exceptions)<=366:raise Error('请添加1至366条需要调整的日期安排',422,'invalid_calendar')
    signature=lambda values:sorted((str(v['occurrence_date']),v['action_code'],str(v.get('teaching_date') or ''),v['reason'].strip()) for v in values)
    previous_request=await repo.by_key(session,user,org_id,request_key)
    if previous_request:
        stored=await repo.days(session,org_id,previous_request.id)
        if previous_request.term_id!=term_id or previous_request.submitted_by!=user.user_id or signature(exceptions)!=signature([day_payload(d) for d in stored]):
            raise Error('该请求编号已用于其他日期安排，请重新打开窗口',409,'request_key_conflict')
        return previous_request
    effective=await effective_days(session,user,org_id,term_id)
    pending={d.occurrence_date for a,d in await records(session,user,org_id,term_id) if a.status_code=='pending'}
    seen=set();days=[]
    for item in exceptions:
        day=item['occurrence_date']
        if day<today():raise Error(f'{day}已经过去，不能新增、修改或批准历史日期安排',422,'historical_schedule_locked')
        if day in seen:raise Error('同一天只能提交一条安排，请合并重复日期',422,'invalid_calendar')
        if day in pending:raise Error(f'{day}已有日期安排正在审批，请先完成或撤销该申请',409,'calendar_pending')
        seen.add(day)
        plan=await timetable_repository.current_published_plan(session,org_id,term_id,on_date=day)
        if plan is None:raise Error(f'{day}没有已发布的正式课表，无法提交日期调整',409,'calendar_plan_missing')
        old=effective.get(day)
        days.append(Day(org_id=org_id,adjustment_id=UUID(int=0),occurrence_date=day,action_code=item['action_code'],
            teaching_date=item.get('teaching_date'),reason=item['reason'].strip(),base_plan_id=plan.id,
            base_version_no_snapshot=plan.version_no,supersedes_day_id=old.id if old else None,
            created_by=user.user_id,updated_by=user.user_id))
    await validate_days(session,user,org_id,term,days,effective)
    row=Adjustment(org_id=org_id,term_id=term_id,request_key=request_key,status_code='pending',submitted_by=user.user_id,
        created_by=user.user_id,updated_by=user.user_id)
    session.add(row);await session.flush()
    for d in days:d.adjustment_id=row.id;session.add(d)
    await session.flush()
    from .schedule_lifecycle_service import workflow_runtime_service
    wf=await workflow_runtime_service.start(business_type_code=BUSINESS_TYPE,business_id=row.id,org_id=org_id,
        current_user=user,session=session,variables={},start_comment='提交学期停课或调休安排，批准后按日期生效')
    row.wf_instance_id=wf.id;session.add(row);await session.flush()
    return row

async def workflow_event(ctx,event):
    try:return await _workflow_event(ctx,event)
    except Exception:
        await ctx.session.rollback()
        raise

async def _workflow_event(ctx,event):
    user=ctx.current_user
    await _authorize(user,ctx.org_id,(READ,WRITE if event in {'started','cancelled'} else APPROVE))
    row=await repo.adjustment(ctx.session,user,ctx.org_id,ctx.business_id)
    if row is None:raise Error('日期调整申请不存在',404)
    term=await release_repo.lock_term(ctx.session,user,ctx.org_id,row.term_id,READ)
    if term is None:raise Error('学期不存在或无权访问',404)
    row=await repo.adjustment(ctx.session,user,ctx.org_id,row.id,lock=True)
    wf=await life_repo.workflow(ctx.session,ctx.instance_id)
    if wf is None or wf.business_id!=row.id or wf.org_id!=row.org_id or wf.business_type_code!=BUSINESS_TYPE or wf.started_by!=row.submitted_by or row.wf_instance_id not in (None,wf.id):
        raise Error('审批任务与日期调整申请不匹配',409,'calendar_approval_invalid')
    if event=='started':
        if user.user_id!=row.submitted_by or row.status_code!='pending':raise Error('不能启动此申请',403)
        row.wf_instance_id=wf.id;ctx.session.add(row);await ctx.session.flush();return
    if user.user_id==row.submitted_by and event!='cancelled':raise Error('请由另一位具有审批权限的人员审核，不能自审',403,'self_approval_denied')
    if event=='cancelled' and user.user_id!=row.submitted_by:raise Error('只能撤销本人申请',403)
    if wf.status_code!=event:raise Error('审批流程尚未完成，请刷新状态',409)
    target={'completed':'approved','rejected':'returned','cancelled':'cancelled'}[event]
    if row.status_code==target:return
    if row.status_code!='pending':raise Error('此申请已经结束，请刷新状态',409)
    if event=='completed':
        effective=await effective_days(ctx.session,user,ctx.org_id,row.term_id)
        changed_days=await repo.days(ctx.session,ctx.org_id,row.id)
        await validate_days(ctx.session,user,ctx.org_id,term,changed_days,effective)
        # 在写入批准状态前保留真实任课；停课后的投影会清空授课教师。
        from .schedule_occurrence_service import query_actual_occurrences
        from .schedule_notice_service import notice_occurrences
        before=[]
        for day in changed_days:
            actual=await query_actual_occurrences(ctx.session,current_user=user,org_id=ctx.org_id,
                date_from=day.occurrence_date,date_to=day.occurrence_date,include_cancelled=True)
            before.extend(await notice_occurrences(ctx.session,user=user,org_id=ctx.org_id,
                day=day.occurrence_date,actual=actual))
    row.status_code=target;row.decided_by=user.user_id;row.decided_at=utc_now();row.updated_at=utc_now();row.updated_by=user.user_id
    ctx.session.add(row);await ctx.session.flush()
    if event=='completed':
        # 批准后预演真实投影；任课/来源/既有变更冲突则整个审批回滚。
        from .schedule_occurrence_service import query_actual_occurrences
        after=[]
        for day in changed_days:
            try:
                actual=await query_actual_occurrences(ctx.session,current_user=user,org_id=ctx.org_id,
                    date_from=day.occurrence_date,date_to=day.occurrence_date,include_cancelled=True)
                after.extend(await notice_occurrences(ctx.session,user=user,org_id=ctx.org_id,
                    day=day.occurrence_date,actual=actual))
            except Error as exc:
                if '同一模板' in exc.message:
                    raise Error('调休日与原教学日重复上课；请把原教学日一并登记停课，或另行申请补课',409,'calendar_duplicate_teaching_day') from exc
                raise
        from .schedule_notice_service import notify_calendar_adjustment
        from .lesson_resource_service import validate_published_resources
        from datetime import timedelta
        dates = [day.occurrence_date for day in changed_days]
        await validate_published_resources(ctx.session, user, ctx.org_id, min(dates), max(dates) + timedelta(days=1))
        await notify_calendar_adjustment(ctx.session,adjustment=row,days=changed_days,
            before=before,after=after,actor_id=user.user_id)
        from .lesson_resource_todos import changed
        await changed(ctx.session, ctx.org_id)
