"""教务侧附件统一入口（H-6）：新增上传一律走 file_attachment。

历史上学生作品、就业佐证、迎检材料各自维护了一套本地私有存储目录（*_storage.py）。
本模块把这三处的**新增文件**收口到 L1 的文件服务：

    限额流式读 → file_service.upload_bytes（申请 → 写入存储 → 完成）→ file_service.bind（绑到业务单据）

元数据落在 ``file_attachment``，文件本体落在统一的存储后端（开发环境为本地存储，生产为 OSS）。
三处旧的 ``*_storage.py`` 只保留只读能力，用于读取**历史数据**：
业务表的 ``file_id`` 为空即历史行，仍按原本地路径读取，待后续迁移脚本补齐。

场景上限沿用原配置（``*_max_*_size_mb``），避免改造后放宽或收紧既有约束。
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from uuid import UUID

from fastapi import UploadFile
from fastapi.responses import FileResponse, RedirectResponse, Response
from sqlmodel.ext.asyncio.session import AsyncSession

from app.modules.education.settings import get_settings
from app.core.exceptions import AppException
from app.modules.file.models import FileAttachment
from app.modules.file.service import file_item
from app.modules.file.service import service as file_service

MB = 1024 * 1024
CHUNK = 1024 * 1024

# ───────── 上传场景（scene_code）─────────
SCENE_WORK_COVER = "edu_student_work_cover"
SCENE_WORK_MATERIAL = "edu_student_work_material"
SCENE_EMPLOYMENT_EVIDENCE = "edu_employment_evidence"
SCENE_INSPECTION_MATERIAL = "edu_inspection_material"

# ───────── 业务单据类型（file_attachment.business_type_code：取业务主表表名）─────────
BUSINESS_STUDENT_WORK = "edu_student_work"
BUSINESS_EMPLOYMENT = "edu_grad_employment"
BUSINESS_INSPECTION_TASK = "edu_inspection_task"


def _register_scenes() -> None:
    from app.modules.file.service import register_file_scene

    settings = get_settings()
    register_file_scene(SCENE_WORK_COVER, kinds={"image"}, max_bytes=settings.student_work_max_cover_size_mb * MB, max_count=1)
    register_file_scene(
        SCENE_WORK_MATERIAL,
        kinds={"image", "document", "video", "other"},
        max_bytes=settings.student_work_max_file_size_mb * MB,
        max_count=24,
    )
    register_file_scene(
        SCENE_EMPLOYMENT_EVIDENCE,
        kinds={"image", "document", "video", "other"},
        max_bytes=settings.employment_max_file_size_mb * MB,
        max_count=12,
    )
    register_file_scene(
        SCENE_INSPECTION_MATERIAL,
        kinds={"image", "document", "video", "other"},
        max_bytes=settings.inspection_max_file_size_mb * MB,
        max_count=60,
    )


_register_scenes()


@dataclass(frozen=True)
class StoredFile:
    """一次成功入库的附件：业务表按这些字段冗余展示，file_id 用于回查与下载。"""

    file_id: UUID
    file_name: str
    extension: str
    content_type: str
    size: int
    sha256: str


async def _read_limited(upload: UploadFile, max_bytes: int) -> tuple[bytes, str]:
    """流式读取上传内容并计算 sha256；超限或为空时立即中断。"""
    chunks: list[bytes] = []
    digest = hashlib.sha256()
    total = 0
    while chunk := await upload.read(CHUNK):
        total += len(chunk)
        if total > max_bytes:
            raise AppException(f"单个文件不能超过 {max_bytes // MB}MB")
        digest.update(chunk)
        chunks.append(chunk)
    if not total:
        raise AppException("上传文件不能为空")
    return b"".join(chunks), digest.hexdigest()


async def store(
    session: AsyncSession,
    *,
    scene_code: str,
    business_type_code: str,
    business_id: UUID,
    upload: UploadFile,
    max_bytes: int,
    user: Any,
    org_id: UUID,
    business_sub_id: UUID | None = None,
) -> StoredFile:
    """把一次 multipart 上传写入 file_attachment 并绑定到业务单据（在调用方事务内绑定）。"""
    content, sha256 = await _read_limited(upload, max_bytes)
    file_name = Path(upload.filename or "").name or "file"
    content_type = (upload.content_type or "").split(";")[0].strip() or "application/octet-stream"
    item = await file_service.upload_bytes(
        scene_code=scene_code, file_name=file_name, content_type=content_type, content=content, user=user,
    )
    rows = await file_service.bind(
        session,
        [UUID(item["id"])],
        user=user,
        org_id=org_id,
        scene_code=scene_code,
        business_type_code=business_type_code,
        business_id=business_id,
        business_sub_id=business_sub_id,
        start_sort=0,
    )
    row = rows[0]
    return StoredFile(
        file_id=row.id,
        file_name=row.original_file_name,
        extension=row.extension,
        content_type=row.content_type,
        size=row.file_size,
        sha256=sha256,
    )


async def purge(file_id: UUID | None) -> None:
    """删除一份附件的元数据行与文件本体（用于业务行已删除后清理，在事务之外调用）。"""
    if file_id is None:
        return
    from app.framework.db.session import get_session_context

    async with get_session_context() as session:
        row = await session.get(FileAttachment, file_id)
        if row is None:
            return
        await file_service.delete_row(session, row)
        await session.commit()


async def safe_discard(file_ids: list[UUID], user: Any) -> None:
    """业务事务失败后的兜底清理：删除本次上传但仍处于待绑定状态的附件。"""
    for file_id in file_ids:
        try:
            await file_service.discard(file_id, user)
        except Exception:  # 已被绑定或已被清理时忽略，原异常继续抛出
            pass


async def signed_url(session: AsyncSession, file_id: UUID | None) -> str | None:
    """file_attachment 的临时签名下载地址；文件不存在时返回 None。"""
    if file_id is None:
        return None
    row = await session.get(FileAttachment, file_id)
    return file_item(row)["url"] if row is not None else None


async def read_bytes(session: AsyncSession, file_id: UUID | None) -> bytes | None:
    """直接读取文件本体（导出打包等场景）；文件不存在时返回 None。"""
    if file_id is None:
        return None
    row = await session.get(FileAttachment, file_id)
    if row is None:
        return None
    from app.framework.files.storage import get_storage

    return await get_storage(row.storage_backend).read(row.storage_key, max_bytes=row.file_size)


def download_response(*, url: str | None, path: Path | None, filename: str, content_type: str) -> Response:
    """统一下载出口：新数据走签名链接重定向，历史数据回落本地文件。"""
    if url:
        return RedirectResponse(url, status_code=307)
    if path is None or not path.is_file():
        raise AppException("文件不存在", 404)
    return FileResponse(path, filename=filename, media_type=content_type)


__all__ = [
    "BUSINESS_EMPLOYMENT", "BUSINESS_INSPECTION_TASK", "BUSINESS_STUDENT_WORK",
    "SCENE_EMPLOYMENT_EVIDENCE", "SCENE_INSPECTION_MATERIAL", "SCENE_WORK_COVER", "SCENE_WORK_MATERIAL",
    "StoredFile", "download_response", "purge", "read_bytes", "safe_discard", "signed_url", "store",
]
