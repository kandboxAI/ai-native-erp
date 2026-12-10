"""审批版课表HTTP：单请求单事务，错误回滚，成功提交后才返回。"""
from datetime import date, timedelta
from uuid import UUID
from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from fastapi.encoders import jsonable_encoder

from app.auth.dependencies import get_current_user, require_permissions
from app.auth.schemas import AuthenticatedUser
from app.core.response import success_response
from app.core.exceptions import AppException
from app.framework.db.session import get_session_context
from . import schedule_lifecycle_service as lifecycle
from . import schedule_release_workflow
from . import schedule_calendar_adjustment_workflow
from . import schedule_lifecycle_workflow  # noqa: F401 -- owning-module registration
from .schedule_lifecycle_service import rows,repo,Request,Notice,Calendar
from .schedule_snapshot_service import READ,WRITE,_authorize,freeze_schedule_plan,read_schedule_plan_snapshot
from .entry_origin_service import prepare_plan_origins as prepare_new_origins
from .schedule_snapshot_models import EduSchedulePlanSnapshot
from .schedule_lifecycle_schemas import (FreezeBody,CalendarBody,SubmitBody,WithdrawalBody,
    ChangeSubmitBody,RetryNoticeBody)
from .schedule_occurrence_service import query_actual_occurrences,submit_occurrence_change
from .schedule_notice_service import deliver_schedule_notice

router=APIRouter(prefix='/schedule-lifecycle',tags=['schedule-lifecycle'])


@router.get('/context')
async def context(current_user:AuthenticatedUser=Depends(require_permissions([READ]))):
    from .timetable_service import resolve_school_org
    org_id=await resolve_school_org(current_user,READ)
    await _authorize(current_user,org_id,(READ,))
    return success_response({'org_id':org_id})


@router.get('/options')
async def options(org_id:UUID,current_user:AuthenticatedUser=Depends(require_permissions([READ]))):
    async def action(session):
        return await repo.options(session,current_user,READ,org_id)
    return await perform(current_user,org_id,action)


def request_payload(row):
    return {key:getattr(row,key) for key in ('id','request_kind_key','snapshot_id','calendar_revision_id',
        'applicability_id','valid_from','valid_to','status_code','wf_instance_id')}


async def perform(user, org_id, action, *, write=False):
    async with get_session_context() as session:
        try:
            await _authorize(user,org_id,(READ,))
            if not await repo.ready(session):
                missing=await repo.readiness_issues(session)
                detail='；'.join(missing)
                raise lifecycle.ScheduleLifecycleError(
                    '课表发布暂不可用：'+(detail or '数据库结构尚未就绪')+
                    '。请管理员在当前登录租户重新检查并更新数据库，完成后重启后端再试',
                    409,'schedule_migration_required')
            value=await action(session)
            payload=jsonable_encoder(value)
            if write:
                await session.commit()
            return success_response(payload)
        except AppException as exc:
            if write:
                await session.rollback()
            return JSONResponse(status_code=exc.status_code,content={
                'code':exc.status_code,'message':exc.message,
                'data':{'reason_key':getattr(exc,'reason_key','schedule_action_failed'),
                    'issues':getattr(exc,'issues',[])},
            })
        except Exception:
            if write:
                await session.rollback()
            raise


