"""校外访客的课件分享页及访问入口。"""

from pathlib import Path
from urllib.parse import quote

from fastapi import APIRouter, Request, Response
from fastapi.responses import FileResponse, StreamingResponse
from starlette.background import BackgroundTask

from app.core.config import get_settings
from app.core.rate_limit import enforce_fixed_window_rate_limit
from app.core.response import success_response

from .courseware_schemas import CoursewareExternalLinkAccess
from .courseware_service import courseware_service as service

router = APIRouter(prefix="/api/education/courseware/public", include_in_schema=False)


@router.get("/link")
async def external_link_page():
    return FileResponse(
        Path(__file__).with_name("courseware_public.html"),
        media_type="text/html",
        headers={"Referrer-Policy": "no-referrer", "X-Robots-Tag": "noindex"},
    )


@router.post("/link")
async def access_external_link(payload: CoursewareExternalLinkAccess, request: Request, response: Response):
    archive = payload.action == "archive"
    await enforce_fixed_window_rate_limit(
        namespace="courseware_archive_ip" if archive else "courseware_external_ip",
        key_parts=[request.client.host if request.client else "unknown"],
        limit=get_settings().api_export_rate_limit_per_minute if archive else 30,
        window_seconds=60,
    )
    response.headers["Cache-Control"] = "no-store"
    password = payload.password.get_secret_value() if payload.password is not None else None
    result = await service.access_external_link(payload.link_token, password, payload.action, payload.courseware_id)
    if archive:
        target, size, name = result
        return StreamingResponse(
            iter(lambda: target.read(1024 * 1024), b""), media_type="application/zip",
            headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}",
                     "Content-Length": str(size), "Cache-Control": "no-store"},
            background=BackgroundTask(target.close),
        )
    return success_response(result)
