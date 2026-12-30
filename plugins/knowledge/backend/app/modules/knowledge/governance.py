"""知识正文由 ERP 管理；编辑、审核与引擎发布相互分离。"""

import base64
import binascii
import hashlib
import logging
from uuid import UUID

from app.core.exceptions import AppException
from app.framework.db.models import utc_now
from app.framework.db.session import get_session_context
from app.framework.harness_context import is_model_request
from app.integrations.knowledge.weknora import MAX_MANUAL_CONTENT_CHARS
from app.modules.file.models import FileAttachment
from app.modules.file.service import COURSEWARE_MAX_BYTES, DOCUMENT_MAX_BYTES, DOCUMENT_TYPES, IMAGE_TYPES, file_item
from app.modules.workflow.runtime.service import workflow_runtime_service

from . import business_repository, folders, repository as repo, service as access
from .position_repository import requires_review
from .models import AiKnowledgeConnection, KbDocument, KbDocumentVersion, KbKnowledgeBase
from .schemas import DocumentEdit, FileDocumentCreate, FileDocumentRevision, VersionSubmit
from .version_content import digest, version_hash
from .contribution import require_content_access, require_draft_owner

REVIEW = "knowledge:review"
PUBLISH = "knowledge:publish"
BUSINESS_TYPE = "kb_document_version"
BUSINESS_UPLOAD_SCENE = "knowledge_business_attachment"
OPEN_STATES = {"draft", "review", "approved"}
logger = logging.getLogger(__name__)
access.register_file_scene(BUSINESS_UPLOAD_SCENE, kinds={"document", "image", "video"}, max_bytes=COURSEWARE_MAX_BYTES)


def publication_guard(document, base, connection):
    return digest([document.id, document.updated_at, document.source_hash_snapshot, base.id, base.updated_at,
                   base.weknora_base_no, connection.id, connection.updated_at, connection.credential_binding_id,
                   connection.base_url, connection.weknora_tenant_no])


def validate_frozen(row, expected=None):
    if version_hash(row) != row.content_hash_snapshot or (expected is not None and expected != row.content_hash_snapshot):
        raise AppException("版本内容已变化，请刷新后重试", status_code=409)


def edit_token(document, latest):
    if latest and (latest.status_code == "generated" or getattr(latest, "is_business_generated", False)):
        return None
    if latest and (latest.source_kind_key != "manual" or latest.status_code in {"review", "approved"}):
        return None
    if latest and (latest.status_code == "draft" or not document.source_hash_snapshot):
        return latest.content_hash_snapshot
    return document.source_hash_snapshot or None


async def version_context(session, version_id, user, permission):
    await repo.require_version_schema(session)
    row = await access.get(session, KbDocumentVersion, version_id, user, permission)
    document = await access.get(session, KbDocument, row.document_id, user, permission, for_update=True)
    row = await repo.lock_version(session, row.id)
    if row is None or row.org_id != document.org_id:
        raise AppException("版本与文档归属不一致", status_code=409)
    base = await access.get(session, KbKnowledgeBase, document.knowledge_base_id, user, permission)
    connection = await access.get(session, AiKnowledgeConnection, base.connection_id, user, permission)
    if base.org_id != document.org_id or connection.org_id != base.org_id:
        raise AppException("文档与引擎连接归属不一致", status_code=409)
    return row, document, base, connection


async def create_document(
    base_id, payload, user, *, from_file=False, folder_id=None, submit_on_upload=False,
    prefetched_content: bytes | None = None,
):
    permission = access.contribution_permission(user)
    async with get_session_context() as session:
        await repo.require_version_schema(session)
        base = await access.get(session, KbKnowledgeBase, base_id, user, permission, for_update=True)
        if folder_id is not None:
            rows = await repo.document_folders(session, base.id, base.org_id)
            folders.folder_path({row.id: row for row in rows}, folder_id)
        result, content_hash = await save_new_document(
            session, base, payload, user, from_file=from_file, folder_id=folder_id,
            prefetched_content=prefetched_content,
        )
        await session.commit()
    if submit_on_upload:
        submitted = await submit_uploaded_file(result["latest_version_id"], content_hash, user, payload.starter_choices)
        result.update(version_status_code=submitted["status_code"],
                      publish_status_code=submitted.get("publish_status_code"),
                      submission_error=submitted.get("submission_error"))
    return result


async def _reject_duplicate_file_in_base(session, base_id, file_hash, user, *, current_document=None):
    """同知识库内禁止上传与已发布或待处理版本内容完全相同的重复原件；无权查看的文档不泄露名称。"""
    if not file_hash:
        return
    existing = await repo.find_active_file_by_hash(session, base_id, file_hash)
    if existing is None:
        return
    dup_doc, dup_version = existing
    if current_document is not None and dup_doc.id == current_document.id:
        raise AppException(f"上传的文件与当前版本「{current_document.document_name}」内容完全相同，无需重复更新", status_code=409)
    visible = dup_version.created_by == user.user_id or await repo.human_can_read(session, dup_doc.id, user)
    if visible:
        raise AppException(f"该知识库中已存在内容完全相同的文件「{dup_doc.document_name}」，无需重复上传", status_code=409)
    raise AppException("该知识库中已存在内容完全相同的文件，无需重复上传", status_code=409)


async def save_new_document(
    session, base, payload, user, *, from_file, folder_id=None, prefetched_content: bytes | None = None,
):
    file = content = file_hash = None
    if from_file:
        ingest_kwargs = {"prefetched_content": prefetched_content} if prefetched_content is not None else {}
        file, content = await access.file_service.read_pending_for_ingest(
            session, payload.file_id, user=user, org_id=base.org_id, scene_code=access.UPLOAD_SCENE, **ingest_kwargs,
        )
        file_hash = hashlib.sha256(content).hexdigest()
        await _reject_duplicate_file_in_base(session, base.id, file_hash, user)
    document, row = await persist_new_document(session, base, user,
        name=file.original_file_name if file else payload.document_name,
        content=None if file else payload.content, file_id=file.id if file else None,
        file_hash=file_hash,
        change_reason=payload.change_reason, folder_id=folder_id)
    return {**access.public_row(document), "latest_version_id": str(row.id), "document_type": row.source_kind_key,
            "can_edit": row.source_kind_key == "manual", "version_status_code": "draft"}, row.content_hash_snapshot


async def persist_new_document(session, base, user, *, name, content, file_id, file_hash, change_reason,
                               folder_id=None, business_generated=False, source_id=None):
    document = await repo.save(session, KbDocument, {"org_id": base.org_id, "knowledge_base_id": base.id,
                               "folder_id": folder_id, "document_name": name,
                               "source_hash_snapshot": "", "is_active": False, "is_model_safe": False, "is_managed_markdown": file_id is None}, user)
    row = KbDocumentVersion(org_id=base.org_id, document_id=document.id, version_no=1,
                            source_kind_key="file" if file_id else "manual", document_name=name,
                            content=content, file_id=file_id, file_hash_snapshot=file_hash,
                            is_business_generated=business_generated,
                            business_generated_at=utc_now() if business_generated else None,
                            content_hash_snapshot="", change_reason=change_reason)
    row.content_hash_snapshot = version_hash(row)
    row = await repo.save(session, KbDocumentVersion, row.model_dump(), user)
    if file_id:
        scene_code = BUSINESS_UPLOAD_SCENE if business_generated else access.UPLOAD_SCENE
        await access.file_service.bind(session, [file_id], user=user, org_id=base.org_id, scene_code=scene_code,
                                       business_type_code=BUSINESS_TYPE, business_id=row.id,
                                       business_sub_id=source_id)
    return document, row


async def upload_document(base_id, payload, user, *, folder_id=None, submit_on_upload=False):
    permission = access.contribution_permission(user)
    async with get_session_context() as session:
        await repo.require_version_schema(session)
        base = await access.get(session, KbKnowledgeBase, base_id, user, permission)
        if base.org_id != user.org_id:
            raise AppException("只能向当前组织的知识库上传文件", status_code=403)
    allowed_types = access.DOCUMENT_UPLOAD_SCENE.content_types() if submit_on_upload else DOCUMENT_TYPES | IMAGE_TYPES
    extension = allowed_types.get(payload.content_type)
    suffixes = (".jpg", ".jpeg") if extension == "jpg" else (f".{extension}",)
    if extension is None or not payload.file_name.lower().endswith(suffixes):
        raise AppException("不支持的附件类型或文件扩展名", status_code=422)
    try:
        content = base64.b64decode(payload.content_base64, validate=True)
    except (binascii.Error, ValueError):
        raise AppException("附件编码无效", status_code=422) from None
    if not content or len(content) > DOCUMENT_MAX_BYTES:
        raise AppException("附件不能为空或超过 20 MiB", status_code=413)
    # 上传后仍走现有原件校验、绑定和草稿事务。未绑定文件由文件中心清理。
    uploaded = await access.file_service.upload_bytes(
        scene_code=access.UPLOAD_SCENE, file_name=payload.file_name, content_type=payload.content_type,
        content=content, user=user,
    )
    return await create_document(base_id, FileDocumentCreate(file_id=UUID(uploaded["id"])), user,
                                 from_file=True, folder_id=folder_id, submit_on_upload=submit_on_upload,
                                 prefetched_content=content)


