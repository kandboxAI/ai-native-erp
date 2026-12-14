"""知识版本归档、外部修订核对与恢复；正文与原件不随引擎覆盖丢失。"""
import hashlib
from uuid import UUID

from app.core.exceptions import AppException
from app.framework.db.session import get_session_context
from app.framework.harness_context import is_model_request
from app.integrations.knowledge.weknora import MAX_MANUAL_CONTENT_CHARS, source_snapshot

from . import repository as repo, service as access
from .contribution import require_content_access
from .models import AiKnowledgeConnection, KbDocument, KbDocumentVersion, KbKnowledgeBase
from .version_content import version_hash


async def context(session, document_id, user):
    if is_model_request():
        raise AppException("归档、恢复与来源转换请在 ERP 人工操作", status_code=403)
    permission = access.contribution_permission(user)
    document = await access.get(session, KbDocument, document_id, user, permission, for_update=True)
    if document.owner_key:
        raise AppException("业务生成文档请回业务页面纠错或重新生成", status_code=409)
    versions = await repo.version_history(session, [document.id])
    await require_content_access(session, document, versions, user)
    if any(row.status_code in {"draft", "review", "approved"} for row in versions):
        raise AppException("已有待处理版本，请先完成审核或撤回后再操作", status_code=409)
    base = await access.get(session, KbKnowledgeBase, document.knowledge_base_id, user, permission)
    connection = await access.get(session, AiKnowledgeConnection, base.connection_id, user, permission)
    return document, versions, base, connection


def _validate_file_restore_target(original, document, versions, payload):
    if getattr(original, "is_business_generated", False):
        raise AppException("业务生成文档请回业务页面纠错或重新生成", status_code=409)
    if original.status_code not in {"published", "superseded"}:
        raise AppException("仅已发布的历史版本可以恢复，请勿使用未生效候选", status_code=409)
    if original.file_id is None or not original.file_hash_snapshot:
        raise AppException("该历史版本没有可恢复的存档原件", status_code=409)
    if document.source_hash_snapshot != payload.base_source_hash_snapshot:
        raise AppException("当前发布来源已变化，请刷新后重新恢复", status_code=409)
    published = next((item for item in versions if item.status_code == "published"), None)
    if (original.status_code == "superseded" and published is not None
            and published.source_kind_key == "file"
            and published.file_hash_snapshot == original.file_hash_snapshot):
        raise AppException("所选版本与当前生效版本内容完全相同，无需恢复", status_code=409)


