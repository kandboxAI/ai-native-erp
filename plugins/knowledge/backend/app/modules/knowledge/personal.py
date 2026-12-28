"""本人资料直接导入 WeKnora，复用文件中心提供桌面下载和预览。"""

import base64
import binascii
import logging
import math
import time
from pathlib import PurePath
from uuid import UUID

from sqlalchemy.exc import IntegrityError

from app.core.config import get_settings
from app.core.exceptions import AppException
from app.framework.db.session import get_session_context
from app.framework.harness_context import is_model_request
from app.integrations.knowledge.weknora import (
    PERSONAL_BASE_MARKER, SEARCH_BATCH_SIZE, base_snapshot, rows, source_snapshot, vision_model_matches,
)
from app.modules.file.models import FileAttachment, STATUS_BOUND
from app.modules.file.service import DOCUMENT_MAX_BYTES, register_file_access, register_file_scene, service as files
from . import folders, personal_repository as repo, service
from .models import KbPersonalDocument, KbPersonalFolder
from .position_lifecycle import default_base_models
from .schemas import FileDocumentUpload, KnowledgeBaseCreate, KnowledgeBaseEdit, ManualDocumentCreate

logger = logging.getLogger(__name__)
MAX_PREVIEW_BYTES = 200_000
TEXT_EXTENSIONS = {".md", ".markdown", ".txt", ".csv"}
ATTACHMENT_METADATA_KEY = "erp_attachment_id"
_PERSONAL_BASE_CACHE_TTL_SECONDS = 300.0
_PERSONAL_REMOTE_DOCS_CACHE_TTL_SECONDS = 20.0
_personal_base_cache: dict[tuple[str, UUID, UUID], tuple[str, float]] = {}
_personal_remote_docs_cache: dict[tuple[str, UUID, UUID], tuple[list[dict], float]] = {}


def _personal_base_cache_key(user, connection_id: UUID) -> tuple[str, UUID, UUID]:
    return (str(getattr(user, "tenant_schema", "") or getattr(user, "tenant_id", "")), connection_id, user.user_id)


def _cached_personal_base(user, connection_id: UUID) -> str | None:
    entry = _personal_base_cache.get(_personal_base_cache_key(user, connection_id))
    if entry is None:
        return None
    base_no, expires_at = entry
    if time.monotonic() >= expires_at:
        _personal_base_cache.pop(_personal_base_cache_key(user, connection_id), None)
        return None
    return base_no


def _remember_personal_base(user, connection_id: UUID, base_no: str) -> None:
    if len(_personal_base_cache) >= 1024:
        now = time.monotonic()
        for key in [k for k, (_, exp) in _personal_base_cache.items() if exp <= now]:
            _personal_base_cache.pop(key, None)
        if len(_personal_base_cache) >= 1024:
            _personal_base_cache.clear()
    _personal_base_cache[_personal_base_cache_key(user, connection_id)] = (
        base_no, time.monotonic() + _PERSONAL_BASE_CACHE_TTL_SECONDS,
    )


def _forget_personal_base(user, connection_id: UUID) -> None:
    key = _personal_base_cache_key(user, connection_id)
    _personal_base_cache.pop(key, None)
    _personal_remote_docs_cache.pop(key, None)


def _invalidate_personal_remote_docs(user, connection_id: UUID | None) -> None:
    if connection_id is not None:
        _personal_remote_docs_cache.pop(_personal_base_cache_key(user, connection_id), None)
        return
    tenant_key = str(getattr(user, "tenant_schema", "") or getattr(user, "tenant_id", ""))
    for key in [k for k in _personal_remote_docs_cache if k[0] == tenant_key and k[2] == user.user_id]:
        _personal_remote_docs_cache.pop(key, None)


def _cached_personal_remote_docs(user, connection_id: UUID) -> list[dict] | None:
    entry = _personal_remote_docs_cache.get(_personal_base_cache_key(user, connection_id))
    if entry is None:
        return None
    docs, expires_at = entry
    if time.monotonic() >= expires_at:
        _personal_remote_docs_cache.pop(_personal_base_cache_key(user, connection_id), None)
        return None
    return docs


def _remember_personal_remote_docs(user, connection_id: UUID, remote_docs: list[dict]) -> None:
    # 存在正在解析的文档时不缓存，确保轮询能够立即看到完成状态。
    if any(isinstance(doc, dict) and doc.get("parse_status") in {"pending", "processing", "running", "finalizing"} for doc in remote_docs):
        _invalidate_personal_remote_docs(user, connection_id)
        return
    if len(_personal_remote_docs_cache) >= 512:
        now = time.monotonic()
        for key in [k for k, (_, exp) in _personal_remote_docs_cache.items() if exp <= now]:
            _personal_remote_docs_cache.pop(key, None)
        if len(_personal_remote_docs_cache) >= 512:
            _personal_remote_docs_cache.clear()
    _personal_remote_docs_cache[_personal_base_cache_key(user, connection_id)] = (
        remote_docs, time.monotonic() + _PERSONAL_REMOTE_DOCS_CACHE_TTL_SECONDS,
    )

FILE_SCENE = register_file_scene(repo.SCENE, kinds={"document", "image", "video", "other"}, max_bytes=DOCUMENT_MAX_BYTES,
                                 extra_content_types={"text/plain": "txt", "text/markdown": "md", "text/csv": "csv"})


async def can_read(_session, user, owner_user_id):
    return not is_model_request() and "knowledge" in user.enabled_plugin_keys and user.user_id == owner_user_id


register_file_access(repo.BUSINESS_TYPE, can_read)


async def active_connection_scope(session, org_id):
    if org_id is None:
        return None, None
    connections = await repo.active_connections(session, org_id)
    if len(connections) != 1:
        return None, None
    cutoff_at = await repo.latest_deleted_connection_at(session, org_id)
    return connections[0].id, cutoff_at


