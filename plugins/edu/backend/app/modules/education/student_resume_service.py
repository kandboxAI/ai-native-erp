"""学生简历：从档案组装可控模板并输出 HTML。"""

from __future__ import annotations

from uuid import UUID

from fastapi.responses import HTMLResponse

from app.auth.schemas import AuthenticatedUser
from app.core.exceptions import AppException
from app.framework.db.session import get_session_context

from .student_resume import build_resume_view, profile_to_resume_payload, render_resume_html


async def resume_html(student_id: str, user: AuthenticatedUser) -> HTMLResponse:
    if "student:list" not in user.permissions:
        raise AppException("缺少权限：student:list", status_code=403)
    try:
        UUID(student_id)
    except ValueError as exc:
        raise AppException("学生ID格式不正确") from exc
    from .student_repository import profile

    async with get_session_context() as session:
        payload = await profile(session, student_id, user)
        from .student_avatar_repository import student_avatar_urls
        from . import student_portrait_repository as portraits

        student = payload.get("student") or {}
        sid = UUID(str(student.get("id") or student_id))
        student["avatar_url"] = (await student_avatar_urls(session, {sid})).get(sid)
        payload["student"] = student
        versions, _ = await portraits.versions(session, await portraits.visible_student(session, user, sid, "student:list"), page_size=1)
        if versions and (versions[0].resume_self_intro or "").strip():
            payload["self_intro"] = versions[0].resume_self_intro.strip()
    view = build_resume_view(profile_to_resume_payload(payload))
    html = render_resume_html(view)
    filename = f"{view.full_name}-简历.html"
    return HTMLResponse(
        content=html,
        headers={
            "Content-Disposition": f"inline; filename*=UTF-8''{_encode_filename(filename)}",
            "Cache-Control": "no-store",
        },
    )


def _encode_filename(name: str) -> str:
    from urllib.parse import quote

    return quote(name)