async def restore(version_id, payload, user):
    from .governance import BUSINESS_TYPE, validate_frozen
    if is_model_request():
        raise AppException("归档、恢复与来源转换请在 ERP 人工操作", status_code=403)
    permission = access.contribution_permission(user)
    copied_file_id = None
    # 文件类恢复先在事务锁外复制存档原件，避免持锁期间跨网写入对象存储。
    async with get_session_context() as session:
        preview = await access.get(session, KbDocumentVersion, version_id, user, permission)
        if preview.source_kind_key == "file":
            document = await access.get(session, KbDocument, preview.document_id, user, permission)
            if document.owner_key:
                raise AppException("业务生成文档请回业务页面纠错或重新生成", status_code=409)
            versions = await repo.version_history(session, [document.id])
            await require_content_access(session, document, versions, user)
            if any(item.status_code in {"draft", "review", "approved"} for item in versions):
                raise AppException("已有待处理版本，请先完成审核或撤回后再操作", status_code=409)
            validate_frozen(preview, payload.content_hash_snapshot)
            _validate_file_restore_target(preview, document, versions, payload)
            old_file, raw = await access.file_service.read_bound_for_ingest(
                session, preview.file_id, org_id=document.org_id,
                scene_code=access.UPLOAD_SCENE, business_type_code=BUSINESS_TYPE, business_id=preview.id,
                lock=False,
            )
            if hashlib.sha256(raw).hexdigest() != preview.file_hash_snapshot:
                raise AppException("历史版本原件内容校验失败，无法恢复", status_code=409)
            uploaded = await access.file_service.upload_bytes(
                scene_code=access.UPLOAD_SCENE,
                file_name=preview.document_name,
                content_type=old_file.content_type,
                content=raw,
                user=user,
            )
            copied_file_id = UUID(uploaded["id"])

    async with get_session_context() as session:
        original = await access.get(session, KbDocumentVersion, version_id, user, permission)
        document, versions, base, connection = await context(session, original.document_id, user)
        validate_frozen(original, payload.content_hash_snapshot)
        if original.status_code not in {"published", "superseded"}:
            raise AppException("仅已发布的历史版本可以恢复，请勿使用未生效候选", status_code=409)
        if original.source_kind_key == "file":
            _validate_file_restore_target(original, document, versions, payload)
            if copied_file_id is None:
                raise AppException("历史版本原件复制未完成，请重试", status_code=409)
        elif original.source_kind_key != "manual" or original.content is None:
            raise AppException("该历史版本没有可恢复的完整 Markdown 正文", status_code=409)
        else:
            if document.source_hash_snapshot != payload.base_source_hash_snapshot:
                raise AppException("当前发布来源已变化，请刷新后重新恢复", status_code=409)
        if document.has_external_changes:
            access.require(user, access.AUTHORIZATION)
            try:
                remote = await (await access.client(connection, user)).document(document.weknora_knowledge_no)
            except AppException as error:
                if error.status_code != 404:
                    raise
            else:
                if remote.get("knowledge_base_id") != base.weknora_base_no or remote.get("type") != original.source_kind_key:
                    raise AppException("引擎来源不匹配，不能恢复", status_code=409)
                # 明确的恢复操作记录当前远端基线；审核后仅覆盖这次已核实的来源。
                document.source_hash_snapshot = source_snapshot(remote)
                await repo.save(session, KbDocument, {}, user, document)
        if original.source_kind_key == "file":
            row = KbDocumentVersion(
                org_id=document.org_id, document_id=document.id,
                version_no=max(item.version_no for item in versions) + 1,
                source_kind_key="file", document_name=original.document_name,
                content=None, file_id=copied_file_id, file_hash_snapshot=original.file_hash_snapshot,
                restored_from_version_id=original.id,
                base_source_hash_snapshot=document.source_hash_snapshot, content_hash_snapshot="",
                change_reason=payload.reason, created_by=user.user_id,
            )
            row.content_hash_snapshot = version_hash(row)
            row = await repo.save(session, KbDocumentVersion, row.model_dump(), user)
            await access.file_service.bind(
                session, [copied_file_id], user=user, org_id=document.org_id,
                scene_code=access.UPLOAD_SCENE, business_type_code=BUSINESS_TYPE, business_id=row.id,
            )
        else:
            row = KbDocumentVersion(org_id=document.org_id, document_id=document.id,
                version_no=max(item.version_no for item in versions) + 1, source_kind_key="manual",
                document_name=original.document_name, content=original.content, restored_from_version_id=original.id,
                base_source_hash_snapshot=document.source_hash_snapshot, content_hash_snapshot="",
                change_reason=payload.reason, created_by=user.user_id)
            row.content_hash_snapshot = version_hash(row)
            await repo.save(session, KbDocumentVersion, row.model_dump(), user)
        await session.commit()
        return {"version_id": str(row.id), "version_no": row.version_no, "status_code": "draft"}