def _tag_connection_flex(row, connection_id, *, version_no: int | None = None) -> bool:
    if not hasattr(row, "flex_form"):
        return False
    if connection_id is None and (version_no is None or version_no <= 1):
        return False
    flex = dict(row.flex_form) if isinstance(row.flex_form, dict) else {}
    if connection_id is not None:
        flex["connection_id"] = str(connection_id)
    if version_no is not None and version_no > 1:
        flex["version_no"] = version_no
    row.flex_form = flex
    return True


async def require_folder(session, user, folder_id, *, connection_id=None, cutoff_at=None):
    if folder_id is not None and await repo.folder(
        session, user.user_id, folder_id, connection_id=connection_id, cutoff_at=cutoff_at,
    ) is None:
        raise AppException("文件夹不存在或无权访问", status_code=404)


async def folder_path(session, user, folder_id, *, connection_id=None, cutoff_at=None):
    names = []
    while folder_id is not None:
        row = await repo.folder(
            session, user.user_id, folder_id, connection_id=connection_id, cutoff_at=cutoff_at,
        )
        if row is None:
            raise AppException("文件夹不存在或无权访问", status_code=404)
        names.append(row.folder_name)
        folder_id = row.parent_id
    path = "/".join(reversed(names))
    if path:
        folders.path_parts(path)
    return path


async def engine_base(session, user):
    connections = await repo.active_connections(session, user.org_id)
    if len(connections) != 1:
        raise AppException("个人知识库需要当前组织有且仅有一个启用的知识引擎连接，请联系管理员", status_code=409)
    connection, = connections
    engine = await service.client(connection, user)
    tenant_no = connection.weknora_tenant_no
    name = str(user.user_id)
    description = f"{PERSONAL_BASE_MARKER}{user.tenant_id}:{name}"
    records = rows(await engine.request("/knowledge-bases"))
    matches = [record for record in records if record.get("name") == name
               and (tenant_no is None or str(record.get("tenant_id")) == tenant_no)]
    if matches:
        if len(matches) != 1 or matches[0].get("description") != description:
            raise AppException("个人知识库归属冲突，请联系管理员", status_code=409)
        base = await engine.base(matches[0]["id"])
    else:
        qg = service.connection_question_generation(connection)
        base = await engine.create_base(KnowledgeBaseCreate(
            connection_id=connection.id, knowledge_base_name=name, description=description,
            is_review_exempt=True,
            is_question_generation_enabled=qg["enabled"],
            question_generation_count=qg["question_count"],
            **default_base_models(await engine.models(), get_settings(), connection),
        ))
    if ((tenant_no is not None and str(base.get("tenant_id")) != tenant_no)
            or base.get("name") != name or base.get("description") != description):
        raise AppException("个人知识库归属校验失败", status_code=502)
    if matches:
        await apply_default_models(engine, connection, base)
    _remember_personal_base(user, connection.id, base["id"])
    return engine, base["id"]


async def apply_default_models(engine, connection, base):
    defaults = default_base_models(await engine.models(), get_settings(), connection)
    embedding = defaults["embedding_model_no"]
    summary = defaults["summary_model_no"]
    vision = defaults["vision_model_no"]
    changes = {}
    current_embedding = base.get("embedding_model_id")
    # 已有文档的向量索引依赖原模型，沿用现有引擎编辑限制。
    if embedding != current_embedding and (not current_embedding or not await engine.base_has_documents(base["id"])):
        changes["embedding_model_no"] = embedding
    if summary != base.get("summary_model_id"):
        changes["summary_model_no"] = summary
    if vision and not vision_model_matches(base, vision):
        changes["vision_model_no"] = vision
    if changes:
        await engine.edit_base(base["id"], KnowledgeBaseEdit(
            knowledge_base_name=base["name"], source_hash_snapshot=base_snapshot(base), **changes,
        ))
    qg = service.connection_question_generation(connection)
    if hasattr(engine, "sync_question_generation"):
        await engine.sync_question_generation(
            base["id"],
            enabled=qg["enabled"],
            question_count=qg["question_count"],
            default_summary=summary,
        )


async def bind_file(session, user, folder_id, file_id, *, connection_id=None, version_no: int | None = None):
    saved, = await files.bind(session, [file_id], user=user, org_id=user.org_id, scene_code=repo.SCENE,
                              business_type_code=repo.BUSINESS_TYPE, business_id=user.user_id,
                              business_sub_id=folder_id)
    if _tag_connection_flex(saved, connection_id, version_no=version_no):
        session.add(saved)
    return saved


def _personal_version_no(row) -> int:
    raw = (getattr(row, "flex_form", None) or {}).get("version_no")
    return raw if isinstance(raw, int) and raw > 0 else 1


def _remote_status_code(remote) -> str:
    if remote is None:
        return "missing"
    parse_status = remote.get("parse_status")
    enable_status = remote.get("enable_status")
    if parse_status in {"pending", "processing", "running", "finalizing"}:
        return "indexing"
    if parse_status == "failed":
        return "failed"
    if enable_status not in (None, "enabled"):
        return "disabled"
    if parse_status == "completed":
        return "ready"
    return "saved"


def file_metadata(row, *, status_code: str = "saved"):
    return {
        "id": row.id,
        "file_name": row.original_file_name,
        "content_type": row.content_type,
        "file_size": row.file_size,
        "folder_id": row.business_sub_id,
        "saved_at": row.bound_at,
        "version_no": _personal_version_no(row),
        "status_code": status_code,
    }