@router.get('/state')
async def state(org_id:UUID,current_user:AuthenticatedUser=Depends(require_permissions([READ]))):
    async with get_session_context() as session:
        await _authorize(current_user,org_id,(READ,))
        if not await repo.ready(session):
            missing=await repo.readiness_issues(session)
            return success_response({'ready':False,'message':'课表发布暂不可用：'+('；'.join(missing) or '数据库结构尚未就绪')+'。请管理员更新当前登录租户的数据库后重启后端', 'snapshots':[],
                'calendars':[],'requests':[],'notices':[]})
    async def action(session):
        from .schedule_source_models import EduSchedulePlanApproval as Approval,EduSchedulePlanEffectivity as Effectivity,EduSchedulePlanRevision as Revision
        snapshots=await rows(session,current_user,org_id,EduSchedulePlanSnapshot)
        calendars=await rows(session,current_user,org_id,Calendar)
        requests=await rows(session,current_user,org_id,Request)
        notices=await rows(session,current_user,org_id,Notice)
        approvals=await rows(session,current_user,org_id,Approval)
        effects=await rows(session,current_user,org_id,Effectivity)
        revisions={r.id:r for r in await rows(session,current_user,org_id,Revision)}
        apps={r.id:r for r in await rows(session,current_user,org_id,lifecycle.Applicability)}
        headers={s.id:s for s in snapshots}
        review_rows=[]
        for request in requests:
            payload=request_payload(request)
            revision_id=headers[request.snapshot_id].plan_revision_id if request.snapshot_id in headers else None
            if request.applicability_id not in apps or revision_id not in revisions:
                raise lifecycle.ScheduleLifecycleError('申请的适用范围或修订依据缺失，不能显示为正常记录')
            payload['class_id']=apps[request.applicability_id].class_id
            payload['version_no']=revisions[revision_id].version_no_snapshot
            bound={a.id for a in approvals if a.applicability_id==request.applicability_id and a.plan_revision_id==revision_id}
            payload['effective_periods']=[{'valid_from':e.valid_from,'valid_to':e.valid_to,'status_code':e.status_code}
                for e in effects if e.approval_id in bound] if request.request_kind_key=='schedule' else []
            review_rows.append(payload)
        return {'ready':True,'snapshots':[{'id':r.id,'plan_revision_id':r.plan_revision_id,
            'plan_id':revisions[r.plan_revision_id].plan_id,'version_no':revisions[r.plan_revision_id].version_no_snapshot,
            'school_timezone':r.school_timezone_snapshot} for r in snapshots],
            'calendars':[{'id':r.id,'snapshot_id':r.snapshot_id,'revision_no':r.revision_no} for r in calendars],
            'requests':review_rows,
            'notices':[{'id':r.id,'request_id':r.request_id,'status_code':r.status_code,
                'attempt_count':r.attempt_count,'last_error_key':r.last_error_key} for r in notices]}
    return await perform(current_user,org_id,action)


@router.post('/freeze')
async def freeze(body:FreezeBody,current_user:AuthenticatedUser=Depends(require_permissions([WRITE]))):
    async def action(session):
        await lifecycle.validate_legacy_constraints(session,current_user,body.org_id,body.plan_id)
        if body.declare_new_origins:
            await prepare_new_origins(session,current_user,body.org_id,body.plan_id)
        result=await freeze_schedule_plan(session,current_user=current_user,
            **body.model_dump(exclude={'declare_new_origins'}))
        return {'snapshot_id':result.header.get('id'),'plan_revision_id':result.revision.get('id')}
    return await perform(current_user,body.org_id,action,write=True)




@router.get('/snapshots/{snapshot_id}')
async def snapshot(snapshot_id:UUID,org_id:UUID,current_user:AuthenticatedUser=Depends(require_permissions([READ]))):
    async def action(session):
        frozen=await read_schedule_plan_snapshot(session,current_user=current_user,org_id=org_id,snapshot_id=snapshot_id)
        return {'header':dict(frozen.header.values),'revision':dict(frozen.revision.values),
            'entries':[dict(r.values) for r in frozen.entries],'slots':[dict(r.values) for r in frozen.slots]}
    return await perform(current_user,org_id,action)


@router.post('/calendars')
async def calendar(body:CalendarBody,current_user:AuthenticatedUser=Depends(require_permissions([WRITE]))):
    async def action(session):
        values=body.model_dump();values['exceptions']=tuple(values['exceptions'])
        row=await lifecycle.create_calendar(session,current_user=current_user,**values)
        return {'id':row.id,'revision_no':row.revision_no,'exception_count':row.exception_count_snapshot}
    return await perform(current_user,body.org_id,action,write=True)


@router.post('/requests')
async def submit(body:SubmitBody,current_user:AuthenticatedUser=Depends(require_permissions([WRITE]))):
    async def action(session):
        raise lifecycle.ScheduleLifecycleError('请回到“课表编制”，点击“发布课表”。系统会自动判断首次发布或整版送审，无需逐班级提交。',409,'use_unified_publication')
    return await perform(current_user,body.org_id,action,write=True)


