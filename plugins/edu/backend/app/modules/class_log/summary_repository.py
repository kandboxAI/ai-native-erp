"""摘要任务与当前证据读取；日志行锁串行化编辑、转写校对和摘要领取。"""
from datetime import timedelta
from sqlmodel import select
from app.framework.db.models import utc_now
from .models import EduClassLog
from . import recording_repository as recordings
from .summary_rules import source_hash, eligibility, evidence


async def context(session, log):
    rows = await recordings.recordings_for_log(session, log)
    segments = {r.id: await recordings.segments_for_recording(session, r) for r in rows if r.status_code == "succeeded"}
    state, error = eligibility(log, rows, segments)
    return state, error, source_hash(log, rows), rows, segments


async def queue(session, log, user, *, retry=False):
    state, error, fingerprint, _, _ = await context(session, log)
    if state == "pending" and not retry:
        state = "ready_summary"
    same = log.portrait_summary_source_hash == fingerprint
    if same and log.portrait_summary_status_code == "processing" and log.portrait_summary_started_at \
            and log.portrait_summary_started_at > utc_now() - timedelta(minutes=5):
        return
    if same and not retry and log.portrait_summary_status_code in {"pending", "processing", "succeeded"}:
        return
    log.portrait_summary_status_code = state
    log.portrait_summary_source_hash = fingerprint
    log.portrait_summary_error = error
    log.portrait_summary_started_at = None
    log.portrait_summary_generated_at = None
    log.portrait_summary_requested_by = user.user_id
    if state == "manual":
        log.portrait_summary = log.content.strip()
        log.portrait_summary_model = ""
        log.portrait_summary_generated_at = utc_now()
    session.add(log)
    await session.flush()


async def claim(session, log, user):
    if log.portrait_summary_status_code == "processing" and log.portrait_summary_started_at \
            and log.portrait_summary_started_at > utc_now() - timedelta(minutes=5):
        return None
    state, error, fingerprint, rows, segments = await context(session, log)
    if state != "pending":
        await queue(session, log, user)
        return None
    if log.portrait_summary_status_code == "succeeded" and log.portrait_summary_source_hash == fingerprint:
        return None
    if log.portrait_summary_status_code not in {"pending", "processing"}:
        return None
    payload = evidence(log, rows, segments)
    if payload is None:
        log.portrait_summary_status_code, log.portrait_summary_error = "failed", "访谈文本过长，请拆分访谈记录后总结"
        session.add(log)
        return None
    log.portrait_summary_source_hash = fingerprint
    log.portrait_summary_started_at = utc_now()
    log.portrait_summary_status_code, log.portrait_summary_error = "processing", ""
    session.add(log)
    await session.flush()
    return fingerprint, log.portrait_summary_started_at, payload


async def finish(session, log, claim_data, summary, model):
    fingerprint, started, _ = claim_data
    if log.portrait_summary_status_code != "processing" or log.portrait_summary_started_at != started \
            or log.portrait_summary_source_hash != fingerprint:
        return False
    state, _, current, _, _ = await context(session, log)
    if state != "pending" or current != fingerprint:
        return False
    from .summary_rules import protected_text
    log.portrait_summary = protected_text(summary, [log.student_name, log.teacher])
    log.portrait_summary_model, log.portrait_summary_status_code = model, "succeeded"
    log.portrait_summary_generated_at = utc_now()
    log.portrait_summary_error = ""
    session.add(log)
    await session.flush()
    return True


async def fail(session, log_id, message, claim_data=None, expected=None, *, previous_generated_at=None):
    log = (await session.exec(select(EduClassLog).where(EduClassLog.id == log_id,
        EduClassLog.deleted_at.is_(None)).with_for_update())).first()
    if log is None:
        return
    if claim_data and (log.portrait_summary_source_hash != claim_data[0]
            or log.portrait_summary_started_at != claim_data[1] or log.portrait_summary_status_code != "processing"):
        return
    if not claim_data and (expected is None or
            (log.portrait_summary_source_hash, log.portrait_summary_requested_by, log.portrait_summary_started_at) != tuple(expected)
            or log.portrait_summary_status_code not in {"pending", "processing", "not_applicable"}):
        return
    log.portrait_summary_status_code = "succeeded" if previous_generated_at else "failed"
    if previous_generated_at:
        log.portrait_summary_generated_at = previous_generated_at
    log.portrait_summary_error = message[:300]
    session.add(log)
