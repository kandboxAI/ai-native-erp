"""Template video rendering for student-authorized digital resume evidence."""

import asyncio
import logging
import shutil
import subprocess
import tempfile
from datetime import timedelta
from pathlib import Path
from typing import Any
from uuid import UUID

from app.core.config import BASE_DIR
from app.auth.schemas import AuthenticatedUser
from app.core.exceptions import AppException
from app.framework.db.models import utc_now
from app.framework.db.session import get_session_context
from app.framework.db.tenant import get_tenant_schema
from fastapi.responses import FileResponse
from sqlalchemy import or_, select

from .settings import get_settings
from .student_digital_resume_models import EduStudentDigitalResumeVideo as VideoJob

logger = logging.getLogger(__name__)
SECTION_DURATIONS = (10, 20, 45, 25, 20)
VIDEO_DURATION_SECONDS = sum(SECTION_DURATIONS)
MAX_SOURCE_ITEMS = 20

DESTINATION_PRESENTATION: dict[str, tuple[str, tuple[str, ...]]] = {
    "academic_transfer": (
        "学业成长、专业基础与技能成果",
        ("学业", "课程", "专业", "成绩", "学习", "证书", "技能"),
    ),
    "vocational_admission": (
        "学习能力、相关专业实践与技能证据",
        ("学习", "专业", "实践", "技能", "作品", "任务", "证书"),
    ),
    "manufacturing": (
        "操作能力、质量意识与实际任务成果",
        ("操作", "质量", "生产", "设备", "安全", "流程", "工艺"),
    ),
    "new_media": (
        "创作作品、内容策划与真实业务反馈",
        ("新媒体", "内容", "策划", "视频", "创作", "运营", "作品"),
    ),
    "entrepreneurship": (
        "项目经历、资源组织与经营实践",
        ("创业", "经营", "销售", "市场", "项目", "资源", "商业", "成本"),
    ),
}


def video_job_payload(job: VideoJob | None) -> dict[str, Any] | None:
    if job is None:
        return None
    return {
        "id": str(job.id),
        "status": job.status_code,
        "progress": job.progress,
        "destinationCode": job.destination_code,
        "destinationLabel": _destination_label(job.destination_code),
        "targetPosition": job.target_position,
        "durationSeconds": job.duration_seconds,
        "error": job.error_message,
        "createdAt": job.created_at.isoformat() if job.created_at else "",
        "completedAt": job.completed_at.isoformat() if job.completed_at else None,
        "hasVideo": job.status_code == "ready" and bool(job.video_storage_key),
    }


def _destination_label(destination_code: str) -> str:
    return {
        "academic_transfer": "对口升学",
        "vocational_admission": "高职单招",
        "manufacturing": "制造业就业",
        "new_media": "新媒体就业",
        "entrepreneurship": "自主创业",
    }.get(destination_code, "个人发展")


def _destination_relevance(item: dict[str, Any], keywords: tuple[str, ...]) -> int:
    searchable = " ".join(
        str(value)
        for value in (
            item.get("title"),
            item.get("summary"),
            item.get("contribution"),
            item.get("result"),
            *item.get("capabilityTags", []),
        )
        if value
    )
    return sum(keyword in searchable for keyword in keywords)


async def request_video_resume(payload, user: AuthenticatedUser) -> dict[str, Any]:
    from .student_digital_resume_service import (
        PERM_MOBILE,
        _audit,
        _items,
        _self_student,
    )
    from .models import EduStudent

    if PERM_MOBILE not in user.permissions:
        raise AppException("仅学生本人可生成视频简历", 403)
    async with get_session_context() as session, session.begin():
        student = await _self_student(session, user)
        student = (await session.exec(
            select(EduStudent)
            .where(EduStudent.id == student.id)
            .with_for_update()
        )).scalars().one()
        if not select_authorized_items(await _items(session, student)):
            raise AppException(
                "请先准备至少一条符合条件且已授权用于个人简历的内容", 409,
            )
        active = (await session.exec(
            select(VideoJob)
            .where(
                VideoJob.student_id == student.id,
                VideoJob.org_id == student.org_id,
                VideoJob.status_code.in_(("queued", "generating")),
            )
            .order_by(VideoJob.created_at.desc())
            .limit(1)
            .with_for_update()
        )).scalars().first()
        if active is not None:
            return video_job_payload(active) or {}
        job = VideoJob(
            org_id=student.org_id,
            student_id=student.id,
            destination_code=payload.destination_code,
            target_position=payload.target_position,
            status_code="queued",
            progress=0,
            duration_seconds=VIDEO_DURATION_SECONDS,
            created_by=user.user_id,
            updated_by=user.user_id,
        )
        session.add(job)
        await session.flush()
        _audit(
            session,
            student,
            user,
            "generate_video_resume",
            f"{_destination_label(payload.destination_code)} 视频简历",
            "video_resume",
            job.id,
        )
        await session.flush()
        return video_job_payload(job) or {}


