"""学生一次生成及审批后自动生成，复用画像文本与现有模型，持久排队后执行。"""
import logging
from types import SimpleNamespace
from app.core.exceptions import AppException
from app.core.rate_limit import enforce_fixed_window_rate_limit
from app.framework.db.models import utc_now
from app.framework.db.session import get_session_context
from app.framework.harness_context import is_model_request
from redis.exceptions import RedisError
from . import league_generation_repository as repo, league_repository as leagues, league_draft_llm as llm
from .league_generation_models import EduStuLeagueDraftGeneration as Job
from .student_portrait_service import student_portrait_service as portraits

logger = logging.getLogger(__name__)
KINDS = {'application', 'volunteer'}


def stage_allows(kind, status, political=None):
    if political in {'共青团员', '中共党员'}:
        return False
    return status in ({'not_applied', 'rejected', 'application_submitted'} if kind == 'application' else {'interview_pending', 'volunteer_pending'})


def available(kind, status, content, job, political=None):
    allowed = stage_allows(kind, status, political)
    used = job is not None and job.completed_at is not None
    pending = job is not None and job.status_code in {'queued', 'generating'}
    return {'state': job.status_code if job else ('saved' if content else 'available'),
        'remaining': 0 if used else 1,
        'can_generate': bool(allowed and not content and not used and not pending),
        'message': job.error_message if job else None}


async def request(student_id, kind, user):
    if kind not in KINDS:
        raise AppException('不支持的文书类型', 422)
    if is_model_request() or leagues.MOBILE_DRAFT_PERMISSION not in user.permissions:
        raise AppException('请由学生本人在团员申请页面生成参考稿', 403)
    async with get_session_context() as session:
        student = await leagues.own_student(session, student_id, user, lock=True)
        if student is None:
            raise AppException('只能生成本人在籍学生的入团文书', 403)
        application = await repo.application(session, student.id, lock=True)
        if application and application.org_id != student.org_id:
            raise AppException('学生所属学校已变化，请联系团委', 409)
        status = application.status_code if application else 'not_applied'
        job = await repo.get(session, student.id, kind, lock=True)
        if job and job.org_id != student.org_id:
            raise AppException('学生所属学校已变化，请联系团委', 409)
        if job and job.completed_at is not None:
            raise AppException('这份文书的一次生成机会已使用', 409)
        if job and job.status_code in {'queued', 'generating'}:
            return {'state': job.status_code}
        if not stage_allows(kind, status, student.political_status):
            raise AppException('当前入团阶段不能生成这份文书', 409)
        if application and getattr(application, f'{kind}_draft'):
            raise AppException('已有个人参考稿，请直接查看；如需修改请联系老师', 409)
        reference = await portraits.league_writing_reference(session, student)
        llm.writing_text(reference['plain_text'])
        try:
            await enforce_fixed_window_rate_limit(namespace='league-draft-mobile',
                key_parts=[str(user.tenant_id), user.tenant_schema, str(student.id)], limit=3, window_seconds=3600,
                message='生成请求过于频繁，请稍后重试')
        except RedisError:
            raise AppException('起草服务暂时不可用，请稍后重试', 503) from None
        if job is None:
            job = Job(org_id=student.org_id, student_id=student.id, draft_kind_code=kind,
                source_key='student', requested_by=user.user_id, created_by=user.user_id, updated_by=user.user_id)
        job.source_key, job.requested_by, job.updated_by = 'student', user.user_id, user.user_id
        repo.update(job, 'queued')
        await repo.save(session, job)
        await session.commit()
        return {'state': job.status_code}


async def enqueue_approved(session, application, actor_id=None):
    """随本次审批一起提交；模型失败不回滚审批，不扫描补生成历史申请。"""
    if application.volunteer_draft:
        return
    if await repo.get(session, application.student_id, 'volunteer') is not None:
        return
    await repo.enqueue_approval(session, application, actor_id)


