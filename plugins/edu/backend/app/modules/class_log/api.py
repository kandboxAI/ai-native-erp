from datetime import date
from uuid import UUID
from fastapi import APIRouter, Depends, Query
from app.auth.dependencies import get_current_user, require_permissions
from app.auth.schemas import AuthenticatedUser
from app.core.response import success_response
from .schemas import InterviewSummaryEdit, LogQuery, LogSave, Publish, TranscriptReview, PortraitUpdate, RecordingInput, SpeakerIdentities
from .service import service
from . import recording_service
from .interview_guide import GuideInput

router = APIRouter(prefix="/api/class_log", tags=["class_log"])


@router.get("/interview-guide")
async def interview_guide(query: GuideInput = Depends(),
        user: AuthenticatedUser = Depends(require_permissions(["class_log:create", "student:list"]))):
    from .interview_guide import read
    return success_response(await read(query, user))


@router.post("/{log_id}/summary")
async def retry_summary(log_id: UUID,
                        user: AuthenticatedUser = Depends(require_permissions(["class_log:update", "class_log:detail"]))):
    from .summary_service import retry
    return success_response(await retry(log_id, user))

@router.put("/{log_id}/summary")
async def edit_summary(log_id: UUID, body: InterviewSummaryEdit,
        user: AuthenticatedUser = Depends(require_permissions(["class_log:update", "class_log:detail"]))):
    from .summary_service import edit
    return success_response(await edit(log_id, body, user))


@router.post("/{log_id}/student-portrait")
async def update_student_portrait(log_id: UUID, body: PortraitUpdate,
        user: AuthenticatedUser = Depends(require_permissions(["class_log:detail", "student:list", "student:update"]))):
    from .summary_service import update_portrait
    return success_response(await update_portrait(log_id, body.summary_source_hash, user))


@router.post("/{log_id}/recordings")
async def append_recording(log_id: UUID, body: RecordingInput,
        user: AuthenticatedUser = Depends(require_permissions(["class_log:update", "class_log:detail"]))):
    return success_response(await service.call("append_recording", user, log_id, body, permission="update", write=True))


@router.delete("/{log_id}/recordings/{recording_id}")
async def remove_recording(log_id: UUID, recording_id: UUID, expected_version: int = Query(ge=1),
        user: AuthenticatedUser = Depends(require_permissions(["class_log:update", "class_log:detail"]))):
    return success_response(await service.call("remove_recording", user, log_id, recording_id, expected_version,
                                              permission="update", write=True))


@router.get("/{log_id}/recordings")
async def recordings(log_id: UUID, user: AuthenticatedUser = Depends(require_permissions(["class_log:detail"]))):
    return success_response(await service.call("recordings", user, log_id, permission="detail"))


@router.post("/{log_id}/recordings/{recording_id}/transcribe")
async def transcribe(log_id: UUID, recording_id: UUID,
                     user: AuthenticatedUser = Depends(require_permissions(["class_log:update"]))):
    return success_response(await recording_service.transcribe(log_id, recording_id, user))


@router.post("/{log_id}/recordings/{recording_id}/refresh")
async def refresh_transcription(log_id: UUID, recording_id: UUID,
                                user: AuthenticatedUser = Depends(require_permissions(["class_log:update"]))):
    return success_response(await recording_service.transcribe(log_id, recording_id, user, refresh=True))


@router.put("/{log_id}/recordings/{recording_id}/speakers")
async def save_speakers(log_id: UUID, recording_id: UUID, body: SpeakerIdentities,
        user: AuthenticatedUser = Depends(require_permissions(["class_log:update", "class_log:detail"]))):
    return success_response(await service.call("save_speaker_identities", user, log_id, recording_id, body,
                                              permission="update", write=True))


@router.put("/{log_id}/recordings/{recording_id}/transcript")
async def review_transcript(log_id: UUID, recording_id: UUID, body: TranscriptReview,
                           user: AuthenticatedUser = Depends(require_permissions(["class_log:update"]))):
    return success_response(await service.call("review_transcript", user, log_id, recording_id, body,
                                               permission="update", write=True))


@router.get("/options")
async def options(user: AuthenticatedUser = Depends(require_permissions(["class_log:list"]))):
    return success_response(await service.call("options", user, permission="list"))


@router.get("/students")
async def students(class_id: UUID, day: date, user: AuthenticatedUser = Depends(require_permissions(["class_log:list"]))):
    return success_response(await service.call("students", user, class_id, day, permission="list"))


@router.get("/parent-feed")
async def parent_feed(params: LogQuery = Query(), user: AuthenticatedUser = Depends(require_permissions(['class_log:parent']))):
    return success_response(await service.call("list_logs", user, params, parent=True))


@router.get("/parent-feed/{log_id}")
async def parent_detail(log_id: UUID, user: AuthenticatedUser = Depends(require_permissions(['class_log:parent']))):
    return success_response(await service.call("parent_detail", user, log_id))


@router.get("")
async def list_logs(params: LogQuery = Query(), user: AuthenticatedUser = Depends(require_permissions(["class_log:list"]))):
    return success_response(await service.call("list_logs", user, params, permission="list"))


@router.post("")
async def create(body: LogSave, user: AuthenticatedUser = Depends(require_permissions(["class_log:create"]))):
    return success_response(await service.call("save", user, body, permission="create", write=True))


@router.get("/{log_id}")
async def detail(log_id: UUID, user: AuthenticatedUser = Depends(require_permissions(["class_log:detail"]))):
    return success_response(await service.call("detail", user, log_id, permission="detail"))


@router.put("/{log_id}")
async def update(log_id: UUID, body: LogSave, user: AuthenticatedUser = Depends(require_permissions(["class_log:update"]))):
    return success_response(await service.call("save", user, body, log_id=log_id, permission="update", write=True))


@router.post("/{log_id}/publish")
async def publish(log_id: UUID, body: Publish, user: AuthenticatedUser = Depends(require_permissions(["class_log:publish"]))):
    return success_response(await service.call("publish", user, log_id, body, permission="publish", write=True))


@router.delete("/{log_id}")
async def remove(log_id: UUID, expected_version: int = Query(ge=1), user: AuthenticatedUser = Depends(require_permissions(["class_log:delete"]))):
    return success_response(await service.call("remove", user, log_id, expected_version, permission="delete", write=True))
