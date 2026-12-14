"""持久 AI 摘要任务；离开页面仍执行，原录音及转写不因总结失败丢失。"""
from app.core.exceptions import AppException
from app.framework.db.session import get_session_context
from app.framework.harness_context import is_model_request
from app.framework.db.models import utc_now
from .schemas import INTERVIEW_TYPES

from . import summary_repository as repo, repository, summary_llm



async def current_actor(claims):
    from app.auth.service import build_authenticated_user
    if not claims:
        raise AppException("摘要任务记录人已不可用", 403)
    user = await build_authenticated_user(claims)
    if "edu" not in user.enabled_plugin_keys or "class_log:detail" not in user.permissions \
            or not {"class_log:create", "class_log:update"}.intersection(user.permissions):
        raise AppException("摘要任务记录人权限已变化，请有权限的人员重试", 403)
    return user


async def retry(log_id, user):
    """仅显式按钮发起总结，接口等待完成，不依赖后台轮询任务。"""
    if is_model_request():
        raise AppException("访谈总结仅允许人工触发", 403)
    async with get_session_context() as session:
        log = await repository.require_log(session, log_id, user, "class_log:update", lock=True)
        await repository.require_log(session, log_id, user, "class_log:detail")
        state, error, fingerprint, _, _ = await repo.context(session, log)
        if state != "pending":
            raise AppException(error or "手写总结直接作为画像依据，无需 AI 总结", 409)
        previous_generated_at = (
            log.portrait_summary_generated_at
            if log.portrait_summary_status_code == "succeeded" and log.portrait_summary_source_hash == fingerprint
            else None
        )
        await repo.queue(session, log, user, retry=True)
        claim_data = await repo.claim(session, log, user)
        if not claim_data:
            if previous_generated_at and log.portrait_summary_status_code == "failed":
                log.portrait_summary_status_code = "succeeded"
                log.portrait_summary_generated_at = previous_generated_at
            await session.commit()
            raise AppException(log.portrait_summary_error or "总结正在进行，请稍后刷新", 409)
        await session.commit()
    try:
        summary, model = await summary_llm.summarize(claim_data[2])
        fresh = await current_actor({"sub": str(user.auth_user_id), "tenant_id": str(user.tenant_id)})
        async with get_session_context() as session:
            log = await repository.require_log(session, log_id, fresh, "class_log:update", lock=True)
            await repository.require_log(session, log_id, fresh, "class_log:detail")
            if not await repo.finish(session, log, claim_data, summary, model):
                raise AppException("访谈内容已变化，请确认发言人身份后重新点击 AI 总结", 409)
            from app.modules.education.league_workflow import finish_interview
            await finish_interview(session, log, fresh)
            repository.touch(log, fresh)
            result = await repository.item(session, log)
            await session.commit()
            return result
    except Exception as exc:
        message = exc.message if isinstance(exc, AppException) else "访谈总结暂未完成，请稍后重试"
        async with get_session_context() as session:
            await repo.fail(session, log_id, message, claim_data, previous_generated_at=previous_generated_at)
            await session.commit()
        raise AppException(message, exc.status_code if isinstance(exc, AppException) else 502) from None

async def edit(log_id, body, user):
    if is_model_request():
        raise AppException("访谈总结仅允许人工编辑", 403)
    async with get_session_context() as session:
        log = await repository.require_log(session, log_id, user, "class_log:update", lock=True)
        await repository.require_log(session, log_id, user, "class_log:detail")
        repository.check_version(log, body.expected_version)
        if log.log_type not in INTERVIEW_TYPES or not log.student_id:
            raise AppException("仅支持编辑关联学生的访谈总结", 409)
        state, error, fingerprint, recordings, _ = await repo.context(session, log)
        if log.portrait_summary_status_code == "processing":
            raise AppException("总结正在生成，请稍后再编辑", 409)
        if recordings:
            if state != "pending" or not log.portrait_summary.strip():
                raise AppException(error or "请先生成访谈总结", 409)
            log.portrait_summary = body.content
            log.portrait_summary_model = ""
            log.portrait_summary_status_code = "succeeded"
            log.portrait_summary_source_hash = fingerprint
            log.portrait_summary_generated_at = utc_now()
            log.portrait_summary_error = ""
        else:
            if log.parent_visible and not log.parent_summary:
                log.parent_summary = log.content
            log.content = body.content
            await repo.queue(session, log, user)
        repository.touch(log, user)
        session.add(log)
        result = await repository.item(session, log)
        await session.commit()
        return result


async def update_portrait(log_id, source_hash, user):
    if is_model_request():
        raise AppException("请由人工确认是否更新学生画像", 403)
    async with get_session_context() as session:
        log = await repository.require_log(session, log_id, user, "class_log:detail", lock=True)
        state, _, current, _, _ = await repo.context(session, log)
        if current != source_hash or (state != "manual" and (state != "pending"
                or log.portrait_summary_status_code != "succeeded" or not log.portrait_summary.strip()
                or log.portrait_summary_source_hash != source_hash)):
            raise AppException("访谈摘要尚未就绪或已变化，请等待重新总结后再更新画像", 409)
        student_id = log.student_id
    from app.modules.education.student_portrait_service import student_portrait_service
    # 不复制画像生成逻辑；沿用学生权限、范围、画像本地版本及访谈二次校验。
    return await student_portrait_service.generate(user, str(student_id))