async def browse(user, folder_id, query, page, page_size, *, recent=False):
    async with get_session_context() as session:
        connection_id, cutoff_at = await active_connection_scope(session, getattr(user, "org_id", None))
        if connection_id is None:
            return {"folders": [], "files": [], "total": 0}
        await require_folder(session, user, folder_id, connection_id=connection_id, cutoff_at=cutoff_at)
        folders = (
            await repo.child_folders(session, user.user_id, folder_id, connection_id=connection_id, cutoff_at=cutoff_at)
            if not query and not recent else []
        )
        records, total = await repo.file_page(
            session, user.user_id, folder_id, query, page, page_size,
            recent=recent, connection_id=connection_id, cutoff_at=cutoff_at,
        )
        statuses: dict[UUID, str] = {}
        if records and not recent:
            links = await repo.online_documents_by_files(session, user.user_id, [row.id for row in records])
            remote_docs = _cached_personal_remote_docs(user, connection_id)
            if remote_docs is None:
                try:
                    engine, base_no = await _existing_engine_base(session, user)
                    remote_docs = await engine.documents(base_no) if engine is not None and base_no is not None else None
                except AppException:
                    _forget_personal_base(user, connection_id)
                    remote_docs = None
                else:
                    if remote_docs is not None and engine is not None and getattr(engine, "transport", None) is None:
                        _remember_personal_remote_docs(user, connection_id, remote_docs)
            if remote_docs is not None:
                by_id = {doc.get("id"): doc for doc in remote_docs if isinstance(doc, dict) and doc.get("id")}
                by_attachment = {
                    doc["metadata"][ATTACHMENT_METADATA_KEY]: doc
                    for doc in remote_docs
                    if isinstance(doc, dict)
                    and isinstance(doc.get("metadata"), dict)
                    and doc["metadata"].get(ATTACHMENT_METADATA_KEY)
                }
                for row in records:
                    link = links.get(row.id)
                    remote = by_id.get(link.weknora_knowledge_no) if link is not None else by_attachment.get(str(row.id))
                    statuses[row.id] = _remote_status_code(remote)
        return {
            "folders": [{"id": row.id, "folder_name": row.folder_name} for row in folders],
            "files": [file_metadata(row, status_code=statuses.get(row.id, "saved")) for row in records],
            "total": total,
        }


async def create_folder(user, folder_id, name):
    if user.org_id is None:
        raise AppException("当前账号未关联组织", status_code=403)
    async with get_session_context() as session:
        connection_id, cutoff_at = await active_connection_scope(session, user.org_id)
        if connection_id is None:
            raise AppException("个人知识库需要当前组织有且仅有一个启用的知识引擎连接，请联系管理员", status_code=409)
        path = await folder_path(session, user, folder_id, connection_id=connection_id, cutoff_at=cutoff_at)
        if "/" in name:
            raise AppException("文件夹名称不能包含斜杠", status_code=422)
        folders.path_parts(f"{path}/{name}" if path else name)
        await repo.cleanup_orphaned_sibling_folder(
            session, user.user_id, folder_id, name, connection_id=connection_id, cutoff_at=cutoff_at,
        )
        row = KbPersonalFolder(org_id=user.org_id, owner_user_id=user.user_id, parent_id=folder_id,
                               folder_name=name, created_by=user.user_id, updated_by=user.user_id,
                               flex_form={"connection_id": str(connection_id)})
        session.add(row)
        result = {"id": row.id, "folder_name": name}
        try:
            await session.commit()
        except IntegrityError as exc:
            raise AppException("当前目录已有同名文件夹", status_code=409) from exc
        return result


async def save_file(user, folder_id, file_id, *, prefetched_content: bytes | None = None):
    if user.org_id is None:
        raise AppException("当前账号未关联组织", status_code=403)
    async with get_session_context() as session:
        connection_id, cutoff_at = await active_connection_scope(session, user.org_id)
        if connection_id is None:
            raise AppException("个人知识库需要当前组织有且仅有一个启用的知识引擎连接，请联系管理员", status_code=409)
        path = await folder_path(session, user, folder_id, connection_id=connection_id, cutoff_at=cutoff_at)
        await repo.lock_library(session, user)
        ingest_kwargs = {"prefetched_content": prefetched_content} if prefetched_content is not None else {}
        _, content = await files.read_pending_for_ingest(
            session, file_id, user=user, org_id=user.org_id, scene_code=repo.SCENE, **ingest_kwargs,
        )
        saved = await bind_file(session, user, folder_id, file_id, connection_id=connection_id)
        engine, base_no = await engine_base(session, user)
        try:
            await engine.create_document(base_no, file=saved, content=content, folder_path=path,
                                         metadata={ATTACHMENT_METADATA_KEY: str(saved.id)})
        except AppException as error:
            if error.status_code == 409:
                duplicate = await repo.find_by_content_md5(
                    session, user.user_id, user.org_id, saved.content_md5,
                    exclude_file_id=saved.id, connection_id=connection_id, cutoff_at=cutoff_at,
                )
                if duplicate is not None:
                    raise AppException(
                        f"我的知识库中已存在内容完全相同的文件「{duplicate.original_file_name}」，无需重复上传",
                        status_code=409,
                    ) from None
            raise
        result = file_metadata(saved)
        await session.commit()
        _invalidate_personal_remote_docs(user, connection_id)
        return result


def _folder_path_from_map(folders_by_id, folder_id) -> str:
    names = []
    seen = set()
    current_id = folder_id
    while current_id is not None and current_id not in seen:
        seen.add(current_id)
        row = folders_by_id.get(current_id)
        if row is None:
            break
        names.append(row.folder_name)
        current_id = row.parent_id
    return "/".join(reversed(names))


