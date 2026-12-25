"""创建人私有的草案原件，确认后逐份归档。"""
import base64
import binascii
import hashlib
import logging
from uuid import UUID

from app.core.exceptions import AppException
from app.framework.db.models import utc_now
from app.framework.db.session import get_session_context
from app.framework.harness_context import is_model_request
from app.modules.file.service import DOCUMENT_TYPES, DOCUMENT_MAX_BYTES, register_file_scene, service as files
from app.modules.knowledge import governance, service as knowledge
from . import project_plan_repository as repo
from .knowledge_bindings import OWNER_KEY
from .models import ProjectDraftSource
from .project_access_service import require_project

SCENE = "mini_project_draft_source"
register_file_scene(SCENE, kinds={"document"}, max_bytes=DOCUMENT_MAX_BYTES)
logger = logging.getLogger(__name__)


def can_create(user, org_id):
    return (not is_model_request() and org_id == user.org_id and "knowledge" in user.enabled_plugin_keys
            and knowledge.AUTHORIZATION in user.permissions)


def decode(body):
    suffix = DOCUMENT_TYPES.get(body.content_type)
    if not suffix or not body.file_name.lower().endswith("." + suffix):
        raise AppException("请上传 PDF 或 Office 原件", 422)
    try:
        content = base64.b64decode(body.content_base64, validate=True)
    except (binascii.Error, ValueError):
        raise AppException("原件编码无效", 422) from None
    if not 0 < len(content) <= DOCUMENT_MAX_BYTES:
        raise AppException("单份原件不能为空或超过 20 MiB", 413)
    return content


async def stage(scope, identity, body):
    from .project_plan_service import load
    async with get_session_context() as db:
        draft = await load(db, scope, identity)
        if scope.user.org_id != draft.org_id or "knowledge" not in scope.user.enabled_plugin_keys:
            raise AppException("请在已开通知识库的所属组织暂存文件", 403)
        content = decode(body)
        digest = hashlib.sha256(content).hexdigest()
        rows = await repo.sources(db, draft)
        for row in rows:
            if row.source_no == body.source_no and row.content_hash == digest:
                return {"revision": draft.revision}
            if row.source_no == body.source_no or row.content_hash == digest:
                raise AppException("文件编号或内容与已暂存资料重复，请在预览页核对", 409)
        if len(rows) >= 10:
            raise AppException("每份草案最多暂存 10 份原件", 422)
        uploaded = await files.upload_bytes(scene_code=SCENE, user=scope.user,
            file_name=body.file_name, content_type=body.content_type, content=content)
        row = ProjectDraftSource(org_id=draft.org_id, draft_id=draft.id, source_no=body.source_no,
            file_id=UUID(uploaded["id"]), content_hash=digest, file_name_snapshot=body.file_name,
            kind_code=body.kind_code, created_by=scope.user_id, updated_by=scope.user_id)
        await files.bind(db, [row.file_id], user=scope.user, org_id=draft.org_id,
                         scene_code=SCENE, business_type_code=SCENE, business_id=row.id)
        db.add(row)
        draft.revision += 1
        await repo.save(db, draft, scope.user_id)
        result = {"revision": draft.revision}
        await db.commit()
        return result


async def release(db, row):
    file_id, row.file_id = row.file_id, None
    await db.flush()
    return await files.remove_bound_reference(db, file_id, org_id=row.org_id,
        scene_code=SCENE, business_type_code=SCENE, business_id=row.id)


async def cleanup(removed):
    for attachment in removed:
        try:
            await files.delete_storage_object(attachment)
        except Exception:
            logger.warning("草案原件存储清理失败，需核对附件 %s", attachment.id)


async def select_sources(db, draft, selected, base_id):
    rows = await repo.sources(db, draft)
    if not set(selected) <= {row.id for row in rows} or (selected and not base_id):
        raise AppException("所选文件与当前草案或知识库不匹配", 422)
    removed = []
    for row in rows:
        if row.id in selected:
            row.knowledge_base_id = base_id
            row.updated_at = utc_now()
        else:
            removed.append(await release(db, row))
            await db.delete(row)
    return removed


async def archive_one(scope, identity, source_id):
    from .project_plan_service import load
    async with get_session_context() as db:
        draft = await load(db, scope, identity, applying=True)
        if not draft.project_id or is_model_request():
            raise AppException("请先人工确认创建项目", 403)
        row = next((r for r in await repo.sources(db, draft) if r.id == source_id), None)
        if not row or not row.knowledge_base_id:
            raise AppException("未找到已确认的归档资料", 404)
        if row.knowledge_version_id:
            return
        project = await require_project(db, scope, draft.project_id, manage=True, lock=True)
        if project.org_id != draft.org_id or project.status_code != "active":
            raise AppException("项目已停用或组织不匹配", 409)
        original, content = await files.read_bound_for_ingest(db, row.file_id, org_id=row.org_id,
            scene_code=SCENE, business_type_code=SCENE, business_id=row.id)
        if hashlib.sha256(content).hexdigest() != row.content_hash:
            raise AppException("原件已变化，无法归档", 409)
        row.knowledge_version_id = await governance.submit_owner_original(db, scope.user,
            owner_key=OWNER_KEY, entity_id=project.id, org_id=project.org_id,
            base_id=row.knowledge_base_id, original=original, content=content)
        row.updated_at = utc_now()
        removed = await release(db, row)
        await db.commit()
    await cleanup([removed])


async def archive(scope, identity, selected):
    failed = 0
    for source_id in dict.fromkeys(selected):
        try:
            await archive_one(scope, identity, source_id)
        except Exception as exc:
            logger.warning("草案原件归档未确认 %s (%s)", source_id, type(exc).__name__)
            failed += 1
    return failed