async def my_video_resume(user: AuthenticatedUser) -> dict[str, Any] | None:
    from .student_digital_resume_service import PERM_MOBILE, _self_student

    if PERM_MOBILE not in user.permissions:
        raise AppException("仅学生本人可查看视频简历", 403)
    async with get_session_context() as session:
        student = await _self_student(session, user)
        job = (await session.exec(
            select(VideoJob)
            .where(
                VideoJob.student_id == student.id,
                VideoJob.org_id == student.org_id,
            )
            .order_by(VideoJob.created_at.desc())
            .limit(1)
        )).scalars().first()
        return video_job_payload(job)


async def review_video_resume(
    student_id: UUID,
    user: AuthenticatedUser,
) -> dict[str, Any] | None:
    from .student_digital_resume_service import (
        PERM_REVIEW,
        _require_assigned_teacher,
        _student_by_id,
    )

    if PERM_REVIEW not in user.permissions:
        raise AppException("无权查看学生视频简历", 403)
    async with get_session_context() as session:
        student = await _student_by_id(session, student_id)
        await _require_assigned_teacher(session, student, user)
        job = (await session.exec(
            select(VideoJob)
            .where(
                VideoJob.student_id == student.id,
                VideoJob.org_id == student.org_id,
            )
            .order_by(VideoJob.created_at.desc())
            .limit(1)
        )).scalars().first()
        return video_job_payload(job)


async def video_resume_file(
    video_id: UUID,
    user: AuthenticatedUser,
) -> FileResponse:
    from .student_digital_resume_service import (
        PERM_MOBILE,
        PERM_REVIEW,
        _require_assigned_teacher,
        _self_student,
        _student_by_id,
    )

    async with get_session_context() as session:
        job = (await session.exec(
            select(VideoJob).where(VideoJob.id == video_id)
        )).scalars().one_or_none()
        if job is None:
            raise AppException("视频简历不存在", 404)
        if PERM_MOBILE in user.permissions:
            student = await _self_student(session, user)
            if student.id != job.student_id or student.org_id != job.org_id:
                raise AppException("无权访问该视频简历", 404)
        elif PERM_REVIEW in user.permissions:
            student = await _student_by_id(session, job.student_id)
            await _require_assigned_teacher(session, student, user)
        else:
            raise AppException("无权访问该视频简历", 403)
        if job.status_code != "ready" or not job.video_storage_key:
            raise AppException("视频简历尚未生成完成", 409)
        storage_key = job.video_storage_key

    path = resolve_video_path(storage_key)
    if not path.is_file():
        raise AppException("视频文件不存在，请重新生成", 404)
    return FileResponse(
        path,
        media_type="video/mp4",
        filename="digital-capability-resume.mp4",
        headers={"Cache-Control": "private, no-store"},
    )


def select_authorized_items(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        item
        for item in items
        if item["status"] in {"verified", "self_attested"}
        and item["resumeEligible"]
        and "resume" in item["consentScopes"]
    ][:MAX_SOURCE_ITEMS]


def _display_evidence_title(item: dict[str, Any]) -> str:
    return item["title"]