async def match_files(user, file_names):
    """按文件名预检当前账号个人知识库中的同名文件及可覆盖状态。"""
    normalized = [name.strip() for name in file_names if name and name.strip()]
    unique_names = list(dict.fromkeys(normalized))
    if not unique_names or getattr(user, "org_id", None) is None:
        return {"items": [{"file_name": name, "matches": []} for name in normalized]}
    async with get_session_context() as session:
        connection_id, cutoff_at = await active_connection_scope(session, user.org_id)
        if connection_id is None:
            return {"items": [{"file_name": name, "matches": []} for name in normalized]}
        records = await repo.matching_files_by_names(
            session, user.user_id, user.org_id, unique_names,
            connection_id=connection_id, cutoff_at=cutoff_at,
        )
        if not records:
            return {"items": [{"file_name": name, "matches": []} for name in normalized]}
        links = await repo.online_documents_by_files(session, user.user_id, [row.id for row in records])
        folder_rows = await repo.all_folders(session, user.user_id, connection_id=connection_id, cutoff_at=cutoff_at)
        folders_by_id = {row.id: row for row in folder_rows}
        statuses: dict[UUID, str] = {}
        try:
            engine, base_no = await _existing_engine_base(session, user)
            remote_docs = await engine.documents(base_no) if engine is not None and base_no is not None else None
        except AppException:
            remote_docs = None
        if remote_docs is not None:
            by_id = {doc.get("id"): doc for doc in remote_docs if isinstance(doc, dict) and doc.get("id")}
            by_attachment = {
                doc["metadata"][ATTACHMENT_METADATA_KEY]: doc
                for doc in remote_docs
                if isinstance(doc, dict)
                and isinstance(doc.get("metadata"), dict)
                and doc["metadata"].get(ATTACHMENT_METADATA_KEY)
            }
            for row in records:
                link = links.get(row.id)
                remote = by_id.get(link.weknora_knowledge_no) if link is not None else by_attachment.get(str(row.id))
                statuses[row.id] = _remote_status_code(remote)
        by_name: dict[str, list[dict]] = {name: [] for name in unique_names}
        for row in records:
            status_code = statuses.get(row.id, "saved")
            can_replace = status_code != "indexing"
            conflict_reason = "原文件正在解析中，请稍后刷新状态" if not can_replace else None
            by_name.setdefault(row.original_file_name, []).append({
                "file_id": str(row.id),
                "file_name": row.original_file_name,
                "folder_id": str(row.business_sub_id) if row.business_sub_id else None,
                "folder_path": _folder_path_from_map(folders_by_id, row.business_sub_id) if row.business_sub_id else "",
                "current_version_no": _personal_version_no(row),
                "status_code": status_code,
                "can_replace": can_replace,
                "conflict_reason": conflict_reason,
            })
        return {
            "items": [{"file_name": name, "matches": by_name.get(name, [])} for name in normalized],
        }


async def replace_file(user, target_file_id, new_file_id, *, prefetched_content: bytes | None = None):
    """用新上传的文件覆盖个人知识库中的已有文件，递增版本号并清理旧副本。"""
    if user.org_id is None:
        raise AppException("当前账号未关联组织", status_code=403)
    old = previous_no = None
    engine = base_no = None
    async with get_session_context() as session, session.begin():
        connection_id, cutoff_at = await active_connection_scope(session, user.org_id)
        if connection_id is None:
            raise AppException("个人知识库需要当前组织有且仅有一个启用的知识引擎连接，请联系管理员", status_code=409)
        await repo.lock_library(session, user)
        previous = await repo.personal_file(
            session, user.user_id, user.org_id, target_file_id,
            connection_id=connection_id, cutoff_at=cutoff_at,
        )
        if previous is None:
            raise AppException("原文件不存在或已更新，请刷新后重试", status_code=404)
        ingest_kwargs = {"prefetched_content": prefetched_content} if prefetched_content is not None else {}
        pending, content = await files.read_pending_for_ingest(
            session, new_file_id, user=user, org_id=user.org_id, scene_code=repo.SCENE, **ingest_kwargs,
        )
        if previous.content_md5 and pending.content_md5 == previous.content_md5:
            raise AppException(
                f"上传的文件与当前版本「{previous.original_file_name}」内容完全相同，无需重复更新",
                status_code=409,
            )
        duplicate = await repo.find_by_content_md5(
            session, user.user_id, user.org_id, pending.content_md5,
            exclude_file_id=previous.id, connection_id=connection_id, cutoff_at=cutoff_at,
        )
        if duplicate is not None:
            raise AppException(
                f"我的知识库中已存在内容完全相同的文件「{duplicate.original_file_name}」，无需重复上传",
                status_code=409,
            )
        folder_id = previous.business_sub_id
        path = await folder_path(session, user, folder_id, connection_id=connection_id, cutoff_at=cutoff_at)
        engine, base_no = await engine_base(session, user)
        link = await repo.online_document(session, user.user_id, previous.id)
        if link is not None:
            previous_no = link.weknora_knowledge_no
            try:
                remote = await engine.document(previous_no)
            except AppException as error:
                if error.status_code == 404:
                    previous_no = None
                else:
                    raise
            else:
                if remote.get("id") != previous_no or remote.get("knowledge_base_id") != base_no:
                    raise AppException("原文件不属于当前个人库，不能覆盖", status_code=409)
                if remote.get("parse_status") in {"pending", "processing", "running", "finalizing"}:
                    raise AppException("原文件正在解析中，请稍后刷新状态", status_code=409)
        else:
            matches = [
                remote for remote in await engine.documents(base_no)
                if remote.get("type") == "file"
                and isinstance(remote.get("metadata"), dict)
                and remote["metadata"].get(ATTACHMENT_METADATA_KEY) == str(previous.id)
            ]
            if len(matches) > 1:
                raise AppException("个人知识库中存在多个关联副本，请联系管理员核对后处理", status_code=409)
            if matches:
                if matches[0].get("parse_status") in {"pending", "processing", "running", "finalizing"}:
                    raise AppException("原文件正在解析中，请稍后刷新状态", status_code=409)
                previous_no = matches[0].get("id")
        next_version = _personal_version_no(previous) + 1
        saved = await bind_file(
            session, user, folder_id, new_file_id,
            connection_id=connection_id, version_no=next_version,
        )
        try:
            remote_created = await engine.create_document(
                base_no, file=saved, content=content, folder_path=path,
                metadata={ATTACHMENT_METADATA_KEY: str(saved.id)},
            )
        except AppException as error:
            if error.status_code == 409:
                duplicate = await repo.find_by_content_md5(
                    session, user.user_id, user.org_id, saved.content_md5,
                    exclude_file_id=saved.id, connection_id=connection_id, cutoff_at=cutoff_at,
                )
                if duplicate is not None:
                    raise AppException(
                        f"我的知识库中已存在内容完全相同的文件「{duplicate.original_file_name}」，无需重复上传",
                        status_code=409,
                    ) from None
            raise
        if link is not None:
            await session.delete(link)
            await session.flush()
        old = await files.remove_bound_reference(
            session, previous.id, org_id=previous.org_id,
            scene_code=repo.SCENE, business_type_code=repo.BUSINESS_TYPE, business_id=user.user_id,
        )
        status_code = _remote_status_code(remote_created) if isinstance(remote_created, dict) else "indexing"
        result = file_metadata(saved, status_code=status_code)
    _invalidate_personal_remote_docs(user, connection_id)
    if previous_no and engine is not None and base_no is not None:
        try:
            await engine.delete_document(previous_no, base_no)
        except AppException as error:
            logger.warning("清理已覆盖的个人知识文档失败 (%s): %s", previous_no, type(error).__name__)
    if old:
        try:
            await files.delete_storage_object(old)
        except Exception as error:
            logger.warning("清理已覆盖的个人文件失败 (%s): %s", old.id, type(error).__name__)
    return result


