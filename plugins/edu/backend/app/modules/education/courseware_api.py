"""课件云盘接口。"""

from uuid import UUID
from urllib.parse import quote
from typing import Literal

from fastapi import APIRouter, Depends, Query, Response
from fastapi.responses import StreamingResponse
from starlette.background import BackgroundTask

from app.auth.dependencies import require_permissions, require_any_permissions
from app.auth.schemas import AuthenticatedUser
from app.core.response import success_response

from .courseware_schemas import (
    CoursewareCreate, CoursewareExternalLinkWrite, CoursewareFileWrite, CoursewareFolderCreate, CoursewareFolderRename, CoursewareKnowledgeWrite,
    CoursewareListQuery, CoursewareMobileQuery, CoursewareMove, CoursewareRename, CoursewareShareWrite,
)
from .courseware_service import courseware_service as service

router = APIRouter(prefix="/courseware")
folder_writer = Depends(require_permissions(["courseware:list", "courseware:create"]))
courseware_editor = Depends(require_any_permissions(["courseware:update", "courseware:create"]))


# ───────── 移动端（小程序） ─────────
# 必须在 `/{courseware_id}` 之前注册，否则 `/mobile/...` 会被当成 id 去解析。
# 可见范围由服务端按本人上传、个人分享及相关班级分享判定。

@router.get("/mobile/mine")
async def mobile_list(query: CoursewareMobileQuery = Depends(), user: AuthenticatedUser = Depends(require_permissions(["courseware:mobile"]))):
    """本人可见的课件列表。"""
    return success_response(await service.mobile_list(query, user))


@router.get("/mobile/{courseware_id}/download")
async def mobile_download(courseware_id: str, user: AuthenticatedUser = Depends(require_permissions(["courseware:mobile"]))):
    """课件文件的临时签名下载链接。"""
    return success_response(await service.mobile_download(courseware_id, user))


@router.get("/mobile/{courseware_id}")
async def mobile_detail(courseware_id: str, user: AuthenticatedUser = Depends(require_permissions(["courseware:mobile"]))):
    """课件详情（含授课模式用的 `slides`）。"""
    return success_response(await service.mobile_detail(courseware_id, user))


@router.get("/options")
async def options(user: AuthenticatedUser = Depends(require_permissions(["courseware:list"]))):
    return success_response(await service.options(user))


@router.get("/my-shares", include_in_schema=False)
async def my_shares(response: Response, page: int = Query(default=1, ge=1), page_size: int = Query(default=10, ge=1, le=100),
                    user: AuthenticatedUser = courseware_editor):
    response.headers["Cache-Control"] = "no-store"
    return success_response(await service.my_shares(page, page_size, user))


@router.delete("/my-shares/{kind}/{target_id}/{channel}", include_in_schema=False)
async def revoke_my_share(kind: Literal["file", "folder"], target_id: UUID,
                          channel: Literal["internal", "external"], user: AuthenticatedUser = courseware_editor):
    return success_response(await service.revoke_my_share(
        target_id, user, folder=kind == "folder", external=channel == "external",
    ))


@router.get("")
async def list_courseware(query: CoursewareListQuery = Depends(), user: AuthenticatedUser = Depends(require_permissions(["courseware:list"]))):
    return success_response(await service.list(query, user))


@router.post("")
async def upload_courseware(payload: CoursewareCreate, user: AuthenticatedUser = Depends(require_permissions(["courseware:create"]))):
    return success_response(await service.create(
        name=payload.name, course_id=payload.course_id, description=payload.description,
        file_id=payload.file_id, folder_id=payload.folder_id, user=user,
    ))


@router.post("/folders")
async def create_folder(payload: CoursewareFolderCreate, user: AuthenticatedUser = folder_writer):
    return success_response(await service.create_folder(payload, user))


@router.put("/folders/{folder_id}")
async def rename_folder(folder_id: UUID, payload: CoursewareFolderRename, user: AuthenticatedUser = folder_writer):
    return success_response(await service.rename_folder(folder_id, payload, user))


@router.delete("/folders/{folder_id}")
async def delete_folder(folder_id: UUID, user: AuthenticatedUser = folder_writer):
    return success_response(await service.delete_folder(folder_id, user))


@router.get("/folders/{folder_id}/shares")
async def folder_shares(folder_id: UUID, user: AuthenticatedUser = folder_writer):
    return success_response(await service.current_folder_shares(folder_id, user))


@router.get("/folders/{folder_id}/download", response_class=StreamingResponse, include_in_schema=False)
async def download_folder(folder_id: UUID, user: AuthenticatedUser = Depends(require_permissions(["courseware:list"]))):
    target, size, name = await service.download_folder(folder_id, user)
    return StreamingResponse(iter(lambda: target.read(1024 * 1024), b""), media_type="application/zip",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}", "Content-Length": str(size),
                 "Cache-Control": "no-store"}, background=BackgroundTask(target.close))


@router.put("/folders/{folder_id}/shares")
async def share_folder(folder_id: UUID, payload: CoursewareShareWrite, user: AuthenticatedUser = folder_writer):
    return success_response(await service.share(folder_id, payload.class_ids, user, user_ids=payload.user_ids, folder=True))


@router.get("/folders/{folder_id}/share-recipients")
async def folder_share_recipients(folder_id: UUID, keyword: str = Query(default="", max_length=128), user: AuthenticatedUser = folder_writer):
    return success_response(await service.share_recipients(folder_id, keyword, user, folder=True))