async def upload_document_from_file(base_id, uploaded_file_id, expected_sha256, user):
    """绑定客户端已直传对象存储的待使用附件并核验内容 SHA-256，创建待送审的 ERP 文件草稿。"""
    permission = access.contribution_permission(user)
    async with get_session_context() as session:
        await repo.require_version_schema(session)
        base = await access.get(session, KbKnowledgeBase, base_id, user, permission)
        if base.org_id != user.org_id:
            raise AppException("只能向当前组织的知识库上传文件", status_code=403)
        file, content = await access.file_service.read_pending_for_ingest(
            session, uploaded_file_id, user=user, org_id=base.org_id, scene_code=access.UPLOAD_SCENE,
        )
    allowed_types = DOCUMENT_TYPES | IMAGE_TYPES
    extension = allowed_types.get(file.content_type)
    suffixes = (".jpg", ".jpeg") if extension == "jpg" else (f".{extension}",)
    if extension is None or not file.original_file_name.lower().endswith(suffixes):
        raise AppException("不支持的附件类型或文件扩展名", status_code=422)
    if not content or len(content) > DOCUMENT_MAX_BYTES:
        raise AppException("附件不能为空或超过 20 MiB", status_code=413)
    if hashlib.sha256(content).hexdigest() != expected_sha256:
        raise AppException("附件内容与确认结果不一致，请重新核对并上传", status_code=409)
    return await create_document(
        base_id, FileDocumentCreate(file_id=uploaded_file_id), user,
        from_file=True, submit_on_upload=False, prefetched_content=content,
    )


async def contribute_uploaded_file(base_id, uploaded_file_id, user, *, folder_id=None, submit_on_upload=True):
    """绑定客户端已直传对象存储的待使用附件并提交共享知识文档。"""
    permission = access.contribution_permission(user)
    async with get_session_context() as session:
        await repo.require_version_schema(session)
        base = await access.get(session, KbKnowledgeBase, base_id, user, permission)
        if base.org_id != user.org_id:
            raise AppException("只能向当前组织的知识库上传文件", status_code=403)
    return await create_document(
        base_id, FileDocumentCreate(file_id=uploaded_file_id), user,
        from_file=True, folder_id=folder_id, submit_on_upload=submit_on_upload,
    )


def _decode_upload_bytes(payload, *, submit_on_upload=True):
    allowed_types = access.DOCUMENT_UPLOAD_SCENE.content_types() if submit_on_upload else DOCUMENT_TYPES | IMAGE_TYPES
    extension = allowed_types.get(payload.content_type)
    suffixes = (".jpg", ".jpeg") if extension == "jpg" else (f".{extension}",)
    if extension is None or not payload.file_name.lower().endswith(suffixes):
        raise AppException("不支持的附件类型或文件扩展名", status_code=422)
    try:
        content = base64.b64decode(payload.content_base64, validate=True)
    except (binascii.Error, ValueError):
        raise AppException("附件编码无效", status_code=422) from None
    if not content or len(content) > DOCUMENT_MAX_BYTES:
        raise AppException("附件不能为空或超过 20 MiB", status_code=413)
    return content


def _open_version_conflict_reason(latest, user_id, *, is_manual: bool = False) -> str:
    """按待处理版本的真实状态返回可操作提示，避免免审自动发布被误报为审核流程。"""
    publish_status = getattr(latest, "publish_status_code", None) or "idle"
    status_code = latest.status_code
    if latest.created_by != user_id:
        if status_code == "approved" and publish_status in {"queued", "creating", "indexing"}:
            return "已有其他人员提交的版本正在自动发布中，请稍后刷新状态"
        if status_code == "approved" and publish_status in {"failed", "uncertain"}:
            return "已有其他人员的待发布版本发布失败或待核对，请先处理原版本"
        if status_code == "review":
            return "已有其他人员正在审核中的版本，请等待审核完成或撤回"
        return "已有其他人员的未提交草稿，请先完成或撤回原版本"
    if status_code == "approved":
        if publish_status in {"queued", "creating", "indexing"}:
            return "上一版本正在自动发布中，请稍后刷新状态"
        if publish_status in {"failed", "uncertain"}:
            return "上一版本发布失败或待核对，请在知识库“版本与发布”中重试或撤销"
        return "上一版本已批准待发布，请等待发布完成"
    if status_code == "review":
        return "上一版本正在审核中，请等待审核完成或撤回"
    if is_manual:
        return "已有未提交的草稿版本，请先在知识库中提交或撤销草稿"
    return "已有未提交的草稿版本，请先在知识库中提交或撤销草稿"


def _version_content_sha256(latest) -> str | None:
    """返回最新有效版本的内容 SHA-256，供客户端判断本地文件是否有实质变更。"""
    if latest is None or getattr(latest, "status_code", None) == "rejected":
        return None
    source_kind = getattr(latest, "source_kind_key", None)
    if source_kind == "file":
        value = getattr(latest, "file_hash_snapshot", None)
        return value if isinstance(value, str) and value else None
    if source_kind == "manual":
        content = getattr(latest, "content", None)
        if isinstance(content, str):
            return hashlib.sha256(content.encode("utf-8")).hexdigest()
    return None


def document_replace_status(doc, latest, user_id, *, allowed_extensions=None, check_filename_ext: bool = False):
    """计算共享文档是否允许上传覆盖新版本，供同名预检与共享列表共用。"""
    doc_type = latest.source_kind_key if latest else ("manual" if doc.is_managed_markdown else "file")
    conflict_reason = None
    can_revise = True
    token = ""
    file_ext = doc.document_name.rsplit(".", 1)[-1].lower() if "." in doc.document_name else ""
    normalized_ext = "jpg" if file_ext == "jpeg" else file_ext
    if getattr(doc, "owner_key", None) or (latest and getattr(latest, "is_business_generated", False)):
        can_revise = False
        conflict_reason = "业务生成文档不支持替换原件"
    elif doc_type not in {"file", "manual"}:
        can_revise = False
        conflict_reason = "该来源不支持上传覆盖"
    elif latest and latest.status_code in OPEN_STATES and latest.created_by != user_id:
        can_revise = False
        conflict_reason = _open_version_conflict_reason(latest, user_id, is_manual=doc_type == "manual")
    elif doc_type == "file" and latest and latest.status_code in OPEN_STATES:
        can_revise = False
        conflict_reason = _open_version_conflict_reason(latest, user_id)
    elif doc_type == "manual" and latest and latest.status_code in {"review", "approved"}:
        can_revise = False
        conflict_reason = _open_version_conflict_reason(latest, user_id, is_manual=True)
    elif check_filename_ext and doc_type == "manual" and file_ext != "md":
        can_revise = False
        conflict_reason = "已有同名在线 Markdown 文档，无法用附件直接覆盖"
    elif check_filename_ext and doc_type == "file" and allowed_extensions is not None and normalized_ext not in allowed_extensions:
        can_revise = False
        conflict_reason = "不支持的文件类型"
    else:
        token = (edit_token(doc, latest) or "") if doc_type == "manual" else (doc.source_hash_snapshot or "")
        if doc_type == "manual" and not token:
            can_revise = False
            conflict_reason = "当前文档缺少有效编辑基线，请先刷新"
    return {
        "document_type": doc_type,
        "can_revise": can_revise,
        "conflict_reason": conflict_reason,
        "base_source_hash_snapshot": token,
    }