async def replace_uploaded_file(user, payload):
    async with get_session_context() as session:
        connection_id, cutoff_at = await active_connection_scope(session, getattr(user, "org_id", None))
        if connection_id is None:
            raise AppException("个人知识库需要当前组织有且仅有一个启用的知识引擎连接，请联系管理员", status_code=409)
        if not await repo.owns_file(
            session, user.user_id, payload.target_file_id,
            connection_id=connection_id, cutoff_at=cutoff_at,
        ):
            raise AppException("原文件不存在或已更新，请刷新后重试", status_code=404)
    try:
        content = base64.b64decode(payload.content_base64, validate=True)
    except (ValueError, binascii.Error):
        raise AppException("文件编码无效", status_code=422) from None
    content_type = payload.content_type if payload.content_type in FILE_SCENE.content_types() else "application/octet-stream"
    name = payload.file_name.replace("\\", "/").rsplit("/", 1)[-1]
    if not name.strip() or any(ord(char) < 32 for char in name):
        raise AppException("文件名称无效", status_code=422)
    uploaded = await files.upload_bytes(
        scene_code=repo.SCENE, file_name=name, content_type=content_type, content=content, user=user,
    )
    return await replace_file(user, payload.target_file_id, UUID(uploaded["id"]), prefetched_content=content)


async def upload_file(user, payload):
    async with get_session_context() as session:
        connection_id, cutoff_at = await active_connection_scope(session, getattr(user, "org_id", None))
        if connection_id is None:
            raise AppException("个人知识库需要当前组织有且仅有一个启用的知识引擎连接，请联系管理员", status_code=409)
        await require_folder(session, user, payload.folder_id, connection_id=connection_id, cutoff_at=cutoff_at)
    try:
        content = base64.b64decode(payload.content_base64, validate=True)
    except (ValueError, binascii.Error):
        raise AppException("文件编码无效", status_code=422) from None
    content_type = payload.content_type if payload.content_type in FILE_SCENE.content_types() else "application/octet-stream"
    name = payload.file_name.replace("\\", "/").rsplit("/", 1)[-1]
    if not name.strip() or any(ord(char) < 32 for char in name):
        raise AppException("文件名称无效", status_code=422)
    uploaded = await files.upload_bytes(scene_code=repo.SCENE, file_name=name,
                                       content_type=content_type, content=content, user=user)
    return await save_file(user, payload.folder_id, UUID(uploaded["id"]), prefetched_content=content)


async def file_link(user, file_id):
    async with get_session_context() as session:
        connection_id, cutoff_at = await active_connection_scope(session, getattr(user, "org_id", None))
        if connection_id is None or not await repo.owns_file(
            session, user.user_id, file_id, connection_id=connection_id, cutoff_at=cutoff_at,
        ):
            raise AppException("文件不存在或无权访问", status_code=404)
    return await files.download_url(file_id, user)


async def delete_file(user, file_id):
    if user.org_id is None:
        raise AppException("当前账号未关联组织", status_code=403)
    async with get_session_context() as session, session.begin():
        await repo.lock_library(session, user)
        attachment = await repo.personal_file(session, user.user_id, user.org_id, file_id)
        if attachment is None:
            raise AppException("文件不存在或无权访问", status_code=404)
        engine, base_no = await engine_base(session, user)
        link = await repo.online_document(session, user.user_id, file_id)
        document_no = link.weknora_knowledge_no if link is not None else None
        if link is not None:
            try:
                remote = await engine.document(document_no)
            except AppException as error:
                if error.status_code == 404:
                    # 更换引擎连接/空间后远端文档已不存在，允许清理本地个人记录。
                    document_no = None
                else:
                    raise
            else:
                if (remote.get("id") != document_no or remote.get("knowledge_base_id") != base_no
                        or remote.get("type") != "manual"):
                    raise AppException("在线文档不属于当前个人库，不能删除", status_code=409)
        else:
            matches = []
            for remote in await engine.documents(base_no):
                metadata = remote.get("metadata")
                if (remote.get("type") == "file" and isinstance(metadata, dict)
                        and metadata.get(ATTACHMENT_METADATA_KEY) == str(file_id)):
                    matches.append(remote)
            if len(matches) > 1:
                raise AppException("个人知识库中存在多个关联副本，请联系管理员核对后删除", status_code=409)
            if matches:
                document_no = matches[0].get("id")
                if not isinstance(document_no, str):
                    raise AppException("个人知识库文档标识无效，不能删除", status_code=502)
        if document_no is not None:
            await engine.delete_document(document_no, base_no)
        await files.delete_storage_object(attachment)
        if link is not None:
            await session.delete(link)
            await session.flush()
        await files.remove_bound_reference(
            session, file_id, org_id=user.org_id, scene_code=repo.SCENE,
            business_type_code=repo.BUSINESS_TYPE, business_id=user.user_id,
        )
    _invalidate_personal_remote_docs(user, getattr(getattr(engine, "connection", None), "id", None))
    return {"id": file_id, "deleted": True}


