"""租户内持久化发布任务：在线修订更新原引擎文档，核验完成后生效。"""

import hashlib
import logging
from datetime import timedelta
from types import SimpleNamespace

from app.core.exceptions import AppException
from app.framework.db.models import utc_now
from app.framework.db.session import get_session_context
from app.framework.db.tenant import require_tenant_schema
from app.framework.harness_context import is_model_request
from app.integrations.knowledge.weknora import source_snapshot
from app.modules.file.service import IMAGE_TYPES

from . import folders, repository as repo, service as access
from .governance import BUSINESS_TYPE, BUSINESS_UPLOAD_SCENE, publication_context, publication_guard, queue_publication, validate_frozen
from .models import KbDocument, KbDocumentVersion

logger = logging.getLogger(__name__)
BUSY = {"pending", "processing", "running", "finalizing"}
# 旧任务根据已保存的发布提示识别，重试状态沿用现有字段。
IMAGE_VISION_REQUIRED = "目标知识库未配置视觉模型。请开启多模态并保存视觉模型后继续发布。"
WRITE_UNCERTAIN = "引擎写入结果未确认，请先核对远端文档"
CREATE_STALE = "上次提交结果未确认，请先核对远端文档；不能直接重复提交"
PUBLICATION_ERROR = "发布任务异常，请核对远端状态后处理"
AUTO_RETRY_QUEUED = "已加入图片自动重试队列"
AUTO_RETRY_UNCERTAIN = "图片自动重试结果仍未确认，请核对发布结果"
RECOVERABLE_IMAGE_ERRORS = (WRITE_UNCERTAIN, CREATE_STALE, PUBLICATION_ERROR)


def has_vision_model(record):
    config = record.get("vlm_config") or {}
    # 与 WeKnora 的判断一致，兼容仍使用内嵌模型和服务地址的旧库。
    return bool((config.get("enabled") is True and config.get("model_id"))
                or (config.get("model_name") and config.get("base_url")))


async def resume_waiting_images(session, base_id, record):
    if has_vision_model(record) and await repo.version_schema_ready(session):
        await repo.resume_blocked_image_publications(session, base_id, IMAGE_VISION_REQUIRED, AUTO_RETRY_QUEUED)


def updates_existing_document(row, document):
    return (row.source_kind_key == "manual" and not row.file_id and bool(document.weknora_knowledge_no)
            and row.weknora_knowledge_no in {None, document.weknora_knowledge_no})


def manual_matches(row, record):
    return (record.get("type") == "manual" and record.get("title") == row.document_name
            and access.WeKnoraClient.manual_content(record) == row.content)


async def prepare_update(session, row, document, base, connection, engine):
    """先核实来源，再持久化更新目标并暂停读取；超时后仍能核对同一文档。"""
    force_overwrite = bool((row.flex_form or {}).get("force_overwrite_remote"))
    try:
        record = await engine.document(document.weknora_knowledge_no)
    except AppException as error:
        # 仅明确的历史恢复且尚未写入时，或管理员显式强制覆盖远端时允许重建；连接故障和普通修订不能创建副本。
        if error.status_code == 404 and ((row.restored_from_version_id and not row.weknora_knowledge_no) or force_overwrite):
            return ""
        raise
    if (record.get("id") != document.weknora_knowledge_no
            or record.get("knowledge_base_id") != base.weknora_base_no or record.get("type") != "manual"):
        raise AppException("引擎文档与待发布来源不一致", status_code=409)
    matches = manual_matches(row, record)
    # 只有已经尝试过本次更新，或管理员显式授权覆盖远端时，才允许覆盖已变化的引擎来源。
    if source_snapshot(record) != row.base_source_hash_snapshot and not (row.weknora_knowledge_no and matches) and not force_overwrite:
        raise AppException("引擎来源已变化，不能覆盖其他修改", status_code=409)
    row.weknora_knowledge_no = document.weknora_knowledge_no
    if document.is_model_safe:
        document.is_model_safe = False
        document.updated_at, document.updated_by = utc_now(), row.publish_requested_by
        session.add(document)
        row.publication_guard_snapshot = publication_guard(document, base, connection)
    if matches and (record.get("parse_status") in BUSY or (
            record.get("parse_status") == "completed" and record.get("enable_status") == "enabled")):
        # 上次 PUT 可能已成功；只接续核验，不再次重建索引。
        row.publish_status_code, row.publication_error = "indexing", None
        session.add(row)
        await session.commit()
        return None
    return source_snapshot(record)