async def match_documents(base_id, file_names, user):
    """按文件名预检目标知识库中可见的同名文档，返回可覆盖更新或冲突原因。"""
    permission = access.contribution_permission(user)
    normalized = [name.strip() for name in file_names if name and name.strip()]
    unique_names = list(dict.fromkeys(normalized))
    async with get_session_context() as session:
        await repo.require_version_schema(session)
        base = await access.get(session, KbKnowledgeBase, base_id, user, permission)
        if base.org_id != user.org_id or not base.is_active:
            raise AppException("只能向当前组织已启用的知识库上传文件", status_code=403)
        if not unique_names:
            return {"base_id": str(base.id), "knowledge_base_name": base.knowledge_base_name, "items": []}
        docs = await repo.matching_documents_by_names(session, user, base.id, unique_names)
        latest_by_doc = await repo.latest_versions_for_documents(session, [doc.id for doc in docs])
        folder_rows = await repo.document_folders(session, base.id, base.org_id)
        folders_by_id = {row.id: row for row in folder_rows}
        allowed_extensions = set(access.DOCUMENT_UPLOAD_SCENE.content_types().values())
        by_name: dict[str, list[dict]] = {name: [] for name in unique_names}
        for doc in docs:
            latest = latest_by_doc.get(doc.id)
            own_new = not doc.weknora_knowledge_no and latest is not None and latest.created_by == user.user_id
            if not own_new and not await repo.human_can_read(session, doc.id, user):
                continue
            current_version_no = latest.version_no if latest else (1 if doc.weknora_knowledge_no else 0)
            folder_label = folders.folder_path(folders_by_id, doc.folder_id) if doc.folder_id and doc.folder_id in folders_by_id else ""
            replace = document_replace_status(
                doc, latest, user.user_id, allowed_extensions=allowed_extensions, check_filename_ext=True,
            )
            by_name.setdefault(doc.document_name, []).append({
                "document_id": str(doc.id),
                "document_name": doc.document_name,
                "folder_id": str(doc.folder_id) if doc.folder_id else None,
                "folder_path": folder_label,
                "document_type": replace["document_type"],
                "current_version_no": current_version_no,
                "version_status_code": latest.status_code if latest else ("published" if doc.weknora_knowledge_no else "draft"),
                "publish_status_code": (
                    (getattr(latest, "publish_status_code", None) or "idle")
                    if latest else ("complete" if doc.weknora_knowledge_no else "idle")
                ),
                "base_source_hash_snapshot": replace["base_source_hash_snapshot"],
                "latest_content_sha256": _version_content_sha256(latest),
                "can_revise": replace["can_revise"],
                "conflict_reason": replace["conflict_reason"],
            })
        return {
            "base_id": str(base.id),
            "knowledge_base_name": base.knowledge_base_name,
            "items": [{"file_name": name, "matches": by_name.get(name, [])} for name in normalized],
        }


async def upload_document_revision(base_id, document_id, payload, user, *, submit_on_upload=True):
    """为已有知识文档上传替代原件（或 Markdown 修订）并按库规则提交。"""
    permission = access.contribution_permission(user)
    async with get_session_context() as session:
        await repo.require_version_schema(session)
        base = await access.get(session, KbKnowledgeBase, base_id, user, permission)
        if base.org_id != user.org_id or not base.is_active:
            raise AppException("只能向当前组织已启用的知识库上传文件", status_code=403)
        document = await access.get(session, KbDocument, document_id, user, permission)
        if document.knowledge_base_id != base.id or document.org_id != base.org_id:
            raise AppException("目标文档不属于所选知识库", status_code=409)
        versions = await repo.version_history(session, [document.id], limit=1)
        latest = versions[0] if versions else None
        doc_type = latest.source_kind_key if latest else ("manual" if document.is_managed_markdown else "file")
    content = _decode_upload_bytes(payload, submit_on_upload=submit_on_upload)
    change_reason = payload.change_reason or "共享协作会话交付更新"
    if doc_type == "manual":
        if not payload.file_name.lower().endswith(".md"):
            raise AppException("在线 Markdown 文档只能通过 Markdown 文件更新", status_code=422)
        if not payload.base_source_hash_snapshot:
            raise AppException("缺少有效的编辑基线，请刷新后重试", status_code=409)
        try:
            text = content.decode("utf-8")
        except UnicodeDecodeError:
            raise AppException("Markdown 文件必须是 UTF-8 编码", status_code=422) from None
        draft = await save_draft(document_id, DocumentEdit(
            document_name=payload.file_name,
            content=text,
            source_hash_snapshot=payload.base_source_hash_snapshot,
            change_reason=change_reason,
        ), user)
        if submit_on_upload:
            async with get_session_context() as session:
                latest_rows = await repo.version_history(session, [document_id], limit=1)
                draft_hash = latest_rows[0].content_hash_snapshot if latest_rows else ""
            submitted = await submit_uploaded_file(draft["version_id"], draft_hash, user)
            return {
                "id": str(document_id),
                "document_name": payload.file_name,
                "latest_version_id": draft["version_id"],
                "version_no": draft["version_no"],
                "version_status_code": submitted["status_code"],
                "publish_status_code": submitted.get("publish_status_code"),
                "submission_error": submitted.get("submission_error"),
            }
        return {
            "id": str(document_id),
            "document_name": payload.file_name,
            "latest_version_id": draft["version_id"],
            "version_no": draft["version_no"],
            "version_status_code": draft["status_code"],
        }
    uploaded = await access.file_service.upload_bytes(
        scene_code=access.UPLOAD_SCENE, file_name=payload.file_name, content_type=payload.content_type,
        content=content, user=user,
    )
    revision = await save_file_revision(
        document_id,
        FileDocumentRevision(
            file_id=UUID(uploaded["id"]),
            base_source_hash_snapshot=payload.base_source_hash_snapshot,
            change_reason=change_reason,
        ),
        user,
        submit_on_upload=submit_on_upload,
        prefetched_content=content,
    )
    return {
        "id": str(document_id),
        "document_name": payload.file_name,
        "latest_version_id": revision.get("version_id"),
        "version_status_code": revision.get("status_code"),
        "publish_status_code": revision.get("publish_status_code"),
        "submission_error": revision.get("submission_error"),
    }


async def revise_document_from_file(
    base_id, document_id, uploaded_file_id, user, *,
    base_source_hash_snapshot="", change_reason="", submit_on_upload=True,
):
    """绑定客户端已直传对象存储的替代原件（或 Markdown 修订）并按库规则提交。"""
    permission = access.contribution_permission(user)
    async with get_session_context() as session:
        await repo.require_version_schema(session)
        base = await access.get(session, KbKnowledgeBase, base_id, user, permission)
        if base.org_id != user.org_id or not base.is_active:
            raise AppException("只能向当前组织已启用的知识库上传文件", status_code=403)
        document = await access.get(session, KbDocument, document_id, user, permission)
        if document.knowledge_base_id != base.id or document.org_id != base.org_id:
            raise AppException("目标文档不属于所选知识库", status_code=409)
        versions = await repo.version_history(session, [document.id], limit=1)
        latest = versions[0] if versions else None
        doc_type = latest.source_kind_key if latest else ("manual" if document.is_managed_markdown else "file")
        pending = await session.get(FileAttachment, uploaded_file_id)
        pending_name = pending.original_file_name if pending is not None else document.document_name
    reason = change_reason or "共享协作会话交付更新"
    if doc_type == "manual":
        async with get_session_context() as session:
            pending_row, content = await access.file_service.read_pending_for_ingest(
                session, uploaded_file_id, user=user, org_id=base.org_id, scene_code=access.UPLOAD_SCENE,
            )
        file_name = pending_row.original_file_name
        if not file_name.lower().endswith(".md"):
            raise AppException("在线 Markdown 文档只能通过 Markdown 文件更新", status_code=422)
        if not base_source_hash_snapshot:
            raise AppException("缺少有效的编辑基线，请刷新后重试", status_code=409)
        try:
            text = content.decode("utf-8")
        except UnicodeDecodeError:
            raise AppException("Markdown 文件必须是 UTF-8 编码", status_code=422) from None
        draft = await save_draft(document_id, DocumentEdit(
            document_name=file_name,
            content=text,
            source_hash_snapshot=base_source_hash_snapshot,
            change_reason=reason,
        ), user)
        try:
            await access.file_service.discard(uploaded_file_id, user)
        except Exception:
            logger.warning("清理在线文档修订临时附件失败 (%s)", uploaded_file_id)
        if submit_on_upload:
            async with get_session_context() as session:
                latest_rows = await repo.version_history(session, [document_id], limit=1)
                draft_hash = latest_rows[0].content_hash_snapshot if latest_rows else ""
            submitted = await submit_uploaded_file(draft["version_id"], draft_hash, user)
            return {
                "id": str(document_id),
                "document_name": file_name,
                "latest_version_id": draft["version_id"],
                "version_no": draft["version_no"],
                "version_status_code": submitted["status_code"],
                "publish_status_code": submitted.get("publish_status_code"),
                "submission_error": submitted.get("submission_error"),
            }
        return {
            "id": str(document_id),
            "document_name": file_name,
            "latest_version_id": draft["version_id"],
            "version_no": draft["version_no"],
            "version_status_code": draft["status_code"],
        }
    revision = await save_file_revision(
        document_id,
        FileDocumentRevision(
            file_id=uploaded_file_id,
            base_source_hash_snapshot=base_source_hash_snapshot,
            change_reason=reason,
        ),
        user,
        submit_on_upload=submit_on_upload,
    )
    return {
        "id": str(document_id),
        "document_name": pending_name,
        "latest_version_id": revision.get("version_id"),
        "version_status_code": revision.get("status_code"),
        "publish_status_code": revision.get("publish_status_code"),
        "submission_error": revision.get("submission_error"),
    }