def build_video_script(
    student: dict[str, Any],
    destination_code: str,
    target_position: str,
    items: list[dict[str, Any]],
) -> dict[str, Any]:
    if not items:
        raise AppException("没有符合条件且已授权用于个人简历的内容，无法生成视频", 409)

    name = student.get("name") or "学生"
    major = student.get("majorName") or "在校专业"
    destination = _destination_label(destination_code)
    position = target_position.strip()
    direction = f"{destination} · {position}" if position else destination
    reverse_chronological = sorted(items, key=lambda item: item.get("date", ""), reverse=True)
    chronological = list(reversed(reverse_chronological))
    focus, keywords = DESTINATION_PRESENTATION.get(
        destination_code, ("档案中的学习、实践与能力成果", ()),
    )
    focused_items = sorted(
        reverse_chronological,
        key=lambda item: -_destination_relevance(item, keywords),
    )

    growth_lines = [
        f"{item['date']}  {_display_evidence_title(item)}"
        for item in chronological[:4]
    ]
    tags: list[str] = []
    tag_sources: dict[str, list[str]] = {}
    for item in focused_items:
        for tag in item.get("capabilityTags", []):
            if tag not in tag_sources:
                tags.append(tag)
                tag_sources[tag] = []
            evidence_title = _display_evidence_title(item)
            if evidence_title not in tag_sources[tag]:
                tag_sources[tag].append(evidence_title)
    ability_lines = [
        f"{tag}｜{', '.join(tag_sources[tag][:2])}"
        for tag in tags[:3]
    ]
    practice = [
        item for item in focused_items
        if item.get("sourceType") in {"project", "student_work", "internship", "homework"}
    ][:3]
    if not practice:
        practice = focused_items[:3]
    practice_lines = [
        " · ".join(
            part for part in (
                _display_evidence_title(item),
                item.get("contribution", ""),
                item.get("result", ""),
            ) if part
        )
        for item in practice
    ]
    growth_text = "；".join(growth_lines) or "当前暂无可展示的成长记录"
    ability_text = "；".join(ability_lines) or "档案中暂无可展示的能力标签"
    practice_text = "；".join(practice_lines) or "当前暂无可展示的实践记录"
    sections = [
        {
            "title": "我是谁",
            "caption": f"{name}｜{major}｜{direction}",
            "narration": f"我是{name}，就读于{major}，我的发展方向是{direction}。",
        },
        {
            "title": "我的成长",
            "caption": growth_text,
            "narration": f"我的成长档案记录了这些经历：{growth_text}。",
        },
        {
            "title": "我的三项核心能力",
            "caption": ability_text,
            "narration": f"以下能力标签来自档案及对应作品：{ability_text}。",
        },
        {
            "title": "我的真实实践",
            "caption": practice_text,
            "narration": f"我的实践记录包括：{practice_text}。",
        },
        {
            "title": "我的发展方向",
            "caption": f"{direction}｜重点呈现{focus}",
            "narration": (
                f"我的发展方向是{direction}，本版本重点呈现{focus}。"
                "视频中的经历、能力和成果，"
                "均来自授权用于个人简历的档案。"
            ),
        },
    ]
    for section, duration in zip(sections, SECTION_DURATIONS, strict=True):
        section["duration_seconds"] = duration
    return {
        "destination_code": destination_code,
        "destination_label": destination,
        "target_position": position,
        "duration_seconds": VIDEO_DURATION_SECONDS,
        "sections": sections,
    }


def storage_root() -> Path:
    configured = Path(get_settings().student_digital_resume_video_storage_dir)
    return (configured if configured.is_absolute() else BASE_DIR / configured).resolve()


def resolve_video_path(storage_key: str) -> Path:
    root = storage_root()
    path = (root / storage_key).resolve()
    if path == root or root not in path.parents:
        raise AppException("非法视频简历存储路径", 500)
    return path


def _font_path() -> str:
    settings = get_settings()
    candidates = [
        settings.student_digital_resume_video_font_path,
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
        "/System/Library/Fonts/PingFang.ttc",
        "/System/Library/Fonts/Hiragino Sans GB.ttc",
    ]
    font = next((path for path in candidates if path and Path(path).is_file()), None)
    if font is None:
        raise RuntimeError(
            "未找到中文字体，请安装 Noto Sans CJK 或配置 "
            "STUDENT_DIGITAL_RESUME_VIDEO_FONT_PATH"
        )
    return font