def verify_source(row, base, record, document_no=None):
    if (record.get("id") != (document_no or row.weknora_knowledge_no) or record.get("knowledge_base_id") != base.weknora_base_no
            or record.get("type") != row.source_kind_key):
        raise AppException("引擎文档与审核版本来源不一致", status_code=409)


def verify_record(row, base, record, document_no=None):
    verify_source(row, base, record, document_no)
    if row.source_kind_key == "manual":
        if record.get("title") != row.document_name or access.WeKnoraClient.manual_content(record) != row.content:
            raise AppException("引擎正文与审核版本不一致", status_code=409)
    elif record.get("file_name") != row.document_name:
        raise AppException("引擎原件名称与审核版本不一致，不能关联该副本", status_code=409)


def check_job(row, document, base, connection):
    validate_frozen(row)
    if (row.status_code != "approved" or row.publish_requested_by is None
            or (row.reviewed_by is None and (row.submitted_at is None or row.wf_instance_id is not None))
            or not connection.is_active or not base.is_active
            or row.publication_guard_snapshot != publication_guard(document, base, connection)
            or row.base_source_hash_snapshot != document.source_hash_snapshot):
        raise AppException("文档、连接或已发布版本已变化，请重新核对发布申请", status_code=409)


async def fail(version_id, state, message):
    async with get_session_context() as session:
        row = await repo.lock_version(session, version_id)
        if row and row.status_code == "approved" and row.publish_status_code in {"idle", "queued", "creating", "indexing"}:
            row.publish_status_code, row.publication_error, row.updated_at = state, message, utc_now()
            session.add(row)
            await session.commit()


async def _reuse_restored_file_copy(session, row, document, base, engine, content):
    """恢复文件版本时，若原历史版本在引擎中的副本仍完整可用，核验 SHA-256 后直接复用以避免 409。"""
    if row.source_kind_key != "file" or not row.restored_from_version_id or row.weknora_knowledge_no:
        return False
    versions = await repo.version_history(session, [document.id])
    restored_from = next((item for item in versions if item.id == row.restored_from_version_id), None)
    candidate_no = restored_from.weknora_knowledge_no if restored_from is not None else None
    if not candidate_no:
        return False
    try:
        existing = await engine.document(candidate_no)
    except AppException as error:
        if error.status_code == 404:
            return False
        raise
    if (existing.get("id") != candidate_no or existing.get("knowledge_base_id") != base.weknora_base_no
            or existing.get("type") != "file" or existing.get("file_name") != row.document_name):
        return False
    if await repo.engine_file_registered_elsewhere(session, base.id, document.id, candidate_no):
        return False
    reusable = (
        existing.get("parse_status") in BUSY
        or (existing.get("parse_status") == "completed" and existing.get("enable_status") == "enabled")
    )
    if reusable:
        try:
            await engine.verify_file_digest(candidate_no, len(content), row.file_hash_snapshot)
        except AppException as error:
            if error.status_code == 409:
                return False
            raise
        row.weknora_knowledge_no = candidate_no
        row.publish_status_code, row.publication_error, row.updated_at = "indexing", None, utc_now()
        session.add(row)
        await session.commit()
        return True
    if candidate_no != document.weknora_knowledge_no:
        # 清理不可用的旧引擎副本，防止重新上传同内容原件触发 WeKnora 409。
        await engine.delete_document(candidate_no, base.weknora_base_no)
    return False