async def _copy_business_attachment(user, *, file_id, org_id, source_scene, source_type, source_id):
    async with get_session_context() as session:
        original, content = await access.file_service.read_bound_for_ingest(session, file_id,
            org_id=org_id, scene_code=source_scene, business_type_code=source_type, business_id=source_id)
    # 复制原件到知识库附件场景，两个业务各自管理文件生命周期。
    uploaded = await access.file_service.upload_bytes(scene_code=BUSINESS_UPLOAD_SCENE, user=user,
        file_name=original.original_file_name, content_type=original.content_type, content=content)
    return original.original_file_name, UUID(uploaded["id"]), hashlib.sha256(content).hexdigest()


async def upload_review_requirements(base_id, user, *, source_id=None, source_org_id=None):
    async with get_session_context() as session:
        base = await access.get(session, KbKnowledgeBase, base_id, user, access.contribution_permission(user))
        if source_org_id is not None and (base.org_id != source_org_id or not base.is_active):
            raise AppException("请选择同组织已启用的知识库", 422)
        existing = await business_repository.find_archived_attachment(session, base.id, source_id) if source_id else None
        if existing and existing[1].status_code != "draft":
            return None
        document = existing[0] if existing else None
        if not await requires_review(session, document, base):
            return None
        org_id, definition_id = base.org_id, base.review_definition_id
    return await workflow_runtime_service.start_requirements(
        business_type_code=BUSINESS_TYPE, org_id=org_id, definition_id=definition_id,
    )


async def archive_and_submit_attachment(user, *, base_id, org_id, source_scene, source_type,
                                        source_id, file_id, name, starter_choices=None):
    """复制已完成源业务鉴权的附件，并按目标库的规则提交发布或审核。"""
    if is_model_request():
        raise AppException("添加业务附件到知识库仅支持人工操作", 403)
    permission = access.contribution_permission(user)
    if org_id != user.org_id:
        raise AppException("只能添加到当前组织的知识库", 403)
    async with get_session_context() as session:
        await repo.require_version_schema(session)
        base = await access.get(session, KbKnowledgeBase, base_id, user, permission)
        if base.org_id != org_id or not base.is_active:
            raise AppException("请选择同组织已启用的知识库", 422)
        existing = await business_repository.find_archived_attachment(session, base.id, source_id)
    if existing:
        _, version = existing
    else:
        _, copied_id, file_hash = await _copy_business_attachment(user, file_id=file_id, org_id=org_id,
            source_scene=source_scene, source_type=source_type, source_id=source_id)
        async with get_session_context() as session, session.begin():
            base = await access.get(session, KbKnowledgeBase, base_id, user, permission, for_update=True)
            if base.org_id != org_id or not base.is_active:
                raise AppException("知识库所属组织已变化或已停用", 409)
            existing = await business_repository.find_archived_attachment(session, base.id, source_id)
            if existing:
                _, version = existing
            else:
                _, version = await persist_new_document(session, base, user, name=name, content=None, file_id=copied_id,
                    file_hash=file_hash, change_reason="从业务附件添加", business_generated=True, source_id=source_id)
    # 原件事务提交后再调用正式提交流程，失败时可以重试已有版本。
    if version.status_code == "draft":
        submitted = await submit_uploaded_file(str(version.id), version.content_hash_snapshot, user, starter_choices)
        return {"already_exists": existing is not None, **submitted}
    return {"already_exists": True, "status_code": version.status_code, "publish_status_code": version.publish_status_code}


def _file_identity(file):
    return (file.original_file_name, file.content_md5, file.file_size) if file else None


async def owner_attachment_statuses(session, owner_key, sources):
    """调用方已确认业务对象可见，仅返回绑定库中当前原件的同步状态。"""
    if not await repo.version_schema_ready(session):
        return {}
    owner_org_ids = {(owner_id, org_id) for _, owner_id, org_id, _ in sources}
    records = await business_repository.owner_attachment_versions(session, owner_key, owner_org_ids,
        [source_id for source_id, _, _, _ in sources])
    bound = {(owner_id, org_id) for owner_id, org_id, *_ in records}
    archived = {(owner_id, org_id, source_id): (status, publish_status, (name, md5, size), version_id)
                for owner_id, org_id, source_id, status, publish_status, name, md5, size, version_id in records if source_id}
    result = {}
    for source_id, owner_id, org_id, file in sources:
        if (owner_id, org_id) not in bound:
            continue
        status, publish_status, identity, version_id = archived.get((owner_id, org_id, source_id), (None, None, None, None))
        if not status or identity != _file_identity(file):
            result[source_id] = ("unsynced", None)
        elif status == "published":
            result[source_id] = ("synced", None)
        elif status == "rejected":
            result[source_id] = ("rejected", version_id)
        elif publish_status in {"failed", "uncertain"}:
            result[source_id] = (publish_status, version_id)
        else:
            result[source_id] = (status if status in {"draft", "review"} else "syncing", None)
    return result


async def _sync_owner_attachment(user, *, owner_key, owner_entity_id, base_id, org_id,
                                 source_scene, source_type, source_id, file_id, folder_parts):
    path = "/".join(folder_parts)
    if path and tuple(folders.path_parts(path)) != folder_parts:
        raise AppException("业务附件目录名称无效，无法同步知识库", 422)

    async with get_session_context() as session:
        existing = await business_repository.find_archived_attachment(session, base_id, source_id)
        original = await session.get(FileAttachment, file_id)
        if original is None:
            raise AppException("业务原件已变更，请重新同步", 409)
        copied = await session.get(FileAttachment, existing[1].file_id) if existing else None
        needs_copy = _file_identity(original) != _file_identity(copied)
    if needs_copy:
        name, copied_id, file_hash = await _copy_business_attachment(user, file_id=file_id, org_id=org_id,
            source_scene=source_scene, source_type=source_type, source_id=source_id)

    async with get_session_context() as session, session.begin():
        base = await repo.owner_base(session, owner_key, owner_entity_id, for_update=True)
        if base is None or base.id != base_id or base.org_id != org_id or not base.is_active:
            raise AppException("知识库绑定已变化或已停用", 409)
        existing = await business_repository.find_archived_attachment(session, base_id, source_id, lock=True)
        original = await session.get(FileAttachment, file_id)
        if original is None:
            raise AppException("业务原件已变更，请重新同步", 409)
        copied = await session.get(FileAttachment, existing[1].file_id) if existing else None
        changed = _file_identity(original) != _file_identity(copied)
        if changed and not needs_copy:
            raise AppException("知识库原件已变化，请重新同步", 409)
        folder_id = (await folders.ensure_paths(session, base, None, {path: folder_parts}, user))[path] if path else None
        _, connection = await business_repository.archive_target(session, org_id, base_id)
        if not existing:
            document, version = await persist_new_document(session, base, user, name=name, content=None,
                file_id=copied_id, file_hash=file_hash, change_reason="业务附件同步", folder_id=folder_id,
                business_generated=True, source_id=source_id)
        else:
            document, version = existing
            if changed:
                if version.status_code == "draft":
                    version.status_code, version.review_comment = "rejected", "业务原件已覆盖，旧草稿已撤销"
                    await repo.save(session, KbDocumentVersion, {}, user, version)
                if await business_repository.has_open_version(session, document.id):
                    raise AppException("知识库已有待处理版本，请处理后重新同步", 409)
                if document.folder_id != folder_id:
                    await repo.save(session, KbDocument, {"folder_id": folder_id}, user, document)
                version = KbDocumentVersion(org_id=org_id, document_id=document.id,
                    version_no=await business_repository.maximum_version(session, document.id) + 1,
                    source_kind_key="file", document_name=name, file_id=copied_id, file_hash_snapshot=file_hash,
                    base_source_hash_snapshot=document.source_hash_snapshot, content_hash_snapshot="",
                    change_reason="业务原件覆盖", is_business_generated=True, business_generated_at=utc_now())
                version.content_hash_snapshot = version_hash(version)
                version = await repo.save(session, KbDocumentVersion, version.model_dump(), user)
                await access.file_service.bind(session, [copied_id], user=user, org_id=org_id,
                    scene_code=BUSINESS_UPLOAD_SCENE, business_type_code=BUSINESS_TYPE,
                    business_id=version.id, business_sub_id=source_id)
            elif document.folder_id != folder_id:
                await folders.move_rows(session, base, [document], folder_id, path, user, connection=connection)

        if version.status_code != "draft":
            return 0, None
        try:
            async with session.begin_nested():
                if connection is None:
                    raise AppException("知识库连接不可用", 409)
                await submit_draft(session, version, document, base, connection, user)
        except AppException as error:
            logger.info("Knowledge attachment publication deferred (%s): %s", file_id, error.status_code)
            return 1, error.message
        return 1, None