@router.get("/folders/{folder_id}/external-link", include_in_schema=False)
async def folder_external_link(folder_id: UUID, response: Response, user: AuthenticatedUser = folder_writer):
    response.headers["Cache-Control"] = "no-store"
    return success_response(await service.external_link(folder_id, user, folder=True))


@router.put("/folders/{folder_id}/external-link", include_in_schema=False)
async def publish_folder_external_link(folder_id: UUID, payload: CoursewareExternalLinkWrite, response: Response,
                                       user: AuthenticatedUser = folder_writer):
    response.headers["Cache-Control"] = "no-store"
    password = payload.password.get_secret_value() if payload.password is not None else None
    return success_response(await service.publish_external_link(folder_id, password, user, folder=True))


@router.delete("/folders/{folder_id}/external-link", include_in_schema=False)
async def revoke_folder_external_link(folder_id: UUID, user: AuthenticatedUser = folder_writer):
    return success_response(await service.revoke_external_link(folder_id, user, folder=True))


@router.get("/{courseware_id}")
async def detail(courseware_id: str, user: AuthenticatedUser = Depends(require_any_permissions(["courseware:detail", "courseware:list", "courseware:mobile"]))):
    return success_response(await service.detail(courseware_id, user))


@router.get("/{courseware_id}/download")
async def download(courseware_id: str, user: AuthenticatedUser = Depends(require_any_permissions(["courseware:export", "courseware:list", "courseware:mobile"]))):
    """返回课件文件的临时签名下载链接（file_attachment）。"""
    return success_response(await service.download(courseware_id, user))


@router.put("/{courseware_id}/shares")
async def share(courseware_id: str, payload: CoursewareShareWrite, user: AuthenticatedUser = courseware_editor):
    return success_response(await service.share(courseware_id, payload.class_ids, user,
        preserve_unavailable=payload.preserve_unavailable, user_ids=payload.user_ids))


@router.get("/{courseware_id}/share-recipients")
async def share_recipients(courseware_id: UUID, keyword: str = Query(default="", max_length=128), user: AuthenticatedUser = courseware_editor):
    return success_response(await service.share_recipients(courseware_id, keyword, user))


@router.get("/{courseware_id}/shared-users")
async def shared_users(courseware_id: UUID, user: AuthenticatedUser = courseware_editor):
    return success_response(await service.current_recipients(courseware_id, user))


@router.get("/{courseware_id}/external-link", include_in_schema=False)
async def external_link(courseware_id: UUID, response: Response, user: AuthenticatedUser = courseware_editor):
    response.headers["Cache-Control"] = "no-store"
    return success_response(await service.external_link(courseware_id, user))


@router.put("/{courseware_id}/external-link", include_in_schema=False)
async def publish_external_link(courseware_id: UUID, payload: CoursewareExternalLinkWrite, response: Response,
                                user: AuthenticatedUser = courseware_editor):
    response.headers["Cache-Control"] = "no-store"
    password = payload.password.get_secret_value() if payload.password is not None else None
    return success_response(await service.publish_external_link(courseware_id, password, user))


@router.delete("/{courseware_id}/external-link", include_in_schema=False)
async def revoke_external_link(courseware_id: UUID, user: AuthenticatedUser = courseware_editor):
    return success_response(await service.revoke_external_link(courseware_id, user))


@router.put("/{courseware_id}/name")
async def rename_courseware(courseware_id: UUID, payload: CoursewareRename, user: AuthenticatedUser = courseware_editor):
    return success_response(await service.rename(courseware_id, payload.name, user))


@router.put("/{courseware_id}/file")
async def replace_file(courseware_id: UUID, payload: CoursewareFileWrite, user: AuthenticatedUser = courseware_editor):
    return success_response(await service.replace_file(courseware_id, payload.file_id, user))


@router.post("/{courseware_id}/knowledge-sync", include_in_schema=False)
async def retry_knowledge_sync(courseware_id: UUID, user: AuthenticatedUser = courseware_editor):
    return success_response(await service.retry_knowledge_sync(courseware_id, user))


@router.get("/{courseware_id}/knowledge-options")
async def knowledge_options(courseware_id: UUID, user: AuthenticatedUser = courseware_editor):
    return success_response(await service.knowledge_options(courseware_id, user))


@router.post("/{courseware_id}/knowledge")
async def add_to_knowledge(courseware_id: UUID, payload: CoursewareKnowledgeWrite, user: AuthenticatedUser = courseware_editor):
    return success_response(await service.add_to_knowledge(
        courseware_id, payload.knowledge_base_id, user, starter_choices=payload.starter_choices,
    ))


@router.get("/{courseware_id}/knowledge/{base_id}/review-requirements")
async def knowledge_review_requirements(courseware_id: UUID, base_id: UUID, user: AuthenticatedUser = courseware_editor):
    return success_response(await service.knowledge_review_requirements(courseware_id, base_id, user))


@router.put("/{courseware_id}/folder")
async def move_courseware(courseware_id: UUID, payload: CoursewareMove, user: AuthenticatedUser = courseware_editor):
    return success_response(await service.move(courseware_id, payload.folder_id, user))


@router.delete("/{courseware_id}")
async def delete(courseware_id: str, user: AuthenticatedUser = Depends(require_any_permissions(["courseware:delete", "courseware:create"]))):
    return success_response(await service.delete(courseware_id, user))


__all__ = ["router"]