async def process(version_id):
    attempted = False
    automatic_retry = False
    try:
        async with get_session_context() as session:
            records = await repo.lock_publication(session, version_id)
            if records is None:
                return
            row, document, base, connection = records
            if row.status_code != "approved":
                return
            state = row.publish_status_code
            automatic_retry = row.publication_error == AUTO_RETRY_QUEUED
            if state == "idle":
                # 兼容修复前已审核但尚未申请发布的版本，仍核验原批准和来源。
                queue_publication(row, document, base, connection, row.reviewed_by)
                state = row.publish_status_code
            if state == "creating":
                # 另一个进程可能仍在提交；失联后先核对结果，不盲目重复写入。
                if row.updated_at < utc_now() - timedelta(minutes=3):
                    row.publish_status_code = "uncertain"
                    row.publication_error = AUTO_RETRY_UNCERTAIN if automatic_retry else CREATE_STALE
                    session.add(row)
                    await session.commit()
                return
            if state not in {"queued", "indexing"}:
                return
            check_job(row, document, base, connection)
            engine = await access.client(connection, SimpleNamespace(tenant_schema=require_tenant_schema()))
            file = content = None
            update_snapshot = None
            if state == "queued":
                path = await folders.path_for_document(session, document)
                if updates_existing_document(row, document):
                    update_snapshot = await prepare_update(session, row, document, base, connection, engine)
                    if update_snapshot is None:
                        return
                if row.source_kind_key == "file":
                    file, content = await access.file_service.read_bound_for_ingest(
                        session, row.file_id, org_id=row.org_id,
                        scene_code=BUSINESS_UPLOAD_SCENE if row.is_business_generated else access.UPLOAD_SCENE,
                        business_type_code=BUSINESS_TYPE, business_id=row.id,
                    )
                    if hashlib.sha256(content).hexdigest() != row.file_hash_snapshot:
                        raise AppException("原件内容与审核时不一致", status_code=409)
                    if file is not None and file.content_type in IMAGE_TYPES and not has_vision_model(
                        await engine.base(base.weknora_base_no)
                    ):
                        # 尚未向引擎写入，可在补配模型后直接恢复原发布任务。
                        row.publish_status_code, row.publication_error, row.updated_at = "failed", IMAGE_VISION_REQUIRED, utc_now()
                        session.add(row)
                        await session.commit()
                        return
                    if await _reuse_restored_file_copy(session, row, document, base, engine, content):
                        return
                row.publish_status_code, row.updated_at = "creating", utc_now()
                session.add(row)
                await session.commit()  # 写引擎之前持久化目标和状态，进程重启后先核对结果。
        if state == "queued":
            attempted = True
            if update_snapshot:
                record = await engine.edit_document(row.weknora_knowledge_no, base.weknora_base_no,
                                                    update_snapshot, row.document_name, row.content)
            else:
                folder_options = {"folder_path": path} if file and path else {}
                record = await engine.create_document(base.weknora_base_no, payload=row, file=file, content=content, **folder_options)
            async with get_session_context() as session:
                fresh = await repo.lock_version(session, version_id)
                if fresh.status_code != "approved" or fresh.publish_status_code != "creating":
                    return
                fresh.weknora_knowledge_no = record["id"]
                fresh.publish_status_code, fresh.publication_error, fresh.updated_at = "indexing", None, utc_now()
                session.add(fresh)
                await session.commit()
            return
        record = await engine.document(row.weknora_knowledge_no)
        verify_record(row, base, record)
        if record.get("parse_status") in BUSY:
            return
        if record.get("parse_status") != "completed" or record.get("enable_status") != "enabled":
            await fail(version_id, "failed", "引擎解析失败或文档未启用，请在 WeKnora 处理后重试发布")
            return
        async with get_session_context() as session:
            records = await repo.lock_publication(session, version_id)
            if records is None:
                return
            fresh, document, base, connection = records
            if fresh.status_code != "approved" or fresh.publish_status_code != "indexing":
                return
            check_job(fresh, document, base, connection)
            verify_record(fresh, base, record)
            path = await folders.path_for_document(session, document)
            if path and (record.get("folder_path") or "") != path:
                await engine.move_documents_to_folder(base.weknora_base_no, [fresh.weknora_knowledge_no], path)
                record = await engine.document(fresh.weknora_knowledge_no)
                verify_record(fresh, base, record)
                if record.get("folder_path") != path:
                    raise AppException("引擎文件夹路径未确认", status_code=502)
            if fresh.source_kind_key == "file":
                _, content = await access.file_service.read_bound_for_ingest(
                    session, fresh.file_id, org_id=fresh.org_id,
                    scene_code=BUSINESS_UPLOAD_SCENE if fresh.is_business_generated else access.UPLOAD_SCENE,
                    business_type_code=BUSINESS_TYPE, business_id=fresh.id)
                if hashlib.sha256(content).hexdigest() != fresh.file_hash_snapshot:
                    raise AppException("原件内容与审核时不一致", status_code=409)
            await repo.supersede_published(session, document.id, fresh.publish_requested_by)
            fresh.status_code, fresh.publish_status_code = "published", "complete"
            fresh.published_at, fresh.updated_at = utc_now(), utc_now()
            document.weknora_knowledge_no, document.document_name = record["id"], fresh.document_name
            document.source_hash_snapshot = source_snapshot(record)
            document.is_active = True
            document.is_model_safe = True
            document.is_managed_markdown = fresh.source_kind_key == "manual"
            document.has_external_changes = False
            document.updated_at, document.updated_by = utc_now(), fresh.publish_requested_by
            session.add(fresh)
            session.add(document)
            await session.commit()  # 只在解析和内容校验成功后原子切换；授权关系仍挂在逻辑文档。
    except AppException as error:
        if attempted and error.status_code == 409:
            await fail(version_id, "failed", error.message)
            return
        logger.warning(
            "knowledge publication %s failed (status=%s, attempted=%s): %s",
            version_id, error.status_code, attempted, error.message,
        )
        await fail(version_id, "uncertain" if attempted else "failed",
                   (AUTO_RETRY_UNCERTAIN if automatic_retry else WRITE_UNCERTAIN) if attempted
                   else (error.message or "发布校验失败；请核对版本、原件、连接和引擎解析状态后重试"))
    except Exception as error:
        logger.error("knowledge publication %s failed: %s", version_id, type(error).__name__)
        await fail(version_id, "uncertain" if attempted else "failed",
                   AUTO_RETRY_UNCERTAIN if attempted and automatic_retry else PUBLICATION_ERROR)