async def archive_owner_attachments(user, *, owner_key, owner_entity_id, org_id,
                                    source_scene, source_type, source_id, file_ids,
                                    single_file_source=False, deduplicate_files=False, publish_on_save=False,
                                    folder_parts=None):
    """调用方已完成业务鉴权；提供目录时同步单文件来源的目录及最新原件。"""
    if "knowledge" not in user.enabled_plugin_keys or is_model_request():
        return None
    async with get_session_context() as session:
        base = await repo.owner_base(session, owner_key, owner_entity_id)
        if base is None or base.org_id != org_id or not base.is_active:
            return None
        base_id = base.id
        await repo.require_version_schema(session)

    result = {"archived": 0, "drafts": 0, "failed": 0}
    for file_id in file_ids:
        tracked_source_id = source_id if single_file_source else file_id if deduplicate_files else None
        try:
            if folder_parts is not None:
                archived, draft_reason = await _sync_owner_attachment(user, owner_key=owner_key, owner_entity_id=owner_entity_id,
                    base_id=base_id, org_id=org_id, source_scene=source_scene, source_type=source_type,
                    source_id=source_id, file_id=file_id, folder_parts=folder_parts)
                result["archived"] += archived
                if draft_reason is not None:
                    result["drafts"] += 1
                    result.setdefault("draft_reasons", []).append(draft_reason)
                continue
            async with get_session_context() as session:
                existing = tracked_source_id and await business_repository.find_archived_attachment(session, base_id, tracked_source_id)
                if existing and not publish_on_save:
                    continue
            if not existing:
                name, copied_id, file_hash = await _copy_business_attachment(user, file_id=file_id, org_id=org_id,
                    source_scene=source_scene, source_type=source_type, source_id=source_id)
            draft = False
            async with get_session_context() as session, session.begin():
                base = await repo.owner_base(session, owner_key, owner_entity_id, for_update=True)
                if base is None or base.id != base_id or base.org_id != org_id or not base.is_active:
                    raise AppException("知识库绑定已变化或已停用", 409)
                # 补同步与首次归档可能重叠，落库前再次按业务来源去重。
                archived = tracked_source_id and await business_repository.find_archived_attachment(
                    session, base_id, tracked_source_id, lock=publish_on_save)
                if archived:
                    if not publish_on_save:
                        continue
                    document, version = archived
                elif existing:
                    raise AppException("知识库附件已移除，请重新保存作业以同步", 409)
                else:
                    document, version = await persist_new_document(session, base, user,
                        name=name, content=None, file_id=copied_id,
                        file_hash=file_hash, change_reason="业务附件同步",
                        business_generated=True, source_id=tracked_source_id)
                _, connection = await business_repository.archive_target(session, org_id, base_id)
                try:
                    async with session.begin_nested():
                        if publish_on_save:
                            await queue_business_publication(session, version, document, base, connection, user)
                        else:
                            if connection is None:
                                raise AppException("知识库连接不可用", 409)
                            await submit_draft(session, version, document, base, connection, user)
                except AppException as error:
                    logger.info("Knowledge attachment publication deferred (%s): %s", file_id, error.status_code)
                    draft = True
            result["archived"] += 1
            result["drafts"] += int(draft)
        except Exception as error:
            logger.warning("Knowledge attachment sync failed (%s): %s", file_id, type(error).__name__)
            result["failed"] += 1
    return result


async def require_base_management(session, base_id, user):
    if is_model_request():
        raise AppException("强制覆盖远端仅允许人工在 ERP 办理", status_code=403)
    if (access.AUTHORIZATION not in user.permissions
            or await repo.get_row(session, KbKnowledgeBase, base_id, user, access.AUTHORIZATION) is None):
        raise AppException("只有该知识库的管理人员可以强制覆盖远端文档", status_code=403)


def version_overwrite_flex(flex_form, enabled: bool):
    data = dict(flex_form) if isinstance(flex_form, dict) else {}
    if enabled:
        data["force_overwrite_remote"] = True
    else:
        data.pop("force_overwrite_remote", None)
    return data


async def editor(document_id, user):
    permission = access.contribution_permission(user)
    async with get_session_context() as session:
        document = await access.get(session, KbDocument, document_id, user, permission)
        if getattr(document, "owner_key", None):
            raise AppException("业务生成文档正文只读，请回业务页面重新生成", 409)
        versions = await repo.version_history(session, [document.id])
        await require_content_access(session, document, versions, user)
        require_draft_owner(versions[0] if versions else None, user)
        if versions:
            row = versions[0]
            if row.source_kind_key != "manual":
                raise AppException("上传原件只读，请上传新原件建立新版本", status_code=422)
            if row.status_code in {"review", "approved"}:
                raise AppException("版本已冻结，请等待审核发布或驳回", status_code=409)
            if row.content is not None:
                token = edit_token(document, row)
                return {"document_name": row.document_name, "content": row.content, "source_hash_snapshot": token,
                        "change_reason": row.change_reason,
                        "force_overwrite_remote": bool((row.flex_form or {}).get("force_overwrite_remote")) if row.status_code == "draft" else False}
        # 引擎基线只登记来源，不伪造完整正文；编辑时重新核实并读取原文。
        base = await access.get(session, KbKnowledgeBase, document.knowledge_base_id, user, permission)
        connection = await access.get(session, AiKnowledgeConnection, base.connection_id, user, permission)
    engine = await access.client(connection, user)
    record = await engine.editable_document(document.weknora_knowledge_no, base.weknora_base_no, document.source_hash_snapshot)
    return {"document_name": record.get("title") or document.document_name, "content": engine.manual_content(record),
            "source_hash_snapshot": document.source_hash_snapshot, "change_reason": ""}


async def save_file_revision(
    document_id, payload, user, *, submit_on_upload=False, prefetched_content: bytes | None = None,
):
    permission = access.contribution_permission(user)
    async with get_session_context() as session:
        document = await access.get(session, KbDocument, document_id, user, permission, for_update=True)
        if getattr(document, "owner_key", None):
            raise AppException("业务生成文档不能替换原件，请回业务页面重新生成", 409)
        versions = await repo.version_history(session, [document_id])
        await require_content_access(session, document, versions, user)
        latest = versions[0] if versions else None
        require_draft_owner(latest, user)
        if latest and (latest.status_code in OPEN_STATES or latest.source_kind_key != "file"):
            raise AppException("已有待处理版本或文档不是文件来源，请先处理现有草稿", status_code=409)
        if document.source_hash_snapshot != payload.base_source_hash_snapshot:
            raise AppException("已发布版本已变化，请刷新后重试", status_code=409)
        if not latest:
            base = await access.get(session, KbKnowledgeBase, document.knowledge_base_id, user, permission)
            connection = await access.get(session, AiKnowledgeConnection, base.connection_id, user, permission)
            remote = await (await access.client(connection, user)).editable_document(
                document.weknora_knowledge_no, base.weknora_base_no, document.source_hash_snapshot)
            if remote.get("type") != "file":
                raise AppException("只有文件来源可以上传替代原件", status_code=422)
        ingest_kwargs = {"prefetched_content": prefetched_content} if prefetched_content is not None else {}
        file, content = await access.file_service.read_pending_for_ingest(
            session, payload.file_id, user=user, org_id=document.org_id, scene_code=access.UPLOAD_SCENE,
            **ingest_kwargs,
        )
        file_hash = hashlib.sha256(content).hexdigest()
        await _reject_duplicate_file_in_base(session, document.knowledge_base_id, file_hash, user, current_document=document)
        row = KbDocumentVersion(org_id=document.org_id, document_id=document.id,
                                version_no=latest.version_no + 1 if latest else 1, source_kind_key="file",
                                document_name=file.original_file_name, file_id=file.id, file_hash_snapshot=file_hash,
                                base_source_hash_snapshot=document.source_hash_snapshot, content_hash_snapshot="", change_reason=payload.change_reason)
        row.content_hash_snapshot = version_hash(row)
        await repo.save(session, KbDocumentVersion, row.model_dump(), user)
        await access.file_service.bind(session, [file.id], user=user, org_id=document.org_id, scene_code=access.UPLOAD_SCENE,
                                       business_type_code=BUSINESS_TYPE, business_id=row.id)
        version_id, content_hash = str(row.id), row.content_hash_snapshot
        await session.commit()
    if submit_on_upload:
        return await submit_uploaded_file(version_id, content_hash, user, payload.starter_choices)
    return {"version_id": version_id, "status_code": "draft"}