def _wrap_by_pixel(draw, text: str, font, max_width: int) -> list[str]:
    lines: list[str] = []
    current = ""
    for character in text:
        candidate = current + character
        if current and draw.textbbox((0, 0), candidate, font=font)[2] > max_width:
            lines.append(current)
            current = character
        else:
            current = candidate
    if current:
        lines.append(current)
    return lines


def _render_slide(path: Path, section: dict[str, Any], index: int, font_path: str) -> None:
    from PIL import Image, ImageDraw, ImageFont

    image = Image.new("RGB", (1280, 720), "#f4f7fb")
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 0, 20, 720), fill="#1d5e83")
    title_font = ImageFont.truetype(font_path, 54)
    body_font = ImageFont.truetype(font_path, 34)
    small_font = ImageFont.truetype(font_path, 24)
    draw.text((82, 58), "数字能力简历", font=small_font, fill="#46708e")
    draw.text((82, 122), section["title"], font=title_font, fill="#233d5b")
    draw.rounded_rectangle((82, 218, 1196, 630), radius=24, fill="#ffffff")
    lines = _wrap_by_pixel(draw, section["caption"], body_font, 1020)
    y = 270
    for line in lines[:7]:
        draw.text((126, y), line, font=body_font, fill="#4a6078")
        y += 54
    draw.text((82, 662), f"{index + 1:02d} / 05", font=small_font, fill="#8393a6")
    draw.text(
        (940, 662),
        f"{section['duration_seconds']} 秒",
        font=small_font,
        fill="#8393a6",
    )
    image.save(path, format="PNG", optimize=True)


def _synthesize_speech(text: str, path: Path) -> None:
    settings = get_settings()
    try:
        from edge_tts import Communicate
    except ImportError as error:
        raise RuntimeError("未安装 edge-tts，请先安装后端依赖") from error

    Communicate(text, settings.student_digital_resume_video_tts_voice).save_sync(
        str(path)
    )
    if not path.is_file() or path.stat().st_size == 0:
        raise RuntimeError("Edge TTS 未生成有效音频文件")


def render_video(script: dict[str, Any], output_path: Path) -> None:
    from PIL import ImageFont

    settings = get_settings()
    ffmpeg = shutil.which(settings.student_digital_resume_video_ffmpeg_binary)
    if ffmpeg is None:
        raise RuntimeError(
            "视频渲染服务尚未安装 FFmpeg，请先在后端运行环境安装 ffmpeg"
        )
    font_path = _font_path()
    ImageFont.truetype(font_path, 24)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="student-resume-video-") as temp_dir:
        work_dir = Path(temp_dir)
        segment_paths: list[Path] = []
        for index, section in enumerate(script["sections"]):
            image_path = work_dir / f"slide-{index:02d}.png"
            audio_path = work_dir / f"voice-{index:02d}.mp3"
            segment_path = work_dir / f"segment-{index:02d}.mp4"
            _render_slide(image_path, section, index, font_path)
            _synthesize_speech(section["narration"], audio_path)
            subprocess.run(
                [
                    ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
                    "-loop", "1", "-framerate", "25", "-i", str(image_path),
                    "-i", str(audio_path),
                    "-map", "0:v:0", "-map", "1:a:0",
                    "-vf", "scale=1280:720,format=yuv420p",
                    "-af", "apad",
                    "-t", str(section["duration_seconds"]),
                    "-r", "25", "-c:v", "libx264", "-preset", "veryfast",
                    "-crf", "24", "-c:a", "aac", "-b:a", "128k",
                    "-ar", "44100", "-ac", "2",
                    "-movflags", "+faststart", str(segment_path),
                ],
                check=True,
                capture_output=True,
                timeout=90,
            )
            segment_paths.append(segment_path)

        concat_path = work_dir / "segments.txt"
        concat_entries = []
        for path in segment_paths:
            escaped_path = str(path).replace("\\", "\\\\").replace("'", "'\\''")
            concat_entries.append(f"file '{escaped_path}'\n")
        concat_path.write_text(
            "".join(concat_entries),
            encoding="utf-8",
        )
        subprocess.run(
            [
                ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
                "-f", "concat", "-safe", "0", "-i", str(concat_path),
                "-map", "0:v:0", "-map", "0:a:0",
                "-c", "copy", "-movflags", "+faststart", str(output_path),
            ],
            check=True,
            capture_output=True,
            timeout=90,
        )
    if not output_path.is_file() or output_path.stat().st_size == 0:
        raise RuntimeError("FFmpeg 未生成有效视频文件")