async def run_pending():
    async with get_session_context() as session:
        if not await repo.version_schema_ready(session):
            return  # 已启用的旧租户可先部署代码，完成本次迁移后再处理发布任务。
        targets = await repo.pending_publications(session)
    for version_id in targets:
        await process(version_id)


async def reconcile_file(session, row, document, base, engine, document_no, *, automatic=False):
    file, content = await access.file_service.read_bound_for_ingest(
        session, row.file_id, org_id=row.org_id,
        scene_code=BUSINESS_UPLOAD_SCENE if row.is_business_generated else access.UPLOAD_SCENE,
        business_type_code=BUSINESS_TYPE, business_id=row.id, lock=False)
    if hashlib.sha256(content).hexdigest() != row.file_hash_snapshot:
        raise AppException("原件内容与审核时不一致", status_code=409)
    if not document_no:
        directory = await engine.documents(base.weknora_base_no)
        access.directory_snapshots(directory, base.weknora_base_no)
        md5 = hashlib.md5(content).hexdigest()
        candidates = [item["id"] for item in directory if item.get("type") == "file"
                      and item.get("file_name") == row.document_name
                      and item.get("file_hash") in {None, "", md5}]
        if len(candidates) > 1:
            raise AppException("目标知识库有多份匹配原件，请填写正确的 WeKnora 文档编号", status_code=409)
        if not candidates:
            if not automatic and file.content_type in IMAGE_TYPES and not has_vision_model(
                await engine.base(base.weknora_base_no)
            ):
                raise AppException(IMAGE_VISION_REQUIRED, status_code=409)
            # 已核对目标库没有对应原件，沿用原审核结果排队。
            row.publish_status_code = "queued"
            row.publication_error = AUTO_RETRY_QUEUED if automatic else None
            return
        document_no = candidates[0]
    record = await engine.document(document_no)
    verify_record(row, base, record, document_no)
    # WeKnora 的 MD5 只用于初筛，关联前必须校验存档原件的 SHA-256。
    await engine.verify_file_digest(document_no, len(content), row.file_hash_snapshot)
    if await repo.engine_file_registered_elsewhere(session, base.id, document.id, document_no):
        raise AppException("该引擎原件已登记到其他知识文档，请在原文档中处理", status_code=409)
    row.weknora_knowledge_no = document_no
    row.publish_status_code, row.publication_error = "indexing", None