async def copy_for_contribution(user, file_id):
    async with get_session_context() as session:
        connection_id, cutoff_at = await active_connection_scope(session, getattr(user, "org_id", None))
        if connection_id is None or not await repo.owns_file(
            session, user.user_id, file_id, connection_id=connection_id, cutoff_at=cutoff_at,
        ):
            raise AppException("文件不存在或无权访问", status_code=404)
        row, content = await files.read_content(session, file_id, user=user)
        return FileDocumentUpload(file_name=row.original_file_name, content_type=row.content_type,
                                  content_base64=base64.b64encode(content).decode("ascii"))


async def preview_text(user, file_id):
    async with get_session_context() as session:
        connection_id, cutoff_at = await active_connection_scope(session, getattr(user, "org_id", None))
        if connection_id is None or not await repo.owns_file(
            session, user.user_id, file_id, connection_id=connection_id, cutoff_at=cutoff_at,
        ):
            raise AppException("文件不存在或无权访问", status_code=404)
        item = await session.get(FileAttachment, file_id)
        if item is None:
            raise AppException("文件不存在或无权访问", status_code=404)
        if PurePath(item.original_file_name).suffix.lower() not in TEXT_EXTENSIONS and item.content_type not in {
            "text/markdown", "text/plain", "text/csv",
        }:
            raise AppException("此文件类型请下载原件查看", status_code=422)
        if item.file_size > MAX_PREVIEW_BYTES:
            raise AppException("文件较大，请下载原件查看", status_code=413)
        _, content = await files.read_content(session, file_id, user=user)
    try:
        return {"text": content.decode("utf-8-sig")}
    except UnicodeDecodeError:
        raise AppException("此文件不是 UTF-8 文本，请下载原件查看", status_code=422) from None


async def require_markdown(session, user, file_id):
    row = await session.get(FileAttachment, file_id)
    if (row is None or row.business_id != user.user_id or row.scene_code != repo.SCENE
            or row.business_type_code != repo.BUSINESS_TYPE or row.status_code != STATUS_BOUND):
        raise AppException("文件不存在或已更新，请刷新后重试", status_code=404)
    if not row.original_file_name.lower().endswith(".md"):
        raise AppException("此文件类型暂不支持在线编辑", status_code=422)
    return row


async def write_markdown(user, payload):
    if user.org_id is None:
        raise AppException("当前账号未关联组织", status_code=403)
    if not payload.content.strip():
        raise AppException("请输入正文", status_code=422)
    content = payload.content.encode("utf-8")
    if len(content) > MAX_PREVIEW_BYTES:
        raise AppException("文档正文不能超过 200 KB", status_code=413)

    old = previous_no = None
    async with get_session_context() as session, session.begin():
        await repo.lock_library(session, user)
        previous = link = None
        if payload.file_id is not None:
            previous = await require_markdown(session, user, payload.file_id)
            name, folder_id = previous.original_file_name, previous.business_sub_id
            link = await repo.online_document(session, user.user_id, previous.id)
            if link:
                _, previous_content = await files.read_content(session, previous.id, user=user)
                if previous_content == content:
                    return file_metadata(previous)
        else:
            name, folder_id = payload.file_name, payload.folder_id
            if not name or not name.lower().endswith(".md") or any(
                char in "/\\\x7f" or ord(char) < 32 for char in name
            ):
                raise AppException("请输入有效的文件名", status_code=422)
        title = name[:-3].strip()
        if not title:
            raise AppException("请输入有效的文件名", status_code=422)
        path = await folder_path(session, user, folder_id)
        engine, base_no = await engine_base(session, user)
        connection_id = getattr(getattr(engine, "connection", None), "id", None)
        uploaded = await files.upload_bytes(
            scene_code=repo.SCENE, file_name=name, content_type="text/markdown", content=content, user=user,
        )
        next_version = _personal_version_no(previous) + 1 if previous is not None else 1
        saved = await bind_file(
            session, user, folder_id, UUID(uploaded["id"]),
            connection_id=connection_id, version_no=next_version,
        )
        if link:
            recreate = False
            try:
                remote = await engine.document(link.weknora_knowledge_no)
            except AppException as error:
                if error.status_code == 404:
                    recreate = True
                else:
                    raise
            else:
                if (remote.get("id") != link.weknora_knowledge_no or remote.get("knowledge_base_id") != base_no
                        or remote.get("type") != "manual"):
                    recreate = True
            if recreate:
                # 更换引擎连接/空间后旧远端文档不存在时，在当前个人库重新创建并更新映射。
                remote = await engine.create_document(base_no, payload=ManualDocumentCreate(
                    document_name=title, content=payload.content,
                ))
                if path:
                    await engine.move_documents_to_folder(base_no, [remote["id"]], path)
                link.weknora_knowledge_no = remote["id"]
            elif engine.manual_content(remote) != payload.content:
                await engine.edit_document(link.weknora_knowledge_no, base_no, source_snapshot(remote),
                                           remote["title"], payload.content)
            link.file_id, link.updated_by = saved.id, user.user_id
            _tag_connection_flex(link, connection_id)
            session.add(link)
            await session.flush()
        else:
            if previous:
                # 旧版编辑器保存的是文件，按原附件编号定位待替换的引擎副本。
                for remote_file in await engine.documents(base_no):
                    metadata = remote_file.get("metadata")
                    if (remote_file.get("type") == "file" and isinstance(metadata, dict)
                            and metadata.get(ATTACHMENT_METADATA_KEY) == str(previous.id)):
                        previous_no = remote_file["id"]
                        break
            remote = await engine.create_document(base_no, payload=ManualDocumentCreate(
                document_name=title, content=payload.content,
            ))
            if path:
                try:
                    await engine.move_documents_to_folder(base_no, [remote["id"]], path)
                except AppException:
                    try:
                        await engine.delete_document(remote["id"], base_no)
                    except AppException:
                        logger.warning("清理目录分配失败的个人在线文档失败 (%s)", remote["id"])
                    raise
            session.add(KbPersonalDocument(org_id=user.org_id, owner_user_id=user.user_id, file_id=saved.id,
                                           weknora_knowledge_no=remote["id"], created_by=user.user_id, updated_by=user.user_id,
                                           flex_form={"connection_id": str(connection_id)} if connection_id else {}))
        if previous:
            old = await files.remove_bound_reference(session, previous.id, org_id=previous.org_id,
                scene_code=repo.SCENE, business_type_code=repo.BUSINESS_TYPE, business_id=user.user_id)
        result = file_metadata(saved)
    _invalidate_personal_remote_docs(user, connection_id)
    if previous_no:
        try:
            await engine.delete_document(previous_no, base_no)
        except AppException as error:
            logger.warning("清理已替换的个人知识文档失败 (%s): %s", previous_no, type(error).__name__)
    if old:
        try:
            await files.delete_storage_object(old)
        except Exception as error:
            logger.warning("清理已替换的个人文件失败 (%s): %s", old.id, type(error).__name__)
    return result


