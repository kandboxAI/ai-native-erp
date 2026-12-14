"""录音与逐句转写持久化；所有入口先校验所属班务日志和数据范围。"""
from sqlmodel import select

from app.core.exceptions import AppException
from app.framework.db.models import utc_now
from app.modules.file.service import register_file_access, register_file_scene, service as files
from .schemas import INTERVIEW_TYPES

from .recording_models import EduClassLogRecording, EduClassLogSegment

BUSINESS_TYPE = "edu_stu_class_log_recording"
SCENE = "class_log_recording"
MAX_BYTES = 50 * 1024 * 1024
register_file_scene(SCENE, kinds=set(), max_bytes=MAX_BYTES, max_count=1,
                    extra_content_types={"audio/mpeg": "mp3", "audio/mp4": "m4a", "audio/aac": "aac",
                                         "audio/wav": "wav", "audio/webm": "webm"})


async def require_recording(session, log_id, recording_id, user, permission, lock=False):
    from .repository import require_log
    log = await require_log(session, log_id, user, permission, lock=lock)
    stmt = select(EduClassLogRecording).where(EduClassLogRecording.id == recording_id,
        EduClassLogRecording.log_id == log.id, EduClassLogRecording.org_id == log.org_id,
        EduClassLogRecording.deleted_at.is_(None))
    row = (await session.exec(stmt.with_for_update() if lock else stmt)).first()
    if row is None:
        raise AppException("录音不存在或无权操作", 404)
    return row


async def recordings_for_log(session, log):
    return list((await session.exec(select(EduClassLogRecording).where(
        EduClassLogRecording.log_id == log.id, EduClassLogRecording.org_id == log.org_id,
        EduClassLogRecording.deleted_at.is_(None)).order_by(EduClassLogRecording.created_at))).all())


async def attach_recordings(session, log, inputs, user):
    current = await recordings_for_log(session, log)
    if inputs is None:
        if current and log.log_type not in INTERVIEW_TYPES:
            raise AppException("含录音的日志不能改为其他类型", 422)
        return
    by_file = {r.file_id: r for r in current}
    wanted = {r.file_id for r in inputs}
    if not set(by_file).issubset(wanted):
        raise AppException("已保存的原始录音不能通过编辑日志移除", 422)
    for body in inputs:
        if body.file_id in by_file:
            continue
        recording = EduClassLogRecording(org_id=log.org_id, log_id=log.id, file_id=body.file_id,
            duration_ms=body.duration_ms, created_by=user.user_id, updated_by=user.user_id)
        await files.bind(session, [body.file_id], user=user, org_id=log.org_id, scene_code=SCENE,
                         business_type_code=BUSINESS_TYPE, business_id=recording.id)
        session.add(recording)
        await session.flush()


async def segments_for_recording(session, row):
    return list((await session.exec(select(EduClassLogSegment).where(
        EduClassLogSegment.recording_id == row.id, EduClassLogSegment.org_id == row.org_id,
        EduClassLogSegment.deleted_at.is_(None)).order_by(EduClassLogSegment.sort_no))).all())


async def item(session, row):
    attachments = await files.items_for_business(session, BUSINESS_TYPE, [row.id], scene_code=SCENE)
    return {"id": str(row.id), "duration_ms": row.duration_ms, "status_code": row.status_code,
            "error_message": row.error_message, "version_no": row.version_no, "is_reviewed": row.is_reviewed,
            "audio": attachments[row.id][0] if attachments[row.id] else None,
            "segments": [{"id": str(s.id), "begin_ms": s.begin_ms, "end_ms": s.end_ms,
                          "speaker_key": s.speaker_key, "speaker_label": s.speaker_label, "speaker_role_key": s.speaker_role_key, "text": s.text}
                         for s in await segments_for_recording(session, row)]}


async def list_recordings(session, log_id, user):
    from .repository import require_log
    from .speech import speech_settings
    log = await require_log(session, log_id, user, "class_log:detail")
    from .summary_repository import context
    from datetime import timedelta
    state, reason, _, _, _ = await context(session, log)
    running = log.portrait_summary_status_code == "processing" and log.portrait_summary_started_at \
        and log.portrait_summary_started_at > utc_now() - timedelta(minutes=5)
    return {"configured": speech_settings().configured, "can_summarize": state == "pending" and not running,
            "summary_hint": "AI 总结中" if running else reason,
            "items": [await item(session, row) for row in await recordings_for_log(session, log)]}


async def pending_ids(session):
    """租户后台只处理已由授权人员提交、所属日志仍有效的任务。"""
    from .models import EduClassLog
    return list((await session.exec(select(EduClassLogRecording.id).join(
        EduClassLog, EduClassLog.id == EduClassLogRecording.log_id).where(
        EduClassLogRecording.status_code == "processing", EduClassLogRecording.deleted_at.is_(None),
        EduClassLog.deleted_at.is_(None), EduClassLogRecording.org_id == EduClassLog.org_id)
        .order_by(EduClassLogRecording.updated_at).limit(20))).all())


async def pending_for_update(session, recording_id):
    from .models import EduClassLog
    return (await session.exec(select(EduClassLogRecording).join(
        EduClassLog, EduClassLog.id == EduClassLogRecording.log_id).where(
        EduClassLogRecording.id == recording_id, EduClassLogRecording.status_code == "processing",
        EduClassLogRecording.deleted_at.is_(None), EduClassLog.deleted_at.is_(None),
        EduClassLogRecording.org_id == EduClassLog.org_id)
        .with_for_update(skip_locked=True, of=EduClassLogRecording))).first()


