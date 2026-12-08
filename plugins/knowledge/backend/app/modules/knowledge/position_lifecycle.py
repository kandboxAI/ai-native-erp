"""岗位接口同步专用知识库，底座通过模块扩展点调用。"""
from contextlib import contextmanager
from contextvars import ContextVar

from app.core.config import get_settings
from app.core.exceptions import AppException
from app.modules.position.repository import create_knowledge_base, is_knowledge_review_exempt, knowledge_base_selection

from . import position_repository as positions, repository as repo, service as access
from .models import KbKnowledgeBase, KbPositionBinding
from .positions import require_manager, set_position_base_in_session
from .schemas import KnowledgeBaseCreate

_creation_deferred = ContextVar("position_knowledge_creation_deferred", default=False)


@contextmanager
def defer_creation():
    """初始化脚本按已确认的知识库复用计划建库、登记和绑定，避免岗位钩子抢先建库。"""
    token = _creation_deferred.set(True)
    try:
        yield
    finally:
        _creation_deferred.reset(token)


def model_no(models, configured, kind):
    matches = [row["external_no"] for row in models
               if row["type"] == kind and (row["external_no"] == configured or row["name"] == configured)]
    if len(matches) != 1:
        raise AppException(f"知识库默认模型 {configured} 未配置或存在重名，请核对引擎模型和环境配置", status_code=409)
    return matches[0]


def default_base_models(models, settings, connection):
    return {
        "embedding_model_no": getattr(connection, "weknora_embedding_model_no", None)
        or model_no(models, settings.knowledge_position_embedding_model, "Embedding"),
        "summary_model_no": getattr(connection, "weknora_summary_model_no", None)
        or model_no(models, settings.knowledge_position_summary_model, "KnowledgeQA"),
        "vision_model_no": connection.weknora_vision_model_no,
    }


async def synchronize(session, entity, user, action):
    selection = knowledge_base_selection.get() if action == "update" else ()
    if action != "delete" and (action not in {"create", "update"} or not (selection or create_knowledge_base.get())):
        return
    row = await positions.binding(session, entity.id, for_update=True)
    if action == "delete":
        if row is None:
            return
        require_manager(user)
        base = await positions.configuration_base(session, row.knowledge_base_id, user)
        if base is None:
            raise AppException("无权删除关联的岗位知识库", status_code=403)
        if base.deleted_at is None and await positions.binding_has_live_connection(session, row):
            await access.remove_in_session(session, base, user, KbKnowledgeBase, access.AUTHORIZATION)
        await repo.revoke(session, row, user)
        return
    if row is not None and not await positions.binding_has_live_connection(session, row):
        # 历史删除引擎连接留下的孤儿岗位绑定自动清理，允许重新自动建库或绑定新库。
        await repo.revoke(session, row, user)
        row = None
    if selection:
        base_id, review_exempt = selection
        overview = row.overview_document_id if row and row.knowledge_base_id == base_id else None
        await set_position_base_in_session(session, entity, user, row, base_id,
            overview_document_id=overview, is_review_exempt=review_exempt)
        return
    if row is not None or (action == "create" and not entity.is_active) or _creation_deferred.get():
        return
    if not await positions.lifecycle_creation_allowed(session, entity, require_active=action == "create"):
        return
    await ensure_position_base_in_session(session, entity, user, row,
        review_exempt=is_knowledge_review_exempt.get())


async def ensure_position_base_in_session(session, entity, user, row, *, review_exempt=True):
    require_manager(user)
    if row:
        return await set_position_base_in_session(session, entity, user, row, row.knowledge_base_id,
            overview_document_id=row.overview_document_id)
    name = f"岗位·{entity.position_name}"[:128]
    base = await access.find_manageable_base_by_name(session, entity.org_id, name, user)
    if base:
        return await set_position_base_in_session(session, entity, user, row, base.id)
    settings = get_settings()
    connections = await positions.lifecycle_connections(session, entity.org_id, user)
    if len(connections) != 1:
        raise AppException("岗位自动建库需要本组织有且仅有一个可管理的启用知识引擎连接", status_code=409)
    connection = connections[0]
    engine = await access.client(connection, user)
    models = await engine.models()
    qg = access.connection_question_generation(connection)
    payload = KnowledgeBaseCreate(connection_id=connection.id, knowledge_base_name=name,
        is_review_exempt=review_exempt,
        is_question_generation_enabled=qg["enabled"],
        question_generation_count=qg["question_count"],
        **default_base_models(models, settings, connection))
    record = await engine.create_base(payload)
    base = await repo.save(session, KbKnowledgeBase, {"connection_id": connection.id, "org_id": entity.org_id,
        "weknora_base_no": record["id"], "knowledge_base_name": record["name"], "is_active": True,
        "is_review_exempt": payload.is_review_exempt,
        "flex_form": access.base_description_flex(None, record.get("description"))}, user)
    await access.grant_creator_management(session, base, user)
    return await repo.save(session, KbPositionBinding, {"org_id": entity.org_id, "position_id": entity.id,
        "knowledge_base_id": base.id, "is_active": True}, user)