@router.post('/changes')
async def change(body:ChangeSubmitBody,current_user:AuthenticatedUser=Depends(require_permissions([WRITE]))):
    async def action(session):
        values=body.model_dump();values['changes']=tuple(values['changes'])
        row=await submit_occurrence_change(session,current_user=current_user,**values)
        return request_payload(row)
    return await perform(current_user,body.org_id,action,write=True)


@router.post('/requests/{request_id}/withdraw')
async def withdraw(request_id:UUID,body:WithdrawalBody,
                   current_user:AuthenticatedUser=Depends(require_permissions([lifecycle.APPROVE]))):
    async def action(session):
        row=await lifecycle.withdraw_schedule(session,current_user=current_user,request_id=request_id,**body.model_dump())
        return request_payload(row)
    return await perform(current_user,body.org_id,action,write=True)


@router.get('/occurrences')
async def occurrences(org_id:UUID,date_from:date,date_to:date,class_id:UUID|None=None,
    teacher_id:UUID|None=None,room_id:UUID|None=None,include_cancelled:bool=False,
    current_user:AuthenticatedUser=Depends(require_permissions([READ]))):
    async def action(session):
        result=await query_actual_occurrences(session,current_user=current_user,org_id=org_id,
            date_from=date_from,date_to=date_to,class_id=class_id,teacher_id=teacher_id,
            room_id=room_id,include_cancelled=include_cancelled)
        from .schedule_release_service import legacy_notice
        hint=await legacy_notice(session,current_user,org_id,date_from,date_to)
        return {'managed_only':True,'legacy_hint':hint,'list':[{
            'occurrence_key':r.occurrence_key,'related_occurrence_key':r.related_occurrence_key,
            'source_request_id':r.source_request_id,'entry_id':r.entry_id,'class_id':r.class_id,
            'offering_id':r.offering_id,'course_id':r.course_id,'room_id':r.room_id,
            'execution_date':r.execution_date,'starts_at':r.starts_at,'ends_at':r.ends_at,
            'duties':[{'teacher_id':teacher,'role':role} for teacher,role in r.duties],
            'scheduled_teaching_periods':r.scheduled_teaching_periods,'kind':r.kind,
        } for r in result]}
    return await perform(current_user,org_id,action)


@router.post('/notices/{job_id}/retry')
async def retry(job_id:UUID,body:RetryNoticeBody,
                current_user:AuthenticatedUser=Depends(require_permissions([lifecycle.APPROVE]))):
    async def action(session):
        job=await deliver_schedule_notice(session,current_user=current_user,org_id=body.org_id,job_id=job_id)
        return {'id':job.id,'status_code':job.status_code,'last_error_key':job.last_error_key}
    return await perform(current_user,body.org_id,action,write=True)


from . import schedule_release_service as release_service
from .schedule_lifecycle_schemas import PublishBody, TermCalendarBody, Command
from . import schedule_calendar_adjustment_service as calendar_adjustments
from pydantic import Field
from .schedule_lifecycle_schemas import CalendarException

class CalendarAdjustmentBody(Command):
    term_id: UUID
    request_key: UUID
    exceptions: list[CalendarException]=Field(min_length=1,max_length=366)

@router.get('/calendar-adjustments')
async def calendar_adjustment_state(org_id:UUID,term_id:UUID,user=Depends(require_permissions([READ]))):
    async def action(session):return await calendar_adjustments.state(session,current_user=user,org_id=org_id,term_id=term_id)
    return await perform(user,org_id,action)

@router.post('/calendar-adjustments')
async def submit_calendar_adjustment(body:CalendarAdjustmentBody,user=Depends(require_permissions([WRITE]))):
    async def action(session):
        row=await calendar_adjustments.submit(session,current_user=user,**body.model_dump())
        return {'id':row.id,'status_code':row.status_code,'message':'日期安排已提交审批；批准前课表保持原安排'}
    return await perform(user,body.org_id,action,write=True)