async def _prepare_job():
    async with get_session_context() as session:
        now = utc_now()
        statement = (
            select(VideoJob)
            .where(
                or_(
                    VideoJob.status_code == "queued",
                    (VideoJob.status_code == "generating")
                    & (VideoJob.started_at < now - timedelta(minutes=20)),
                )
            )
            .order_by(VideoJob.created_at, VideoJob.id)
            .limit(1)
            .with_for_update(skip_locked=True)
        )
        job = (await session.exec(statement)).scalars().first()
        if job is None:
            return None
        from .student_digital_resume_service import _items, _student_by_id, _student_summary

        student = await _student_by_id(session, job.student_id)
        if student.org_id != job.org_id:
            job.status_code = "failed"
            job.error_message = "学生所属学校已变化，视频未生成"
            job.completed_at = now
            await session.commit()
            return False
        items = select_authorized_items(await _items(session, student))
        if not items:
            job.status_code = "failed"
            job.error_message = "没有符合条件且授权用于个人简历的内容"
            job.completed_at = now
            await session.commit()
            return False
        summary = await _student_summary(session, student)
        job.status_code = "generating"
        job.progress = 15
        job.attempt_count += 1
        job.started_at = now
        job.error_message = None
        job.source_refs = [
            {"source_type": item["sourceType"], "source_id": item["sourceId"]}
            for item in items
        ]
        job.video_script = build_video_script(
            summary, job.destination_code, job.target_position, items,
        )
        await session.commit()
        return {
            "job_id": job.id,
            "student_id": student.id,
            "org_id": student.org_id,
            "attempt": job.attempt_count,
            "source_refs": job.source_refs,
            "script": job.video_script,
            "storage_key": (
                f"{get_tenant_schema() or 'default'}/"
                f"{student.id}/{job.id}-{job.attempt_count}.mp4"
            ),
        }


async def _finish_job(work: dict[str, Any], storage_key: str, error: str | None) -> None:
    from .student_digital_resume_service import _items, _student_by_id

    async with get_session_context() as session:
        job = (await session.exec(
            select(VideoJob)
            .where(VideoJob.id == work["job_id"])
            .with_for_update()
        )).scalars().one_or_none()
        if (
            job is None
            or job.status_code != "generating"
            or job.attempt_count != work["attempt"]
        ):
            resolve_video_path(storage_key).unlink(missing_ok=True)
            return
        student = await _student_by_id(session, job.student_id)
        authorized = {
            (item["sourceType"], item["sourceId"])
            for item in select_authorized_items(await _items(session, student))
        }
        source_refs_valid = all(
            (ref["source_type"], ref["source_id"]) in authorized
            for ref in work["source_refs"]
        )
        if error:
            job.status_code = "failed"
            job.error_message = error[:256]
            job.completed_at = utc_now()
        elif student.org_id != work["org_id"] or not source_refs_valid:
            job.status_code = "failed"
            job.error_message = "生成期间档案授权或核验状态已变化，请重新生成"
            job.completed_at = utc_now()
            resolve_video_path(storage_key).unlink(missing_ok=True)
        else:
            job.status_code = "ready"
            job.progress = 100
            job.video_storage_key = storage_key
            job.duration_seconds = VIDEO_DURATION_SECONDS
            job.completed_at = utc_now()
        session.add(job)
        await session.commit()


async def run_pending_video_resume() -> None:
    work = await _prepare_job()
    if work is None or work is False:
        return
    target = resolve_video_path(work["storage_key"])
    try:
        await asyncio.to_thread(render_video, work["script"], target)
    except Exception as error:
        logger.exception(
            "Student digital resume video render failed: student_id=%s",
            work["student_id"],
        )
        if isinstance(error, (RuntimeError, subprocess.SubprocessError)):
            message = str(error) or "视频渲染失败，请联系学校管理员"
        else:
            message = "视频渲染失败，请稍后重试或联系学校管理员"
        await _finish_job(work, work["storage_key"], message)
    else:
        await _finish_job(work, work["storage_key"], None)