def touch(session, row, user):
    row.version_no += 1
    row.updated_at, row.updated_by = utc_now(), user.user_id
    session.add(row)


async def save_result(session, row, segments, user):
    for index, value in enumerate(segments):
        segment = EduClassLogSegment(org_id=row.org_id, recording_id=row.id, sort_no=index,
            **value, text_original=value["text"], speaker_key_original=value["speaker_key"],
            created_by=user.user_id, updated_by=user.user_id)
        session.add(segment)
    row.status_code, row.error_message = "succeeded", ""
    touch(session, row, user)


async def review(session, log_id, recording_id, body, user):
    row = await require_recording(session, log_id, recording_id, user, "class_log:update", lock=True)
    if row.version_no != body.expected_version:
        raise AppException("转写已更新，请刷新后重新校对", 409)
    if row.status_code != "succeeded":
        raise AppException("转写完成后才能校对", 409)
    segments = await segments_for_recording(session, row)
    by_id = {s.id: s for s in segments}
    if len(body.segments) != len(by_id) or {s.id for s in body.segments} != set(by_id):
        raise AppException("校对句子与当前录音不一致，请重新加载", 409)
    labels = {}
    roles = {}
    for value in body.segments:
        if value.speaker_key in labels and labels[value.speaker_key] != value.speaker_label:
            raise AppException("同一说话人的名称必须一致", 422)
        labels[value.speaker_key] = value.speaker_label
        if value.speaker_key in roles and roles[value.speaker_key] != value.speaker_role_key:
            raise AppException("同一发言人的身份必须一致", 422)
        roles[value.speaker_key] = value.speaker_role_key
        segment = by_id[value.id]
        segment.speaker_key, segment.speaker_label, segment.text = value.speaker_key, value.speaker_label, value.text
        segment.speaker_role_key = value.speaker_role_key
        segment.updated_by, segment.updated_at = user.user_id, utc_now()
        session.add(segment)
    row.is_reviewed = True
    touch(session, row, user)
    await session.flush()
    from .repository import require_log
    from .summary_repository import queue
    log = await require_log(session, log_id, user, "class_log:update", lock=True)
    await queue(session, log, user)
    return await item(session, row)


async def can_read_recording(session, user, recording_id):
    if "class_log:detail" not in user.permissions:
        return False
    row = (await session.exec(select(EduClassLogRecording).where(
        EduClassLogRecording.id == recording_id, EduClassLogRecording.deleted_at.is_(None)))).first()
    if not row:
        return False
    try:
        await require_recording(session, row.log_id, row.id, user, "class_log:detail")
        return True
    except AppException:
        return False


register_file_access(BUSINESS_TYPE, can_read_recording)


async def append_recording(session, log_id, body, user):
    from .repository import require_log, touch as touch_log
    from .summary_repository import queue
    log = await require_log(session, log_id, user, "class_log:update", lock=True)
    if log.log_type not in INTERVIEW_TYPES:
        raise AppException("仅访谈可添加录音", 422)
    current = await recordings_for_log(session, log)
    if body.file_id in {r.file_id for r in current}:
        return await list_recordings(session, log_id, user)
    if len(current) >= 3:
        raise AppException("每条访谈最多3段录音", 422)
    from .schemas import RecordingInput
    values = [RecordingInput(file_id=r.file_id, duration_ms=r.duration_ms) for r in current] + [body]
    await attach_recordings(session, log, values, user)
    touch_log(log, user)
    session.add(log)
    await queue(session, log, user)
    return await list_recordings(session, log_id, user)


async def remove_recording(session, log_id, recording_id, version, user):
    from .repository import require_log, touch as touch_log
    from .summary_repository import queue
    row = await require_recording(session, log_id, recording_id, user, "class_log:update", lock=True)
    await require_log(session, log_id, user, "class_log:detail")
    if row.version_no != version:
        raise AppException("录音已更新，请刷新后再删除", 409)
    row.deleted_at, row.deleted_by = utc_now(), user.user_id
    session.add(row)
    await session.flush()
    log = await require_log(session, log_id, user, "class_log:update", lock=True)
    touch_log(log, user)
    session.add(log)
    await queue(session, log, user)
    return {"id": str(row.id)}


async def save_identities(session, log_id, recording_id, body, user):
    from .repository import require_log
    await require_log(session, log_id, user, "class_log:detail")
    row = await require_recording(session, log_id, recording_id, user, "class_log:update", lock=True)
    if row.version_no != body.expected_version:
        raise AppException("转写已更新，请刷新后重新标注", 409)
    if row.status_code != "succeeded":
        raise AppException("请先完成转写", 409)
    segments = await segments_for_recording(session, row)
    identities = {s.speaker_key: s for s in body.speakers}
    if len(identities) != len(body.speakers) or set(identities) != {s.speaker_key for s in segments}:
        raise AppException("请完整标注实际发言人，不能遗漏或添加未发言的人", 422)
    for segment in segments:
        identity = identities[segment.speaker_key]
        segment.speaker_label, segment.speaker_role_key = identity.speaker_label, identity.speaker_role_key
        segment.updated_at, segment.updated_by = utc_now(), user.user_id
        session.add(segment)
    touch(session, row, user)
    await session.flush()
    from .repository import require_log
    from .summary_repository import queue
    log = await require_log(session, log_id, user, "class_log:update", lock=True)
    await queue(session, log, user)
    return await item(session, row)
