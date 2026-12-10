"""学生数字简历接口：学生本人读写、关联班主任核验。"""

from uuid import UUID

from fastapi import APIRouter, Depends
from fastapi.responses import HTMLResponse, Response

from app.auth.dependencies import require_any_permissions, require_permissions
from app.auth.schemas import AuthenticatedUser
from app.core.response import success_response

from .student_digital_resume_schemas import (
    ArchivePreviewRequest,
    DesktopArchiveRunRequest,
    DesktopArchiveSettingRequest,
    EvidenceCreate,
    EvidenceReview,
    EvidenceUpdate,
    ResumeGenerationRequest,
    ResumeConsentUpdate,
    VideoResumeGenerationRequest,
)
from .student_digital_resume_service import (
    PERM_MOBILE,
    PERM_REVIEW,
    create_evidence,
    mine,
    resume_html,
    resume_pdf,
    generate_targeted_resume,
    review_evidence,
    review_queue,
    set_consent,
    submit_evidence,
    targeted_resume_pdf,
    update_evidence,
)
from .student_digital_resume_video import (
    my_video_resume,
    request_video_resume,
    review_video_resume,
    video_resume_file,
)
from .student_digital_resume_archive import (
    desktop_archive_setting,
    preview_session_archive,
    save_desktop_archive_run,
)

router = APIRouter(prefix="/student-digital-resume")


@router.post("/archive/preview")
async def archive_session_preview(
    payload: ArchivePreviewRequest,
    user: AuthenticatedUser = Depends(require_permissions([PERM_MOBILE])),
):
    return success_response(await preview_session_archive(payload.session_id, user))


@router.post("/desktop/archive-setting")
async def update_desktop_archive_setting(
    payload: DesktopArchiveSettingRequest,
    user: AuthenticatedUser = Depends(require_permissions([PERM_MOBILE])),
):
    return success_response(await desktop_archive_setting(
        payload.session_ref, user, payload.enabled,
    ))


@router.post("/desktop/archive-run")
async def archive_desktop_run(
    payload: DesktopArchiveRunRequest,
    user: AuthenticatedUser = Depends(require_permissions([PERM_MOBILE])),
):
    return success_response(await save_desktop_archive_run(
        payload.session_ref, payload.turn_ref, payload.question, payload.answer, user,
        context=payload.context,
    ))


@router.get("/mine")
async def my_resume(user: AuthenticatedUser = Depends(require_permissions([PERM_MOBILE]))):
    return success_response(await mine(user))


@router.get("/review/queue")
async def review_items(
    student_id: UUID,
    user: AuthenticatedUser = Depends(require_permissions([PERM_REVIEW])),
):
    return success_response(await review_queue(student_id, user))


@router.post("/video/generate")
async def generate_video_resume(
    payload: VideoResumeGenerationRequest,
    user: AuthenticatedUser = Depends(require_permissions([PERM_MOBILE])),
):
    return success_response(await request_video_resume(payload, user))


@router.get("/video/mine")
async def my_video_resume_status(
    user: AuthenticatedUser = Depends(require_permissions([PERM_MOBILE])),
):
    return success_response(await my_video_resume(user))


@router.get("/review/video")
async def review_video_resume_status(
    student_id: UUID,
    user: AuthenticatedUser = Depends(require_permissions([PERM_REVIEW])),
):
    return success_response(await review_video_resume(student_id, user))


@router.get("/video/{video_id}/file", response_class=Response)
async def download_video_resume(
    video_id: UUID,
    user: AuthenticatedUser = Depends(
        require_any_permissions([PERM_MOBILE, PERM_REVIEW])
    ),
):
    return await video_resume_file(video_id, user)


@router.post("/evidence")
async def add_evidence(payload: EvidenceCreate, user: AuthenticatedUser = Depends(require_permissions([PERM_MOBILE]))):
    return success_response(await create_evidence(payload, user))


@router.put("/evidence/{evidence_id}")
async def edit_evidence(
    evidence_id: UUID,
    payload: EvidenceUpdate,
    user: AuthenticatedUser = Depends(require_permissions([PERM_MOBILE])),
):
    return success_response(await update_evidence(
        evidence_id, payload.model_dump(exclude_unset=True), user,
    ))


@router.post("/evidence/{evidence_id}/submit")
async def submit_for_review(
    evidence_id: UUID,
    user: AuthenticatedUser = Depends(require_permissions([PERM_MOBILE])),
):
    return success_response(await submit_evidence(evidence_id, user))


@router.post("/review/{evidence_id}")
async def decide_review(
    evidence_id: UUID,
    payload: EvidenceReview,
    user: AuthenticatedUser = Depends(require_permissions([PERM_REVIEW])),
):
    return success_response(await review_evidence(evidence_id, payload, user))


@router.put("/consents")
async def update_resume_consent(
    payload: ResumeConsentUpdate,
    user: AuthenticatedUser = Depends(require_permissions([PERM_MOBILE])),
):
    return success_response(await set_consent(payload, user))


@router.get("/resume", response_class=HTMLResponse)
async def resume_preview(
    student_id: UUID | None = None,
    user: AuthenticatedUser = Depends(require_any_permissions([PERM_MOBILE, PERM_REVIEW])),
):
    return await resume_html(user, student_id)


@router.get("/resume/pdf", response_class=Response)
async def resume_pdf_download(
    user: AuthenticatedUser = Depends(require_permissions([PERM_MOBILE])),
):
    return await resume_pdf(user)


@router.post("/resume/generate")
async def generate_resume(
    payload: ResumeGenerationRequest,
    user: AuthenticatedUser = Depends(require_permissions([PERM_MOBILE])),
):
    return success_response(await generate_targeted_resume(payload, user))


@router.get("/resume/generated/{version_id}/pdf", response_class=Response)
async def download_generated_resume(
    version_id: UUID,
    user: AuthenticatedUser = Depends(require_permissions([PERM_MOBILE])),
):
    return await targeted_resume_pdf(version_id, user)