async def _existing_engine_base(session, user):
    """只读定位当前登录人的 WeKnora 个人库；不存在时返回 None，不隐式建库。"""
    connections = await repo.active_connections(session, getattr(user, "org_id", None))
    if len(connections) != 1:
        return None, None
    connection, = connections
    engine = await service.client(connection, user)
    if getattr(engine, "transport", None) is None:
        cached_base_no = _cached_personal_base(user, connection.id)
        if cached_base_no is not None:
            return engine, cached_base_no
    tenant_no = connection.weknora_tenant_no
    name = str(user.user_id)
    description = f"{PERSONAL_BASE_MARKER}{user.tenant_id}:{name}"
    records = rows(await engine.request("/knowledge-bases"))
    matches = [record for record in records if record.get("name") == name
               and (tenant_no is None or str(record.get("tenant_id")) == tenant_no)]
    if not matches:
        return None, None
    if len(matches) != 1 or matches[0].get("description") != description:
        raise AppException("个人知识库归属冲突，请联系管理员", status_code=409)
    if getattr(engine, "transport", None) is None:
        _remember_personal_base(user, connection.id, matches[0]["id"])
    return engine, matches[0]["id"]


def _match_remote_documents(records, links, remote_docs):
    by_id = {doc.get("id"): doc for doc in remote_docs if isinstance(doc, dict) and doc.get("id")}
    by_attachment = {
        doc["metadata"][ATTACHMENT_METADATA_KEY]: doc
        for doc in remote_docs
        if isinstance(doc, dict)
        and isinstance(doc.get("metadata"), dict)
        and doc["metadata"].get(ATTACHMENT_METADATA_KEY)
    }
    matched = []
    for row in records:
        link = links.get(row.id)
        remote = by_id.get(link.weknora_knowledge_no) if link is not None else by_attachment.get(str(row.id))
        if remote is not None:
            matched.append((row, remote))
    return matched


def _has_personal_access(user) -> bool:
    from .catalog import PERSONAL_PERMISSION
    return (
        PERSONAL_PERMISSION in getattr(user, "permissions", ())
        and "knowledge" in getattr(user, "enabled_plugin_keys", ())
        and getattr(user, "org_id", None) is not None
    )


async def reference_options_in_session(session, user, query: str, limit: int):
    """在已有数据库会话中查询本人个人库及其文档候选项，避免重复建连与多余查询。"""
    if not _has_personal_access(user):
        return False, []
    connection_id, cutoff_at = await active_connection_scope(session, user.org_id)
    if connection_id is None:
        return False, []
    records = await repo.search_personal_file_options(
        session, user.user_id, user.org_id, query, limit, connection_id=connection_id, cutoff_at=cutoff_at,
    )
    if records:
        has_any = True
    elif query:
        has_any = await repo.has_personal_files(
            session, user.user_id, user.org_id, connection_id=connection_id, cutoff_at=cutoff_at,
        )
    else:
        has_any = False
    if not has_any:
        return False, []
    return True, [
        {
            "scope": "personal",
            "document_id": str(row.id),
            "document_name": service.protected_text(row.original_file_name, 256),
            "knowledge_base_name": "我的知识库",
        }
        for row in records
    ]


async def reference_options(user, query: str, limit: int):
    """供输入框 @kb: 选择菜单读取本人个人库及其文档候选项；不暴露原件链接。"""
    if not _has_personal_access(user):
        return False, []
    async with get_session_context() as session:
        return await reference_options_in_session(session, user, query, limit)