async def archive(document_id, user):
    """人工纳管当前可核实正文；无法恢复的旧基线仍保留为元数据历史。"""
    access.require(user, access.AUTHORIZATION)
    async with get_session_context() as session:
        document, versions, base, connection = await context(session, document_id, user)
        engine = await access.client(connection, user)
        remote = await engine.editable_document(document.weknora_knowledge_no, base.weknora_base_no, document.source_hash_snapshot)
        content = engine.manual_content(remote)
        published = next((row for row in versions if row.status_code == "published"), None)
        if published and published.content is not None and published.content != content:
            raise AppException("引擎正文与发布版不同，请先导入为外部修订审核", status_code=409)
        if published and published.content is None and published.base_source_hash_snapshot == source_snapshot(remote):
            published.content = content
            published.content_hash_snapshot = version_hash(published)
            await repo.save(session, KbDocumentVersion, {}, user, published)
        elif not published or published.content is None:
            await repo.supersede_published(session, document.id, user.user_id)
            row = KbDocumentVersion(org_id=document.org_id, document_id=document.id,
                version_no=max((item.version_no for item in versions), default=0) + 1,
                source_kind_key="manual", document_name=document.document_name, content=content,
                is_engine_baseline=True, status_code="published", publish_status_code="complete",
                base_source_hash_snapshot=source_snapshot(remote), content_hash_snapshot="",
                weknora_knowledge_no=document.weknora_knowledge_no,
                change_reason="人工归档当前引擎基线；缺失的旧原文不补造")
            row.content_hash_snapshot = version_hash(row)
            await repo.save(session, KbDocumentVersion, row.model_dump(), user)
        await repo.save(session, KbDocument, {"is_managed_markdown": True, "has_external_changes": False}, user, document)
        await session.commit()
        return {"document_id": str(document.id), "is_managed_markdown": True}


async def import_external(document_id, user):
    access.require(user, access.AUTHORIZATION)
    async with get_session_context() as session:
        document, versions, base, connection = await context(session, document_id, user)
        engine = await access.client(connection, user)
        remote = await engine.document(document.weknora_knowledge_no)
        if remote.get("knowledge_base_id") != base.weknora_base_no or remote.get("type") != "manual":
            raise AppException("仅支持核对同一知识库的在线 Markdown 外部修订", status_code=409)
        content = engine.manual_content(remote)
        row = KbDocumentVersion(org_id=document.org_id, document_id=document.id,
            version_no=max((item.version_no for item in versions), default=0) + 1, source_kind_key="manual",
            document_name=str(remote.get("title") or document.document_name)[:256], content=content,
            base_source_hash_snapshot=source_snapshot(remote), content_hash_snapshot="",
            change_reason="人工导入引擎外部修订，等待审核", created_by=user.user_id)
        row.content_hash_snapshot = version_hash(row)
        await repo.save(session, KbDocumentVersion, row.model_dump(), user)
        await repo.save(session, KbDocument, {"source_hash_snapshot": source_snapshot(remote),
            "is_managed_markdown": True, "has_external_changes": True}, user, document)
        await session.commit()
        return {"version_id": str(row.id), "version_no": row.version_no, "status_code": "draft"}


async def convert_file(document_id, user):
    """将上传的 MD 显式导入同一逻辑文档的新正文版本，保留原件引用。"""
    from .governance import BUSINESS_TYPE
    async with get_session_context() as session:
        document, versions, _base, _connection = await context(session, document_id, user)
        published = next((row for row in versions if row.status_code == "published"), None)
        if not published or published.source_kind_key != "file" or not published.file_id:
            raise AppException("请先归档可核验的文件原件，再导入在线文档", status_code=409)
        file, raw = await access.file_service.read_bound_for_ingest(session, published.file_id,
            org_id=document.org_id, scene_code=access.UPLOAD_SCENE,
            business_type_code=BUSINESS_TYPE, business_id=published.id)
        if not file.original_file_name.lower().endswith(".md"):
            raise AppException("仅上传的 Markdown 文件支持导入在线文档", status_code=422)
        try:
            content = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise AppException("Markdown 文件须使用 UTF-8 编码", status_code=422) from None
        if not content.strip() or len(content) > MAX_MANUAL_CONTENT_CHARS:
            raise AppException("Markdown 正文为空或超过 20 万字符", status_code=422)
        row = KbDocumentVersion(org_id=document.org_id, document_id=document.id,
            version_no=max(item.version_no for item in versions) + 1, source_kind_key="manual",
            document_name=document.document_name, content=content, file_id=published.file_id,
            file_hash_snapshot=published.file_hash_snapshot, base_source_hash_snapshot=document.source_hash_snapshot,
            content_hash_snapshot="", change_reason="从上传 Markdown 原件导入在线文档", created_by=user.user_id)
        row.content_hash_snapshot = version_hash(row)
        await repo.save(session, KbDocumentVersion, row.model_dump(), user)
        await session.commit()
        return {"version_id": str(row.id), "version_no": row.version_no, "status_code": "draft"}