async def discard(version_id, payload, user):
    permission = access.contribution_permission(user)
    async with get_session_context() as session:
        row, _, _, _ = await version_context(session, version_id, user, permission)
        require_draft_owner(row, user)
        validate_frozen(row, payload.content_hash_snapshot)
        if row.status_code != "draft":
            raise AppException("只能撤销尚未提交的草稿；审核中的版本请通过公共流程撤回", status_code=409)
        row.status_code, row.review_comment = "rejected", "草稿由编辑人员撤销，未发生审核"
        await repo.save(session, KbDocumentVersion, {}, user, row)
        await session.commit()
        return {"version_id": str(row.id), "status_code": row.status_code}


async def withdraw_approval(version_id, payload, user):
    access.require(user, REVIEW)
    if is_model_request():
        raise AppException("批准撤销仅允许人工办理", status_code=403)
    async with get_session_context() as session:
        row, document, _, _ = await version_context(session, version_id, user, REVIEW)
        validate_frozen(row, payload.content_hash_snapshot)
        if row.status_code != "approved":
            raise AppException("只能撤销尚未发布的批准版本；已发布内容请停用或提交新修订", status_code=409)
        in_place_started = (
            row.source_kind_key == "manual"
            and bool(row.weknora_knowledge_no)
            and row.weknora_knowledge_no == document.weknora_knowledge_no
        )
        if in_place_started and row.publish_status_code != "failed":
            raise AppException("原文档更新已开始，请先完成发布结果核对；生效后可停用或提交新修订", status_code=409)
        row.status_code, row.publish_status_code = "rejected", "failed"
        row.withdrawn_at, row.withdrawn_by, row.withdrawal_reason = utc_now(), user.user_id, payload.reason
        row.publication_error = "已由人工撤销批准，请建立新修订后重新审核；已有引擎副本不会生效"
        await repo.save(session, KbDocumentVersion, {}, user, row)
        if in_place_started:
            # 原地更新失败后撤销批准：保持暂停检索并标记外部变更，便于立即核对外部修订或恢复历史版本。
            await repo.save(session, KbDocument, {"is_model_safe": False, "has_external_changes": True}, user, document)
        await session.commit()
        return {"version_id": str(row.id), "status_code": row.status_code}


def replace_fragments(original, replacements):
    """所有片段均匹配同一版完整原文；缺失、多处命中或重叠时整次拒绝。"""
    spans = []
    for replacement in replacements:
        start = original.find(replacement.before)
        if start < 0 or original.find(replacement.before, start + 1) >= 0:
            raise AppException("待替换原文未找到或存在多处匹配，请提供唯一且完整的原文片段", status_code=409)
        spans.append((start, start + len(replacement.before), replacement.after))
    cursor = 0
    pieces = []
    for start, end, after in sorted(spans):
        if start < cursor:
            raise AppException("待替换片段存在重叠，请合并为一个完整片段后重试", status_code=409)
        pieces.extend([original[cursor:start], after])
        cursor = end
    pieces.append(original[cursor:])
    return "".join(pieces)


async def save_draft(document_id, payload, user):
    permission = access.contribution_permission(user)
    async with get_session_context() as session:
        document = await access.get(session, KbDocument, document_id, user, permission, for_update=True)
        if getattr(document, "owner_key", None):
            raise AppException("业务生成文档正文只读，请回业务页面重新生成", 409)
        versions = await repo.version_history(session, [document.id])
        await require_content_access(session, document, versions, user)
        latest = versions[0] if versions else None
        require_draft_owner(latest, user)
        if latest and latest.status_code == "generated":
            raise AppException("业务归档不可覆盖，请在版本列表复制为送审草稿", 409)
        if latest and latest.status_code in {"review", "approved"}:
            raise AppException("已有冻结版本，请等待审核发布或驳回", status_code=409)
        if latest and latest.source_kind_key != "manual":
            raise AppException("上传原件不支持在线编辑", status_code=422)
        expected = edit_token(document, latest)
        if expected != payload.source_hash_snapshot:
            raise AppException("草稿或已发布版本已变化，请刷新版本状态后重试", status_code=409)
        original = latest.content if latest else None
        original_name = latest.document_name if latest else document.document_name
        if not latest or (latest.is_engine_baseline and latest.content is None):
            base = await access.get(session, KbKnowledgeBase, document.knowledge_base_id, user, permission)
            connection = await access.get(session, AiKnowledgeConnection, base.connection_id, user, permission)
            engine = await access.client(connection, user)
            remote = await engine.editable_document(document.weknora_knowledge_no, base.weknora_base_no, expected)
            original = engine.manual_content(remote)
            original_name = remote.get("title") or document.document_name
            # 仅回填已核实为同一来源快照的历史原文，供后续审核对比。
            if latest and latest.status_code == "published" and latest.base_source_hash_snapshot == expected:
                latest.content = original
                latest.content_hash_snapshot = version_hash(latest)
                await repo.save(session, KbDocumentVersion, {}, user, latest)
        content = original if payload.content is None else payload.content
        if payload.replacements is not None:
            if not isinstance(original, str):
                raise AppException("无法读取完整原文，不能执行片段替换", status_code=409)
            content = replace_fragments(original, payload.replacements)
        if not isinstance(content, str) or not content.strip():
            raise AppException("请输入完整 Markdown 正文", status_code=422)
        if len(content) > MAX_MANUAL_CONTENT_CHARS:
            raise AppException(f"修改后的正文不能超过 {MAX_MANUAL_CONTENT_CHARS:,} 个字符，请缩短正文", status_code=422)
        document_name = payload.document_name if payload.document_name is not None else original_name
        if getattr(payload, "force_overwrite_remote", False):
            await require_base_management(session, document.knowledge_base_id, user)
        if latest and latest.status_code == "draft":
            row = latest
        else:
            row = KbDocumentVersion(org_id=document.org_id, document_id=document.id,
                                    version_no=latest.version_no + 1 if latest else 1, source_kind_key="manual",
                                    document_name=document_name, content_hash_snapshot="",
                                    base_source_hash_snapshot=document.source_hash_snapshot, created_by=user.user_id)
        row.document_name, row.content, row.change_reason = document_name, content, payload.change_reason
        if "force_overwrite_remote" in getattr(payload, "model_fields_set", set()) or getattr(payload, "force_overwrite_remote", False):
            row.flex_form = version_overwrite_flex(row.flex_form, bool(payload.force_overwrite_remote))
        row.content_hash_snapshot = version_hash(row)
        # 仅保存新草稿；文档的现行引擎映射、启停及读取授权都不变。
        row = await repo.save(session, KbDocumentVersion, row.model_dump(), user, latest if latest and latest.status_code == "draft" else None)
        await session.commit()
        return {"version_id": str(row.id), "version_no": row.version_no, "status_code": row.status_code}


async def version_document(version_id, user):
    if is_model_request():
        raise AppException("请在 ERP 查看审核版本", status_code=403)
    async with get_session_context() as session:
        row, permission = await access.get_managed_or_contributed(session, KbDocumentVersion, version_id, user)
        document = await access.get(session, KbDocument, row.document_id, user, permission)
        if permission == access.CONTRIBUTE and row.status_code not in {"published", "superseded"} and row.created_by != user.user_id and not row.is_business_generated:
            raise AppException("无权查看该版本", status_code=403)
        await require_content_access(session, document, await repo.version_history(session, [document.id]), user)
        return {"document_id": str(document.id)}


async def history(document_id, user):
    async with get_session_context() as session:
        document, permission = await access.get_managed_or_contributed(session, KbDocument, document_id, user)
        rows = await repo.version_history(session, [document_id])
        await require_content_access(session, document, rows, user)
        if permission == access.CONTRIBUTE:
            rows = [row for row in rows if row.status_code in {"published", "superseded"}
                    or row.created_by == user.user_id or row.is_business_generated]
        names = await repo.audit_user_names(session, {row.reviewed_by for row in rows if row.reviewed_by})
        return [{**row.model_dump(mode="json", exclude={"flex_form", "publication_guard_snapshot", "deleted_at", "deleted_by"}),
                 "reviewed_by_name": names.get(row.reviewed_by),
                 "can_manage_publication": permission == access.AUTHORIZATION} for row in rows]


