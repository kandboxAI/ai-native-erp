"""访谈事实公开读取契约：同学生、同组织、访谈日期不晚于取数日，AI 摘要就绪且录音校对版本匹配。"""
import hashlib
import json
from sqlmodel import select
from app.framework.datetime_local import local_now
from .models import EduClassLog
from .recording_models import EduClassLogRecording
from .schemas import INTERVIEW_TYPES
from .summary_rules import source_hash


async def ensure_ready(session, user, student_id, org_id, cutoff):
    from .repository import query
    from app.core.exceptions import AppException
    if "class_log:detail" not in user.permissions:
        return
    states = (await session.exec(query(user, "class_log:detail").where(EduClassLog.student_id == student_id,
        EduClassLog.org_id == org_id, EduClassLog.can_use_in_portrait.is_(True), EduClassLog.log_type.in_(INTERVIEW_TYPES), EduClassLog.created_at <= cutoff,
        EduClassLog.date <= cutoff.astimezone(local_now().tzinfo).date())
        .order_by(EduClassLog.date.desc(), EduClassLog.id.desc()).limit(30))).all()
    audio_ids = set((await session.exec(select(EduClassLogRecording.log_id).where(
        EduClassLogRecording.log_id.in_([log.id for log in states]), EduClassLogRecording.org_id == org_id,
        EduClassLogRecording.deleted_at.is_(None)))).all()) if states else set()
    if any(log.id in audio_ids and (log.portrait_summary_status_code in {"pending", "processing"}
            or (log.portrait_summary.strip() and log.portrait_summary_status_code not in {"succeeded", "not_applicable"}))
            for log in states):
        raise AppException("部分访谈需要完成转写、身份标注或重新总结，请先处理完成，再更新学生画像；现有画像保持不变", 409)


async def confirmed_sources(session, user, student_id, org_id, cutoff):
    from .repository import query
    if "class_log:detail" not in user.permissions:
        return []
    logs = (await session.exec(query(user, "class_log:detail").where(EduClassLog.student_id == student_id,
        EduClassLog.org_id == org_id, EduClassLog.can_use_in_portrait.is_(True), EduClassLog.log_type.in_(INTERVIEW_TYPES),
        EduClassLog.created_at <= cutoff, EduClassLog.date <= cutoff.astimezone(local_now().tzinfo).date()).order_by(EduClassLog.date.desc(), EduClassLog.id.desc()).limit(30))).all()
    if not logs:
        return []
    recordings = (await session.exec(select(EduClassLogRecording).where(
        EduClassLogRecording.log_id.in_([log.id for log in logs]), EduClassLogRecording.org_id == org_id,
        EduClassLogRecording.deleted_at.is_(None)).order_by(EduClassLogRecording.log_id, EduClassLogRecording.id))).all()
    by_log = {}
    for record in recordings:
        by_log.setdefault(record.log_id, []).append(record)
    result = []
    for log in logs:
        records = by_log.get(log.id, [])
        if records:
            if log.portrait_summary_status_code != "succeeded" or not log.portrait_summary_generated_at \
                    or log.portrait_summary_generated_at > cutoff or not log.portrait_summary.strip() \
                    or any(r.status_code != "succeeded" for r in records) \
                    or source_hash(log, records) != log.portrait_summary_source_hash:
                continue
            summary = log.portrait_summary[:2000]
        else:
            summary = log.content.strip()
            if not summary:
                continue
        fingerprint = hashlib.sha256(json.dumps([str(log.id), source_hash(log, records), summary,
            [(str(r.id), r.version_no) for r in records]], ensure_ascii=False).encode()).hexdigest()
        result.append({"log_id": log.id, "recording_ids": [r.id for r in records],
                       "hash": fingerprint, "date": log.date.isoformat(), "summary": summary[:600], "is_truncated": len(summary) > 600})
    return result