async def recover_image(version_id, due_before):
    async with get_session_context() as session:
        records = await repo.lock_publication(session, version_id)
        if records is None:
            return
        row, document, base, connection = records
        missing_model = row.publish_status_code == "failed" and row.publication_error == IMAGE_VISION_REQUIRED
        needs_check = row.publish_status_code == "uncertain" and row.publication_error in RECOVERABLE_IMAGE_ERRORS
        if (row.status_code != "approved" or row.source_kind_key != "file" or row.weknora_knowledge_no
                or row.updated_at > due_before or not (missing_model or needs_check)):
            return
        try:
            check_job(row, document, base, connection)
            engine = await access.client(connection, SimpleNamespace(tenant_schema=require_tenant_schema()))
            if has_vision_model(await engine.base(base.weknora_base_no)):
                if missing_model:
                    row.publish_status_code, row.publication_error = "queued", AUTO_RETRY_QUEUED
                else:
                    await reconcile_file(session, row, document, base, engine, None, automatic=True)
        except AppException as error:
            if error.status_code < 500:
                row.publication_error = f"自动重试暂停。{error.message}"
        except Exception as error:
            logger.warning("knowledge image recovery %s failed: %s", version_id, type(error).__name__)
        # 缺配置或暂时读不到引擎时按间隔再检查，避免反复读取同一条任务。
        row.updated_at = utc_now()
        session.add(row)
        await session.commit()


async def run_image_recovery():
    due_before = utc_now() - timedelta(minutes=2)
    async with get_session_context() as session:
        if not await repo.version_schema_ready(session):
            return
        targets = await repo.image_publications_to_recover(
            session, due_before, IMAGE_VISION_REQUIRED, RECOVERABLE_IMAGE_ERRORS)
    for version_id in targets:
        await recover_image(version_id, due_before)


async def reconcile(version_id, payload, user):
    if is_model_request():
        raise AppException("发布结果核对仅允许人工办理", status_code=403)
    async with get_session_context() as session:
        row, document, base, connection = await publication_context(session, version_id, user)
        validate_frozen(row, payload.content_hash_snapshot)
        if row.status_code != "approved" or row.publish_status_code != "uncertain":
            raise AppException("只有写入结果待核对的发布任务可以核对引擎文档", status_code=409)
        check_job(row, document, base, connection)
        in_place = updates_existing_document(row, document) and row.weknora_knowledge_no is not None
        document_no = payload.weknora_knowledge_no or row.weknora_knowledge_no
        if in_place and document_no != row.weknora_knowledge_no:
            raise AppException("在线修订只能核对原 WeKnora 文档，不能关联其他副本", status_code=409)
        if not document_no and row.source_kind_key != "file":
            raise AppException("请填写对应的 WeKnora 文档编号", status_code=422)
        engine = await access.client(connection, user)
        if row.source_kind_key == "file":
            await reconcile_file(session, row, document, base, engine, document_no)
        else:
            record = await engine.document(document_no)
            if in_place:
                verify_source(row, base, record, document_no)
            if in_place and source_snapshot(record) == row.base_source_hash_snapshot:
                # 请求未落地时可以显式重试；不把旧正文误当作新版本发布成功。
                row.publish_status_code, row.publication_error = "failed", "引擎尚未应用本次修订，可重试更新原文档"
            elif in_place and not manual_matches(row, record):
                # 远端文档已被其他修改覆盖：标记失败和外部变更，解除撤销与核对之间的死锁。
                row.publish_status_code = "failed"
                row.publication_error = "引擎正文与待发布版本不一致（已发生外部变更），请撤销批准后核对外部修订或恢复历史版本"
                await repo.save(session, KbDocument, {"has_external_changes": True}, user, document)
            else:
                verify_record(row, base, record, document_no)
                row.weknora_knowledge_no = document_no
                row.publish_status_code, row.publication_error = "indexing", None
        await repo.save(session, KbDocumentVersion, {}, user, row)
        await session.commit()
        return {
            "version_id": str(row.id),
            "publish_status_code": row.publish_status_code,
            "publication_error": row.publication_error,
        }