async def status(document_id, user):
    permission = access.contribution_permission(user)
    async with get_session_context() as session:
        document = await access.get(session, KbDocument, document_id, user, permission)
        base = await access.get(session, KbKnowledgeBase, document.knowledge_base_id, user, permission)
        rows = await repo.version_history(session, [document_id])
        await require_content_access(session, document, rows, user)
        token = edit_token(document, rows[0] if rows else None)
        if rows and rows[0].status_code in OPEN_STATES and rows[0].created_by != user.user_id:
            token = None
        return {"document_id": str(document.id), "knowledge_base_id": str(document.knowledge_base_id),
                "requires_review": await requires_review(session, document, base), "edit_token": token, "versions": [
            {"version_id": str(row.id), "version_no": row.version_no, "status_code": row.status_code,
             "publish_status_code": row.publish_status_code, "content_hash_snapshot": row.content_hash_snapshot}
            for row in rows[:50]
        ]}


async def submit(version_id, payload, user):
    permission = access.contribution_permission(user)
    async with get_session_context() as session:
        row, document, base, connection = await version_context(session, version_id, user, permission)
        await require_content_access(session, document, await repo.version_history(session, [document.id]), user)
        require_draft_owner(row, user)
        validate_frozen(row, payload.content_hash_snapshot)
        if getattr(payload, "force_overwrite_remote", False):
            await require_base_management(session, base.id, user)
            row.flex_form = version_overwrite_flex(row.flex_form, True)
        await submit_draft(session, row, document, base, connection, user, starter_choices=payload.starter_choices)
        await session.commit()
        return {"version_id": str(row.id), "status_code": row.status_code, "publish_status_code": row.publish_status_code}


async def submit_draft(session, row, document, base, connection, user, *, starter_choices=None):
    if row.status_code != "draft" or document.source_hash_snapshot != row.base_source_hash_snapshot:
        raise AppException("版本已冻结或基于的发布版本已变化，请重新建立草稿", status_code=409)
    # 未确定读取对象时保留草稿，不发起无受众的审批。
    await access.require_read_audience(session, document)
    row.submitted_at = utc_now()
    if not await requires_review(session, document, base):
        row.status_code, row.review_comment = "approved", "知识库免审批，贡献者确认发布"
        queue_publication(row, document, base, connection, user.user_id, requires_review=False)
        await repo.save(session, KbDocumentVersion, {}, user, row)
    else:
        row.status_code = "review"
        await repo.save(session, KbDocumentVersion, {}, user, row)
        await workflow_runtime_service.start(session=session, business_type_code=BUSINESS_TYPE, business_id=row.id,
                                             org_id=row.org_id, variables={"knowledge_base_id": str(base.id)},
                                             definition_id=getattr(base, "review_definition_id", None),
                                             starter_choices=starter_choices, current_user=user)


async def queue_business_publication(session, row, document, base, connection, user):
    """供已完成业务鉴权的归档入口使用，沿用正式发布的读取授权和基线校验。"""
    if row.status_code == "published":
        return
    if row.wf_instance_id or row.status_code == "review":
        raise AppException("归档版本已有审核记录，请先处理原流程", 409)
    if row.status_code == "approved" and row.publish_status_code in {"queued", "creating", "indexing"}:
        return
    if not row.is_business_generated or row.status_code not in {"generated", "draft", "approved"}:
        raise AppException("当前归档状态无法自动发布", 409)
    if connection is None:
        raise AppException("知识库连接不可用", 409)
    validate_frozen(row)
    if row.status_code == "generated":
        row.base_source_hash_snapshot = document.source_hash_snapshot
        row.content_hash_snapshot = version_hash(row)
    await access.require_read_audience(session, document)
    row.status_code, row.submitted_at = "approved", utc_now()
    row.review_comment = "业务保存后自动发布"
    queue_publication(row, document, base, connection, user.user_id, requires_review=False)
    await repo.save(session, KbDocumentVersion, {}, user, row)


async def submit_uploaded_file(version_id, content_hash, user, starter_choices=None):
    # 原件已保存。送审失败时保留草稿，用户补齐授权或审批人后可继续处理。
    try:
        payload = VersionSubmit(content_hash_snapshot=content_hash, starter_choices=starter_choices)
        return await submit(UUID(version_id), payload, user)
    except AppException as error:
        return {"version_id": version_id, "status_code": "draft", "submission_error": error.message}
    except Exception as error:
        logger.error("knowledge upload submission %s failed: %s", version_id, type(error).__name__)
        return {"version_id": version_id, "status_code": "draft", "submission_error": "自动提交结果未确认，请查看版本状态"}


async def publication_context(session, version_id, user):
    permission = PUBLISH if PUBLISH in user.permissions else access.contribution_permission(user)
    access.require(user, permission)
    if permission != access.AUTHORIZATION and access.AUTHORIZATION in user.permissions:
        await repo.require_version_schema(session)
        if await repo.get_row(session, KbDocumentVersion, version_id, user, access.AUTHORIZATION) is not None:
            permission = access.AUTHORIZATION
    row, document, base, connection = await version_context(session, version_id, user, permission)
    if permission == access.CONTRIBUTE:
        if await requires_review(session, document, base) or row.created_by != user.user_id or row.wf_instance_id:
            raise AppException("只能处理本人提交的免审批发布任务", status_code=403)
        await require_content_access(session, document, [row], user)
    return row, document, base, connection


async def set_version_force_overwrite(version_id, payload, user):
    """库管理员显式标记草稿或待发布版本在发布时强制覆盖 WeKnora 远端文档。"""
    if is_model_request():
        raise AppException("强制覆盖远端仅允许人工在 ERP 办理", status_code=403)
    async with get_session_context() as session:
        row, _document, base, _connection = await version_context(session, version_id, user, access.AUTHORIZATION)
        validate_frozen(row, payload.content_hash_snapshot)
        if row.status_code not in {"draft", "review", "approved"}:
            raise AppException("只能为尚未发布的草稿或待发布版本设置覆盖远端", status_code=409)
        await require_base_management(session, base.id, user)
        row.flex_form = version_overwrite_flex(row.flex_form, bool(payload.force_overwrite_remote))
        await repo.save(session, KbDocumentVersion, {}, user, row)
        await session.commit()
        return {"version_id": str(row.id), "force_overwrite_remote": bool(payload.force_overwrite_remote)}


async def request_publish(version_id, payload, user):
    if is_model_request():
        raise AppException("发布申请仅允许人工在 ERP 办理", status_code=403)
    async with get_session_context() as session:
        row, document, base, connection = await publication_context(session, version_id, user)
        validate_frozen(row, payload.content_hash_snapshot)
        force_overwrite = bool(getattr(payload, "force_overwrite_remote", False))
        if force_overwrite:
            await require_base_management(session, base.id, user)
            row.flex_form = version_overwrite_flex(row.flex_form, True)
        queue_publication(row, document, base, connection, user.user_id,
                          requires_review=await requires_review(session, document, base),
                          allow_uncertain=force_overwrite)
        await repo.save(session, KbDocumentVersion, {}, user, row)
        await session.commit()
        return {"version_id": str(row.id), "publish_status_code": row.publish_status_code}


def queue_publication(row, document, base, connection, actor_id, *, requires_review=True, allow_uncertain=False):
    """审核通过或岗位库确认提交后排队；手工发布入口用于失败重试或管理员覆盖远端。"""
    validate_frozen(row)
    if row.status_code != "approved" or (requires_review and row.reviewed_by is None):
        raise AppException("只有已审核通过的版本可以发布", status_code=409)
    allowed_states = {"idle", "failed", "uncertain"} if allow_uncertain else {"idle", "failed"}
    if row.publish_status_code not in allowed_states:
        raise AppException("发布已在进行或结果待核对，请刷新任务状态", status_code=409)
    if document.source_hash_snapshot != row.base_source_hash_snapshot or not base.is_active or not connection.is_active:
        raise AppException("现行版本或连接状态已变化，不能发布", status_code=409)
    row.publication_guard_snapshot = publication_guard(document, base, connection)
    updating = row.source_kind_key == "manual" and row.weknora_knowledge_no == document.weknora_knowledge_no
    row.publish_status_code = "indexing" if row.weknora_knowledge_no and not updating else "queued"
    row.publish_requested_by, row.publication_error = actor_id, None