async def search_personal(query: str, user, *, file_ids=None, limit: int = 5):
    """在当前登录人的个人知识库中执行受控检索，返回脱敏片段并复核归属。"""
    if not _has_personal_access(user):
        return [], [], False
    if file_ids is not None and len(file_ids) == 0:
        return [], [], False
    async with get_session_context() as session:
        connection_id, cutoff_at = await active_connection_scope(session, user.org_id)
        if connection_id is None:
            return [], [], False
        records = await repo.readable_personal_files(
            session, user.user_id, user.org_id, file_ids, connection_id=connection_id, cutoff_at=cutoff_at,
        )
        if not records:
            return [], [], False
        links = await repo.online_documents_by_files(session, user.user_id, [row.id for row in records])
        engine, base_no = await _existing_engine_base(session, user)
    if engine is None or base_no is None:
        return [], [], False
    remote_docs = await engine.documents(base_no)
    matched = [
        (row, remote)
        for row, remote in _match_remote_documents(records, links, remote_docs)
        if remote.get("id") and remote.get("parse_status") == "completed" and remote.get("enable_status") == "enabled"
    ]
    if not matched:
        return [], [], False
    results, diagnostics = [], []
    connection_diagnostic = None
    for offset in range(0, len(matched), SEARCH_BATCH_SIZE):
        batch = matched[offset:offset + SEARCH_BATCH_SIZE]
        mapping = {remote["id"]: (row, remote) for row, remote in batch}
        hits, diagnostic = await engine.search(
            service.protected_text(query), {doc_no: base_no for doc_no in mapping}, limit,
        )
        connection_diagnostic = diagnostic
        if len(matched) > SEARCH_BATCH_SIZE:
            connection_diagnostic = {**diagnostic, "outcome": "batched_candidate_merge"}
        for hit in hits:
            row, remote = mapping[hit["knowledge_id"]]
            score = hit.get("score")
            results.append({
                "scope": "personal",
                "document_id": str(row.id),
                "document_name": service.protected_text(row.original_file_name, 256),
                "source_hash_snapshot": source_snapshot(remote),
                "chunk_no": service.external_chunk_no(hit.get("id")),
                "chunk_index": service.chunk_index(hit.get("chunk_index")),
                "content": service.protected_text(hit.get("content")),
                "truncated": len(str(hit.get("content", ""))) > 2000,
                "score": float(score) if type(score) in (int, float) and math.isfinite(score) else 0.0,
            })
    if connection_diagnostic is not None:
        diagnostics.append(connection_diagnostic)
    if results:
        hit_file_ids = [UUID(row["document_id"]) for row in results]
        async with get_session_context() as session:
            fresh_connection_id, fresh_cutoff = await active_connection_scope(session, user.org_id)
            fresh = await repo.readable_personal_files(
                session, user.user_id, user.org_id, hit_file_ids,
                connection_id=fresh_connection_id, cutoff_at=fresh_cutoff,
            )
        current = {str(row.id) for row in fresh}
        if any(row["document_id"] not in current for row in results):
            raise AppException("查询期间个人知识库状态发生变化，请重新查询", status_code=409)
    return results, diagnostics, True


async def read_personal_document(file_id: UUID, user, page: int, page_size: int, *, source_hash_snapshot=None, chunk_no=None):
    """按页或精确分块读取本人个人知识库文档的受控脱敏文本。"""
    if not _has_personal_access(user):
        raise AppException("个人知识库文档不存在或无权访问", status_code=404)
    async with get_session_context() as session:
        connection_id, cutoff_at = await active_connection_scope(session, user.org_id)
        if connection_id is None:
            raise AppException("个人知识库文档不存在或无权访问", status_code=404)
        records = await repo.readable_personal_files(
            session, user.user_id, user.org_id, [file_id], connection_id=connection_id, cutoff_at=cutoff_at,
        )
        if not records:
            raise AppException("个人知识库文档不存在或无权访问", status_code=404)
        row = records[0]
        links = await repo.online_documents_by_files(session, user.user_id, [row.id])
        engine, base_no = await _existing_engine_base(session, user)
    if engine is None or base_no is None:
        raise AppException("个人知识库文档尚未同步完成，请稍后重试", status_code=409)
    remote_docs = await engine.documents(base_no)
    matched = _match_remote_documents([row], links, remote_docs)
    if not matched:
        raise AppException("个人知识库文档尚未同步完成，请稍后重试", status_code=409)
    _, remote = matched[0]
    document_no = remote.get("id")
    if not document_no or remote.get("parse_status") != "completed" or remote.get("enable_status") != "enabled":
        raise AppException("个人知识库文档正在解析或暂不可用，请稍后重试", status_code=409)
    snapshot = source_snapshot(remote)
    if source_hash_snapshot is not None and source_hash_snapshot != snapshot:
        raise AppException("个人知识库文档已更新，请重新读取", status_code=409)
    if chunk_no is not None:
        chunks = [await engine.read_chunk(document_no, base_no, snapshot, chunk_no)]
        total, page, page_size = 1, 1, 1
    else:
        chunks, total = await engine.read(document_no, base_no, snapshot, page, page_size)
    async with get_session_context() as session:
        fresh_connection_id, fresh_cutoff = await active_connection_scope(session, user.org_id)
        if not await repo.owns_file(session, user.user_id, file_id, connection_id=fresh_connection_id, cutoff_at=fresh_cutoff):
            raise AppException("读取期间个人知识库状态发生变化，请重试", status_code=409)
    return {
        "scope": "personal",
        "document_id": str(file_id),
        "document_name": service.protected_text(row.original_file_name, 256),
        "source_hash_snapshot": snapshot,
        "page": page,
        "page_size": page_size,
        "total_chunks": total,
        "chunks": [{
            "chunk_no": service.external_chunk_no(item.get("id")),
            "chunk_index": service.chunk_index(item.get("chunk_index")),
            "content": service.protected_text(item.get("content")),
            "truncated": len(str(item.get("content", ""))) > 2000,
        } for item in chunks],
    }