async def _prepare():
    async with get_session_context() as session:
        now = utc_now()
        candidate = await repo.next_candidate(session, now)
        if candidate is None:
            return None
        student_id, kind = candidate
        # 与学生请求、教师编辑保持学生→任务→申请的顺序，模型调用前提交释放所有锁。
        student = await repo.student(session, student_id, lock=True)
        job = await repo.get(session, student_id, kind, lock=True)
        if job is None or not repo.claimable(job, now):
            return None
        job.attempt_count += 1
        job.started_at = now
        repo.update(job, 'generating')
        application = await repo.application(session, student_id, lock=True)
        if kind not in KINDS:
            repo.update(job, 'failed', '不支持的文书类型，请联系团委')
        elif (student is None or student.org_id != job.org_id or student.status_code != 'enrolled'
                or (application and application.org_id != job.org_id)):
            repo.update(job, 'failed', '学生档案或学校已变化，请联系团委')
        elif application and getattr(application, f'{kind}_draft'):
            repo.update(job, 'skipped', '已有个人参考稿，保留原稿')
        elif not stage_allows(kind, application.status_code if application else 'not_applied', student.political_status):
            repo.update(job, 'skipped', '入团阶段已变化，未生成文书')
        else:
            try:
                reference = await portraits.league_writing_reference(session, student)
                llm.writing_text(reference['plain_text'])
            except AppException as error:
                repo.update(job, 'failed', error.message[:256])
        await repo.save(session, job)
        await session.commit()
        if job.status_code != 'generating':
            return False
        return SimpleNamespace(student_id=student_id, org_id=job.org_id, kind=kind,
            attempt=job.attempt_count, portrait_id=reference['portrait_id'], text=reference['plain_text'],
            application_updated_at=application.updated_at if application else None,
            actor_id=job.requested_by)


async def _finish(work, content=None, error=None):
    async with get_session_context() as session:
        student = await repo.student(session, work.student_id, lock=True)
        job = await repo.get(session, work.student_id, work.kind, lock=True)
        if (job is None or job.status_code != 'generating' or job.completed_at is not None
                or job.attempt_count != work.attempt):
            return
        application = await repo.application(session, work.student_id, lock=True)
        if error:
            repo.update(job, 'failed', error[:256])
        elif (student is None or student.org_id != work.org_id or student.status_code != 'enrolled'
                or (application and application.org_id != work.org_id)):
            repo.update(job, 'failed', '学生档案或学校已变化，请联系团委')
        elif application and (getattr(application, f'{work.kind}_draft')
                or application.updated_at != work.application_updated_at):
            repo.update(job, 'skipped', '生成期间办理记录已修改，保留原稿；本次未消耗机会')
        elif not stage_allows(work.kind, application.status_code if application else 'not_applied', student.political_status):
            repo.update(job, 'skipped', '入团阶段已变化，未保存文书')
        else:
            try:
                latest = await portraits.league_writing_reference(session, student)
            except AppException:
                latest = None
            if latest is None or latest['portrait_id'] != work.portrait_id:
                repo.update(job, 'failed', '生成期间学生画像已更新，请重新生成；本次未消耗机会')
            else:
                if application is None:
                    from .models import EduStuLeagueApplication
                    application = EduStuLeagueApplication(student_id=student.id, org_id=student.org_id,
                        status_code='not_applied', created_by=work.actor_id)
                setattr(application, f'{work.kind}_draft', content)
                application.updated_at, application.updated_by = utc_now(), work.actor_id
                await repo.save(session, application)
                job.completed_at, job.portrait_id = utc_now(), work.portrait_id
                repo.update(job, 'succeeded')
        await repo.save(session, job)
        await session.commit()


async def run_pending():
    for _ in range(3):
        work = await _prepare()
        if work is None:
            break
        if work is False:
            continue
        try:
            content, _ = await llm.generate(work.kind, work.text)
        except AppException as error:
            await _finish(work, error=error.message)
        except Exception:
            logger.error('入团文书生成异常 student_id=%s kind=%s', work.student_id, work.kind)
            await _finish(work, error='AI生成失败，请稍后重试；本次未消耗机会')
        else:
            await _finish(work, content=content)