async def collaboration_files(
    base_id, document_id, page, user, *, since=None, until=None, after_id=None, prefer_url: bool = False,
):
    """按共享会话所属库和当前文档读权限同步正式文件，不下发草稿或业务生成资料。"""
    async with get_session_context() as session:
        # 一轮分页共用服务端上界，客户端收齐所有页后才能推进游标。
        until = until or utc_now()
        records = await repo.collaboration_file_page(
            session, user, base_id, document_id, page, 200, since=since, until=until, after_id=after_id,
        )
        batch = records[:200]
        versions = await repo.published_contents(session, [doc.id for doc, _, _ in batch])
        items = []
        for doc, _, _ in batch:
            version = versions.get(doc.id)
            if (doc.has_external_changes or not version or version.org_id != doc.org_id
                    or version.weknora_knowledge_no != doc.weknora_knowledge_no
                    or version.source_kind_key != "file" or not version.file_id
                    or version.is_business_generated or not version.file_hash_snapshot):
                continue
            item = dict(id=str(doc.id), name=doc.document_name, version=version.version_no,
                        sha256=version.file_hash_snapshot, baseline=doc.source_hash_snapshot)
            if document_id:
                # 下载时再核验正式版本和附件绑定，不接受本地传入的文件 ID。
                if prefer_url:
                    row, download_url = await access.file_service.bound_download_url(
                        session, version.file_id, org_id=doc.org_id, scene_code=access.UPLOAD_SCENE,
                        business_type_code=BUSINESS_TYPE, business_id=version.id,
                    )
                    if row.file_size > 20 * 1024 * 1024:
                        raise AppException("同步文件不能超过 20 MB", status_code=413)
                    return {**item, "download_url": download_url, "file_size": row.file_size}
                _, content = await access.file_service.read_bound_for_ingest(
                    session, version.file_id, org_id=doc.org_id, scene_code=access.UPLOAD_SCENE,
                    business_type_code=BUSINESS_TYPE, business_id=version.id,
                )
                if len(content) > 20 * 1024 * 1024:
                    raise AppException("同步文件不能超过 20 MB", status_code=413)
                return {**item, "content": base64.b64encode(content).decode("ascii")}
            items.append(item)
        if document_id:
            raise AppException("暂无可同步的正式文件", status_code=404)
        more = len(records) > len(batch)
        return {"items": items, "more": more, "cursor": until.isoformat(),
                "after_id": str(batch[-1][0].id) if more else None}


async def _published_original_link(
    document_id: UUID,
    user,
    *,
    allowed_extensions: set[str] | None,
    invalid_message: str,
):
    """为有共享读取许可的人工用户签发当前正式原件的预览链接。"""
    access.require(user, access.READ)
    if is_model_request():
        raise AppException("原件预览仅限人工操作", status_code=403)
    async with get_session_context() as session:
        records = await repo.readable_documents(session, user, [document_id], include_creator=True, human_preview=True)
        if not records:
            raise AppException("文档不存在或无权访问", status_code=404)
        document, _, _ = records[0]
        version = (await repo.published_contents(session, [document.id])).get(document.id)
        if (document.has_external_changes or not version or version.org_id != document.org_id
                or version.weknora_knowledge_no != document.weknora_knowledge_no
                or version.source_kind_key != "file" or version.file_id is None):
            raise AppException("暂无可预览的正式原件", status_code=404)
        # 只签发正式版本自己绑定的附件，不接收客户端传入的附件 ID。
        scene = BUSINESS_UPLOAD_SCENE if version.is_business_generated else access.UPLOAD_SCENE
        attachment = await access.file_service.latest_for_business(session, BUSINESS_TYPE, version.id, scene_code=scene)
        if attachment is None or attachment.id != version.file_id or attachment.org_id != version.org_id:
            raise AppException("暂无可预览的正式原件", status_code=404)
        if allowed_extensions is not None and attachment.extension.lower().lstrip(".") not in allowed_extensions:
            raise AppException(invalid_message, status_code=415)
        return {**file_item(attachment), "document_id": str(document.id)}


async def published_excel_link(document_id: UUID, user):
    """为有共享读取许可的人工用户签发当前正式工作簿的预览链接。"""
    return await _published_original_link(
        document_id, user, allowed_extensions={"xls", "xlsx"}, invalid_message="此原件不是 Excel 工作簿",
    )


async def published_image_link(document_id: UUID, user):
    """为有共享读取许可的人工用户签发当前正式图片的预览链接。"""
    return await _published_original_link(
        document_id, user, allowed_extensions={"jpg", "jpeg", "png", "webp"}, invalid_message="此原件不是可预览的图片",
    )


async def published_document_link(document_id: UUID, user):
    """为有共享读取许可的人工用户签发当前正式 PDF/Word/PPT 原件的预览链接。"""
    return await _published_original_link(
        document_id,
        user,
        allowed_extensions={"pdf", "doc", "docx", "ppt", "pptx"},
        invalid_message="此原件不是可转 PDF 预览的文档",
    )


async def published_file_link(document_id: UUID, user):
    """为有共享读取许可的人工用户签发当前正式上传原件的下载链接。"""
    return await _published_original_link(
        document_id,
        user,
        allowed_extensions=None,
        invalid_message="",
    )


async def can_read_original(session, user, version_id):
    if is_model_request() or "knowledge" not in user.enabled_plugin_keys:
        return False
    if {REVIEW, "workflow_task:detail", "workflow_task:complete"} <= set(user.permissions):
        from app.modules.workflow.runtime.repository import TASK_PENDING, runtime_repository

        version = await repo.get_row(session, KbDocumentVersion, version_id, user, REVIEW)
        if version and version.status_code == "review" and version.wf_instance_id:
            tasks, _ = await runtime_repository.list_user_tasks(
                session, user_id=user.user_id, status_code=TASK_PENDING,
                business_type_code=BUSINESS_TYPE, business_id=version_id, page=1, page_size=1,
            )
            if tasks and tasks[0][1].id == version.wf_instance_id and tasks[0][1].org_id == version.org_id:
                return True
    if not {access.AUTHORIZATION, access.CONTRIBUTE}.intersection(user.permissions):
        return False
    permission = access.contribution_permission(user)
    version = await repo.get_row(session, KbDocumentVersion, version_id, user, permission)
    if version is None:
        return False
    if version.created_by == user.user_id:
        return True
    if permission == access.CONTRIBUTE and version.status_code not in {"published", "superseded"} and not version.is_business_generated:
        return False
    return await repo.human_can_read(session, version.document_id, user)


access.register_file_access(BUSINESS_TYPE, can_read_original)


async def submit_owner_original(session, user, *, owner_key, entity_id, org_id, base_id, original, content):
    """业务确认后在调用方事务中创建知识原件并送审，回执随业务记录原子提交。"""
    if is_model_request() or "knowledge" not in user.enabled_plugin_keys or user.org_id != org_id:
        raise AppException("请在所属组织人工确认知识归档", 403)
    await repo.require_version_schema(session)
    base = await access.get(session, KbKnowledgeBase, base_id, user,
                            access.contribution_permission(user), for_update=True)
    if (base.owner_key != owner_key or base.owner_entity_id != entity_id or base.org_id != org_id
            or not base.is_active or original.org_id != org_id):
        raise AppException("知识库归属或授权已变化，不能继续归档", 409)
    _, connection = await business_repository.archive_target(session, org_id, base_id)
    if connection is None:
        raise AppException("知识库连接不可用", 409)
    digest_value = hashlib.sha256(content).hexdigest()
    await _reject_duplicate_file_in_base(session, base.id, digest_value, user)
    uploaded = await access.file_service.upload_bytes(scene_code=access.UPLOAD_SCENE, user=user,
        file_name=original.original_file_name, content_type=original.content_type, content=content)
    document, version = await persist_new_document(session, base, user,
        name=original.original_file_name, content=None, file_id=UUID(uploaded["id"]),
        file_hash=digest_value, change_reason="业务原件归档")
    await submit_draft(session, version, document, base, connection, user)
    return version.id


async def owner_workbook(session, user, *, owner_key, entity_id, org_id, version_id, max_bytes):
    """只向同组织业务库的授权管理者提供指定版本的 Excel 原始字节。"""
    access.require(user, access.AUTHORIZATION)
    version, document, base, connection = await version_context(session, version_id, user, access.AUTHORIZATION)
    if (not base.is_active or not connection.is_active or base.owner_key != owner_key
            or base.owner_entity_id != entity_id or base.org_id != org_id or user.org_id != org_id
            or version.source_kind_key != "file" or not version.file_id or version.is_business_generated
            or not version.document_name.lower().endswith(".xlsx")):
        raise AppException("请选择本组织业务知识库中的 XLSX 原件", 403)
    original, content = await access.file_service.read_bound_for_ingest(session, version.file_id,
        org_id=org_id, scene_code=access.UPLOAD_SCENE, business_type_code=BUSINESS_TYPE, business_id=version.id)
    if (original.extension != "xlsx" or len(content) > max_bytes
            or hashlib.sha256(content).hexdigest() != version.file_hash_snapshot):
        raise AppException("工作簿过大或版本校验失败", 422)
    return original.original_file_name, content