@router.post('/calendar-adjustments/{identity}/cancel')
async def cancel_calendar_adjustment(identity:UUID,body:Command,user=Depends(require_permissions([WRITE]))):
    async def action(session):
        await calendar_adjustments.require_ready(session)
        row=await calendar_adjustments.repo.adjustment(session,user,body.org_id,identity)
        if row is None or row.submitted_by!=user.user_id:raise lifecycle.ScheduleLifecycleError('只能撤销本人申请',403)
        if row.status_code!='pending':raise lifecycle.ScheduleLifecycleError('此申请已结束，请刷新状态')
        await lifecycle.workflow_runtime_service.cancel_by_business(business_type_code=calendar_adjustments.BUSINESS_TYPE,
            business_id=row.id,current_user=user,session=session)
        return {'message':'已撤销日期安排申请，现行课表保持原安排'}
    return await perform(user,body.org_id,action,write=True)

@router.get('/publication-context')
async def publication_context(org_id:UUID,plan_id:UUID,user=Depends(require_permissions([WRITE]))):
    async def action(session):
        return await release_service.preview(session,current_user=user,org_id=org_id,plan_id=plan_id)
    return await perform(user,org_id,action)

@router.post('/publish')
async def publish_version(body:PublishBody,user=Depends(require_permissions([WRITE]))):
    async def action(session):
        try:
            release=await release_service.publish(session,current_user=user,**body.model_dump())
        except AppException as exc:
            from .entry_origin_service import EntryOriginError
            from .weekly_occurrence_domain import WeeklyOccurrenceError
            from .schedule_snapshot_service import ScheduleSnapshotError
            if isinstance(exc,EntryOriginError) and exc.reason_key in {'source_not_ready','overlap'}:
                raise lifecycle.ScheduleLifecycleError(
                    '课表的历史关联无法自动确认。请从正在使用的课表点击“调整课表”建立草稿；若仍失败，请联系管理员核对版本关联。',
                    409,'release_source_needs_review') from exc
            if isinstance(exc,WeeklyOccurrenceError) and exc.reason_key=='source_not_ready':
                raise lifecycle.ScheduleLifecycleError(
                    '作息或连排安排不完整。请检查课程的开始节次、连续节数和起止时间；连排不能跨越长时间休息。',
                    409,'release_time_needs_review') from exc
            if isinstance(exc,ScheduleSnapshotError):
                message=exc.message.replace('课表冻结','课表定稿').replace('候选模板日','上课日期')
                raise lifecycle.ScheduleLifecycleError(message,exc.status_code,exc.reason_key) from exc
            raise
        return {'id':release.id,'status_code':release.status_code,'valid_from':release.valid_from,
            'requires_review':release.decision_kind_key=='replacement',
            'message':'已提交审批，审核期间继续使用原课表' if release.status_code=='pending' else '课表已发布'}
    return await perform(user,body.org_id,action,write=True)

@router.get('/term-calendar')
async def term_calendar(org_id:UUID,term_id:UUID,user=Depends(require_permissions([READ]))):
    async def action(session):return await release_service.configuration(session,user,org_id,term_id)
    return await perform(user,org_id,action)

@router.post('/term-calendar')
async def save_term_calendar(body:TermCalendarBody,user=Depends(require_permissions([WRITE]))):
    async def action(session):
        values=body.model_dump();values['exceptions']=tuple(values['exceptions'])
        return await release_service.save_configuration(session,current_user=user,**values)
    return await perform(user,body.org_id,action,write=True)


@router.post('/publications/{release_id}/cancel')
async def cancel_publication(release_id:UUID,body:Command,user=Depends(require_permissions([WRITE]))):
    async def action(session):
        release=await lifecycle.one(session,user,body.org_id,release_service.Release,release_id)
        if release.submitted_by!=user.user_id:
            raise lifecycle.ScheduleLifecycleError('只能撤销自己提交的课表',403)
        if release.status_code!='pending':
            raise lifecycle.ScheduleLifecycleError('此申请已经结束，请刷新版本记录')
        await lifecycle.workflow_runtime_service.cancel_by_business(business_type_code=release_service.BUSINESS_TYPE,
            business_id=release.id,current_user=user,session=session)
        return {'message':'已撤销发布申请，原课表继续使用'}
    return await perform(user,body.org_id,action,write=True)
