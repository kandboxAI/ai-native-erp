"""ERP 决定可读文档，引擎仅执行受限检索；管理权限不隐含读取许可。"""

import math
import re
from collections import defaultdict
from uuid import UUID

from app.auth.scope_filters import resolve_write_org_id
from app.core.exceptions import AppException
from app.framework.db.session import get_session_context
from app.framework.db.tenant import use_tenant_schema
from app.framework.harness_context import is_model_request
from app.integrations.knowledge.weknora import DEFAULT_QUESTION_GENERATION_COUNT, SEARCH_BATCH_SIZE, BoundCredential, WeKnoraClient, base_snapshot, is_personal_base, normalized_url, rows, source_snapshot, supports_vision
from app.modules.file.service import DOCUMENT_MAX_BYTES, register_file_access, register_file_scene, service as file_service
from app.modules.llm_gateway.privacy import redact_messages
from app.modules.user_profile.avatar_service import service as avatar_service

from . import repository as repo, business_scope
from .models import AiKnowledgeConnection, AiKnowledgeCredentialBinding, KbBaseGrant, KbDocument, KbKnowledgeBase, KbReadGrant
from .schemas import BaseOptionsRequest

CONNECTION = "knowledge:connection:manage"
AUTHORIZATION = "knowledge:authorization:manage"
READ = "knowledge:read"
CONTRIBUTE = "knowledge:contribute"
CONNECTION_MODEL_OPTIONS = {
    "weknora_embedding_model_no": ("embedding_models", "向量"),
    "weknora_summary_model_no": ("summary_models", "摘要"),
    "weknora_vision_model_no": ("vision_models", "视觉"),
}
UPLOAD_SCENE = "knowledge_document"
DOCUMENT_UPLOAD_SCENE = register_file_scene(UPLOAD_SCENE, kinds={"document", "image"}, max_bytes=DOCUMENT_MAX_BYTES,
                                           extra_content_types={"text/markdown": "md", "text/plain": "txt"})


def require(user, permission):
    if "knowledge" not in user.enabled_plugin_keys:
        raise AppException("知识库功能未开通", status_code=404)
    if permission not in user.permissions:
        raise AppException("无权执行此知识操作", status_code=403)


def contribution_permission(user):
    permission = CONTRIBUTE if CONTRIBUTE in user.permissions else AUTHORIZATION
    require(user, permission)
    return permission


def library_permission(user):
    permission = READ if READ in user.permissions else contribution_permission(user)
    require(user, permission)
    return permission


def connection_question_generation(connection) -> dict:
    """读取知识连接默认的 WeKnora 问题生成设置；未显式配置时默认开启。"""
    flex = getattr(connection, "flex_form", None)
    flex = flex if isinstance(flex, dict) else {}
    raw_enabled = flex.get("is_question_generation_enabled")
    enabled = True if raw_enabled is None else bool(raw_enabled)
    raw_count = flex.get("question_generation_count")
    count = raw_count if type(raw_count) is int and 1 <= raw_count <= 10 else DEFAULT_QUESTION_GENERATION_COUNT
    return {"enabled": enabled, "question_count": count}


def connection_flex_values(payload, current) -> dict:
    flex = dict(getattr(current, "flex_form", None) or {})
    existing = connection_question_generation(current)
    enabled = (
        payload.is_question_generation_enabled
        if "is_question_generation_enabled" in payload.model_fields_set and payload.is_question_generation_enabled is not None
        else existing["enabled"]
    )
    count = (
        payload.question_generation_count
        if "question_generation_count" in payload.model_fields_set and payload.question_generation_count is not None
        else existing["question_count"]
    )
    flex["is_question_generation_enabled"] = enabled
    flex["question_generation_count"] = count
    return flex


def base_description_flex(current_flex, description: str | None) -> dict:
    flex = dict(current_flex or {})
    text = str(description or "").strip()[:2000]
    if text:
        flex["description"] = text
    else:
        flex.pop("description", None)
    return flex


def public_row(row):
    data = row.model_dump(mode="json", exclude={"flex_form", "created_by", "updated_by", "deleted_at", "deleted_by", "api_key_encrypted"})
    if isinstance(row, AiKnowledgeConnection):
        qg = connection_question_generation(row)
        data["is_question_generation_enabled"] = qg["enabled"]
        data["question_generation_count"] = qg["question_count"]
    return data


def protected_text(value, limit=2000):
    """按长度返回授权正文；原件、图片和外部资源链接仍使用独立访问入口。"""
    text = str(value or "")[:limit]
    text = re.sub(r"!\[[^\]]*\]\([^)]*\)", "[图片未开放]", text)
    text = re.sub(r"(?:https?://|resource://)[^\s<>\])]+", "[资源链接未开放]", text)
    messages, _ = redact_messages([{"role": "user", "content": text}])
    return messages[0]["content"]


def chunk_index(value):
    return value if type(value) is int and value >= 0 else None


def external_chunk_no(value):
    """引擎分块编号仅用于受控定位，不将外部地址或任意路径发布给 DSH。"""
    return value if isinstance(value, str) and re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", value) else None


async def get(session, model, item_id, user, permission, *, for_update=False):
    row = await repo.get_row(session, model, item_id, user, permission, for_update=for_update)
    if row is None:
        raise AppException("记录不存在或无权访问", status_code=404)
    return row


async def get_managed_or_contributed(session, model, item_id, user):
    permission = contribution_permission(user)
    if permission == CONTRIBUTE and AUTHORIZATION in user.permissions:
        managed = await repo.get_row(session, model, item_id, user, AUTHORIZATION)
        if managed is not None:
            return managed, AUTHORIZATION
    return await get(session, model, item_id, user, permission), permission


async def resolve_credential(binding_id, user, org_id):
    # 租户只来自认证身份；绑定查询固定在该用户的 schema，不接受页面传租户。
    with use_tenant_schema(user.tenant_schema):
        async with get_session_context() as session:
            binding = await repo.credential_binding(session, binding_id)
            if binding and binding.org_id == org_id and binding.origin:
                from .secret_store import decrypt, require_allowed_origin
                secret = await repo.credential_secret(session, binding.id, org_id)
                if secret is None:
                    raise AppException("引擎密钥尚未保存，请重新配置 WeKnora", status_code=503)
                origin = require_allowed_origin(binding.origin)
                return BoundCredential(binding.id, decrypt(secret.api_key_encrypted, user.tenant_schema, org_id, binding.id), origin, binding.weknora_tenant_no)
    if binding is None or binding.org_id != org_id:
        raise AppException("当前租户和组织未绑定此凭据，或绑定已停用", status_code=403)
    raise AppException("此连接尚未完成加密凭据配置，请在页面重新填写 API Key 并保存", status_code=503)


async def client(connection, user):
    credential = await resolve_credential(connection.credential_binding_id, user, connection.org_id)
    return WeKnoraClient(connection, credential)


async def credential_options(user):
    require(user, CONNECTION)
    with use_tenant_schema(user.tenant_schema):
        async with get_session_context() as session:
            bindings = await repo.list_rows(session, AiKnowledgeCredentialBinding, user, CONNECTION)
    return [{"id": str(row.id), "org_id": str(row.org_id), "name": row.credential_name,
             "origin": normalized_url(row.origin),
             "weknora_tenant_no": row.weknora_tenant_no}
            for row in bindings if row.is_active and row.origin]


async def connections(user):
    permission = CONNECTION if CONNECTION in user.permissions else AUTHORIZATION
    require(user, permission)
    async with get_session_context() as session:
        return [public_row(row) for row in await repo.list_rows(session, AiKnowledgeConnection, user, permission)]


def connection_model_values(payload, current):
    return {field: getattr(payload, field) if field in payload.model_fields_set else getattr(current, field, None)
            for field in CONNECTION_MODEL_OPTIONS}


def validate_connection_models(values, options):
    for field, (key, label) in CONNECTION_MODEL_OPTIONS.items():
        if values[field] and values[field] not in {item["external_no"] for item in options.get(key, [])}:
            raise AppException(f"默认{label}模型在当前 WeKnora 连接中不可用，请清空或重新选择", status_code=422)


async def write_connection(payload, user, item_id=None):
    require(user, CONNECTION)
    values = payload.model_dump(exclude={"is_question_generation_enabled", "question_generation_count"})
    values["org_id"] = resolve_write_org_id(user, payload.org_id, CONNECTION)
    credential = await resolve_credential(payload.credential_binding_id, user, values["org_id"])
    # 地址和外部空间由服务器绑定派生，客户端不再提交这些目标参数。
    values["base_url"] = normalized_url(credential.origin)
    values["weknora_tenant_no"] = credential.weknora_tenant_no
    async with get_session_context() as session:
        row = await get(session, AiKnowledgeConnection, item_id, user, CONNECTION, for_update=True) if item_id else None
        if row and row.org_id != values["org_id"]:
            raise AppException("连接所属组织不可修改，请创建新连接")
        defaults = connection_model_values(payload, row)
        values.update(defaults)
        values["flex_form"] = connection_flex_values(payload, row)
        candidate = AiKnowledgeConnection(**values)
        if any(defaults.values()):
            models = await WeKnoraClient(candidate, credential).models()
            validate_connection_models(defaults, {
                "embedding_models": [item for item in models if item["type"] == "Embedding"],
                "summary_models": [item for item in models if item["type"] == "KnowledgeQA"],
                "vision_models": [item for item in models if supports_vision(item)],
            })
        if row and any(getattr(row, key) != values[key] for key in ("base_url", "credential_binding_id", "weknora_tenant_no")):
            await repo.invalidate_connection_documents(session, row.id, user)
        row = await repo.save(session, AiKnowledgeConnection, values, user, row)
        await session.commit()
        return public_row(row)


async def apply_connection_defaults_to_bases(item_id, user):
    """按连接默认配置批量补齐已有知识库的 WeKnora 问题生成设置，并同步知识库描述缓存。"""
    require(user, CONNECTION)
    if is_model_request():
        raise AppException("批量更新知识库引擎设置仅允许管理员在 ERP 页面执行", status_code=403)
    async with get_session_context() as session:
        connection = await get(session, AiKnowledgeConnection, item_id, user, CONNECTION)
        if not connection.is_active:
            raise AppException("请先启用引擎连接", status_code=409)
        bases_list = [
            row for row in await repo.list_rows(session, KbKnowledgeBase, user, CONNECTION)
            if row.connection_id == connection.id and row.is_active
        ]
    qg = connection_question_generation(connection)
    engine = await client(connection, user)
    updated_count = 0
    skipped_count = 0
    synced_descriptions = 0
    errors = []
    description_updates: dict[UUID, str] = {}
    for base in bases_list:
        try:
            outcome = await engine.sync_question_generation(
                base.weknora_base_no,
                enabled=qg["enabled"],
                question_count=qg["question_count"],
                default_summary=connection.weknora_summary_model_no,
            )
            if outcome.get("updated"):
                updated_count += 1
            elif outcome.get("skipped_reason"):
                skipped_count += 1
            record = outcome.get("record")
            if isinstance(record, dict) and not is_personal_base(record):
                description_updates[base.id] = str(record.get("description") or "").strip()[:2000]
        except AppException as error:
            errors.append({"knowledge_base_id": str(base.id), "knowledge_base_name": base.knowledge_base_name, "message": error.message})
    if description_updates:
        async with get_session_context() as session:
            for base_id, desc in description_updates.items():
                row = await repo.get_row(session, KbKnowledgeBase, base_id, user, CONNECTION, for_update=True)
                if row is None:
                    continue
                next_flex = base_description_flex(row.flex_form, desc)
                if next_flex != (row.flex_form or {}):
                    await repo.save(session, KbKnowledgeBase, {"flex_form": next_flex}, user, row)
                    synced_descriptions += 1
            await session.commit()
    return {
        "total": len(bases_list),
        "updated": updated_count,
        "skipped": skipped_count,
        "synced_descriptions": synced_descriptions,
        "errors": errors,
        "is_question_generation_enabled": qg["enabled"],
        "question_generation_count": qg["question_count"],
    }


async def inspect_connection(item_id, user):
    require(user, CONNECTION)
    async with get_session_context() as session:
        connection = await get(session, AiKnowledgeConnection, item_id, user, CONNECTION)
    return await (await client(connection, user)).inspect()


async def bases(user, base_id=None):
    library_permission(user)
    async with get_session_context() as session:
        records = await repo.library_bases(session, user, base_id) if base_id else await repo.library_bases(session, user)
        if not records:
            return []
        base_ids = [row.id for row in records]
        managed = await repo.manageable_base_ids(session, user, base_ids=base_ids)
        remaining_ids = [base_id for base_id in base_ids if base_id not in managed]
        contributed = await repo.contributable_base_ids(session, user, base_ids=remaining_ids) if remaining_ids else set()
        return [{**public_row(row), "can_manage": row.id in managed,
                 "can_contribute": row.id in managed or row.id in contributed} for row in records]


async def material_bases(user):
    """桌面端知识库与共享协作清单：单次会话内完成可见库、投稿权限与非空协作会话聚合。"""
    from . import collaboration_repository as collab_repo
    from . import collaboration_service as collab_service

    library_permission(user)
    async with get_session_context() as session:
        records = [row for row in await repo.library_bases(session, user) if row.is_active]
        if not records:
            return []
        base_ids = [row.id for row in records]
        managed = await repo.manageable_base_ids(session, user, base_ids=base_ids)
        remaining_ids = [base_id for base_id in base_ids if base_id not in managed]
        contributed = await repo.contributable_base_ids(session, user, base_ids=remaining_ids) if remaining_ids else set()
        chats_by_base = await collab_repo.active_chats_for_bases(session, base_ids)
        items = []
        for row in records:
            chat_rows, has_more = chats_by_base.get(row.id, ([], False))
            items.append({
                "id": str(row.id),
                "knowledge_base_name": row.knowledge_base_name,
                "can_contribute": (row.id in managed or row.id in contributed) and str(row.org_id) == str(user.org_id),
                "is_review_exempt": bool(row.is_review_exempt),
                "project_id": str(row.owner_entity_id) if row.owner_key == "mini.project" and row.owner_entity_id is not None else None,
                "has_collaboration_chats": bool(chat_rows),
                "collaboration_sessions": {
                    "items": [
                        {
                            **collab_service.chat_item(chat),
                            "knowledge_base_id": str(row.id),
                            "knowledge_base_name": row.knowledge_base_name,
                        }
                        for chat in chat_rows
                    ],
                    "more": has_more,
                },
            })
        return items


async def base_options(payload, user):
    permission = contribution_permission(user)
    async with get_session_context() as session:
        records = await repo.base_options(session, user, payload)
    has_more = len(records) > payload.limit
    return {"bases": [{"knowledge_base_id": str(item_id), "knowledge_base_name": protected_text(name, 128)}
                      for item_id, name in records[:payload.limit]],
            "has_more": has_more, "next_offset": payload.offset + payload.limit if has_more else None}


async def readable_base_options(payload, user):
    require(user, READ)
    async with get_session_context() as session:
        records = await repo.readable_base_options(session, user, payload)
    has_more = len(records) > payload.limit
    return {"bases": [{"knowledge_base_id": str(item_id), "knowledge_base_name": protected_text(name, 128)}
                      for item_id, name in records[:payload.limit]],
            "has_more": has_more, "next_offset": payload.offset + payload.limit if has_more else None}


async def readable_reference_options(payload, user):
    """统一返回 @kb: 可选的知识库（含我的知识库）与知识文档（共享+个人）。"""
    from . import personal
    from .catalog import PERSONAL_PERMISSION

    can_shared = READ in user.permissions
    can_personal = payload.include_personal and (
        PERSONAL_PERMISSION in user.permissions and "knowledge" in getattr(user, "enabled_plugin_keys", ())
    )
    if not can_shared and not can_personal:
        if PERSONAL_PERMISSION in user.permissions:
            return {"bases": [], "documents": []}
        require(user, READ)

    query = payload.query.strip()
    bases: list[dict] = []
    documents: list[dict] = []

    if can_personal and not can_shared:
        has_personal, personal_docs = await personal.reference_options(user, query, payload.limit)
        if has_personal and (not query or query.lower() in "我的知识库" or query.lower() in "personal"):
            bases.append({
                "scope": "personal",
                "knowledge_base_id": "personal",
                "knowledge_base_name": "我的知识库",
            })
        documents.extend(personal_docs)
        return {"bases": bases[:payload.limit], "documents": documents[:payload.limit]}

    async with get_session_context() as session:
        if can_personal:
            has_personal, personal_docs = await personal.reference_options_in_session(session, user, query, payload.limit)
            if has_personal and (not query or query.lower() in "我的知识库" or query.lower() in "personal"):
                bases.append({
                    "scope": "personal",
                    "knowledge_base_id": "personal",
                    "knowledge_base_name": "我的知识库",
                })
            documents.extend(personal_docs)

        if can_shared:
            base_limit = max(0, payload.limit - len(bases))
            doc_limit = max(0, payload.limit - len(documents))
            if base_limit > 0 or doc_limit > 0:
                await repo.require_access_schema(session)
                await repo.require_version_schema(session)
            if base_limit > 0:
                base_payload = BaseOptionsRequest(query=query, offset=0, limit=base_limit)
                base_rows = await repo.readable_base_options(session, user, base_payload, skip_schema_check=True)
                bases.extend({
                    "scope": "shared",
                    "knowledge_base_id": str(item_id),
                    "knowledge_base_name": protected_text(name, 128),
                } for item_id, name in base_rows[:base_limit])
            if doc_limit > 0:
                doc_rows = await repo.readable_document_options(session, user, query, doc_limit, skip_schema_check=True)
                documents.extend({
                    "scope": "shared",
                    "document_id": str(doc_id),
                    "document_name": protected_text(doc_name, 256),
                    "knowledge_base_name": protected_text(base_name, 128),
                } for doc_id, doc_name, base_name in doc_rows[:doc_limit])

    return {"bases": bases[:payload.limit], "documents": documents[:payload.limit]}


async def base_catalog(item_id, user):
    require(user, AUTHORIZATION)
    async with get_session_context() as session:
        connection = await get(session, AiKnowledgeConnection, item_id, user, AUTHORIZATION)
    records = rows(await (await client(connection, user)).request("/knowledge-bases"))
    return [{"external_no": str(row["id"]), "name": str(row.get("name", ""))[:128]}
            for row in records if not is_personal_base(row)][:200]


async def write_base(payload, user):
    require(user, AUTHORIZATION)
    async with get_session_context() as session:
        connection = await get(session, AiKnowledgeConnection, payload.connection_id, user, AUTHORIZATION, for_update=True)
        if not connection.is_active:
            raise AppException("请先启用引擎连接", status_code=409)
        engine = await client(connection, user)
        engine_record = await engine.base(payload.weknora_base_no)
        if is_personal_base(engine_record):
            raise AppException("个人知识库不能关联到共享知识库", status_code=403)
        external = await engine.documents(payload.weknora_base_no)
        snapshots = directory_snapshots(external, payload.weknora_base_no)
        await enrich_directory_contents(engine, snapshots, payload.weknora_base_no)
        # 关联与首次目录同步属于同一个业务动作；远端读取失败不留空登记，
        # 关联和基线同步共同提交；基线无需审批，读取授权仍单独设置。
        row = await repo.save(session, KbKnowledgeBase, {
            **payload.model_dump(), "org_id": connection.org_id,
            "flex_form": base_description_flex(None, engine_record.get("description")),
        }, user)
        await grant_creator_management(session, row, user)
        sync = await repo.sync_documents(session, row, snapshots, user)
        await session.commit()
        return {**public_row(row), "directory_sync": sync}


async def base_models(item_id, user):
    require(user, AUTHORIZATION)
    async with get_session_context() as session:
        connection = await get(session, AiKnowledgeConnection, item_id, user, AUTHORIZATION)
    if not connection.is_active:
        raise AppException("请先启用引擎连接", status_code=409)
    from app.core.config import get_settings
    models = await (await client(connection, user)).models()
    settings = get_settings()
    defaults = {
        "Embedding": (getattr(connection, "weknora_embedding_model_no", None), settings.knowledge_position_embedding_model),
        "KnowledgeQA": (getattr(connection, "weknora_summary_model_no", None), settings.knowledge_position_summary_model),
    }
    for kind, (model_id, legacy) in defaults.items():
        matches = [row for row in models if row["type"] == kind
                   and (row["external_no"] == model_id if model_id else legacy in {row["external_no"], row["name"]})]
        if len(matches) == 1:
            matches[0]["is_default"] = True
    return models


async def create_engine_base(payload, user):
    require(user, AUTHORIZATION)
    async with get_session_context() as session:
        row = await create_engine_base_in_session(session, payload, user)
        await session.commit()
        return public_row(row)


async def create_engine_base_in_session(session, payload, user):
    """供业务创建动作复用，登记及创建人管理许可随调用方事务提交。"""
    require(user, AUTHORIZATION)
    if is_personal_base({"description": payload.description}):
        raise AppException("此描述前缀由个人知识库保留", status_code=422)
    connection = await get(session, AiKnowledgeConnection, payload.connection_id, user, AUTHORIZATION, for_update=True)
    if not connection.is_active:
        raise AppException("请先启用引擎连接", status_code=409)
    if "vision_model_no" not in payload.model_fields_set:
        payload = payload.model_copy(update={"vision_model_no": getattr(connection, "weknora_vision_model_no", None)})
    qg = connection_question_generation(connection)
    qg_updates = {}
    if "is_question_generation_enabled" not in payload.model_fields_set:
        qg_updates["is_question_generation_enabled"] = qg["enabled"]
    if "question_generation_count" not in payload.model_fields_set:
        qg_updates["question_generation_count"] = qg["question_count"]
    if qg_updates:
        payload = payload.model_copy(update=qg_updates)
    record = await (await client(connection, user)).create_base(payload)
    row = await repo.save(session, KbKnowledgeBase, {"connection_id": connection.id, "org_id": connection.org_id,
                          "weknora_base_no": record["id"], "knowledge_base_name": record["name"], "is_active": True,
                          "is_review_exempt": payload.is_review_exempt,
                          "flex_form": base_description_flex(None, record.get("description"))}, user)
    await grant_creator_management(session, row, user)
    return row


async def create_default_base_in_session(session, org_id, name, user, *, is_review_exempt=True):
    """使用组织唯一可管理连接及已有默认模型配置自动建库。"""
    from app.core.config import get_settings
    from .positions import require_manager
    from .position_lifecycle import default_base_models
    from .schemas import KnowledgeBaseCreate

    require_manager(user)
    connections = [row for row in await repo.list_rows(session, AiKnowledgeConnection, user, AUTHORIZATION)
                   if row.org_id == org_id and row.is_active]
    if len(connections) != 1:
        raise AppException("自动建库需要本组织有且仅有一个可管理的启用知识引擎连接", status_code=409)
    connection = connections[0]
    models = await (await client(connection, user)).models()
    settings = get_settings()
    return await create_engine_base_in_session(session, KnowledgeBaseCreate(
        connection_id=connection.id, knowledge_base_name=name, is_review_exempt=is_review_exempt,
        **default_base_models(models, settings, connection)), user)


async def _cleanup_orphaned_owner_base(session, owner_key, owner_entity_id, user):
    """若历史删除连接留下了指向已删连接的业务归属孤儿库，先解绑软删，避免阻断重新建库。"""
    orphaned = await repo.owner_base(session, owner_key, owner_entity_id, for_update=True, include_orphaned=True)
    if orphaned is None:
        return
    connection = await session.get(AiKnowledgeConnection, orphaned.connection_id)
    if connection is not None and connection.deleted_at is None:
        return
    await repo.save(session, KbKnowledgeBase, {"owner_key": None, "owner_entity_id": None}, user, orphaned)
    await repo.revoke(session, orphaned, user)


async def ensure_default_owner_base_in_session(session, owner_key, owner_entity_id, org_id, name, user, *,
                                               is_review_exempt=True, reuse_by_name=False):
    """调用方已锁定业务实体；已有绑定优先，可按调用方规则复用同名库。"""
    from .positions import require_manager
    require_manager(user)
    await _cleanup_orphaned_owner_base(session, owner_key, owner_entity_id, user)
    current = await repo.owner_base(session, owner_key, owner_entity_id, for_update=True)
    if current:
        current = await get(session, KbKnowledgeBase, current.id, user, AUTHORIZATION)
        if current.org_id != org_id:
            raise AppException("已绑定知识库与业务实体不属于同一组织", status_code=409)
        return current
    base = await find_manageable_base_by_name(session, org_id, name, user) if reuse_by_name else None
    if base is None:
        base = await create_default_base_in_session(session, org_id, name, user, is_review_exempt=is_review_exempt)
    await set_owner_base_in_session(session, owner_key, owner_entity_id, org_id, base.id, user)
    return base


async def find_manageable_base_by_name(session, org_id, name, user):
    matches = await repo.manageable_bases_by_name(session, user, org_id, name)
    if len(matches) > 1:
        raise AppException("本组织有多个同名知识库，请核对后手动选择", status_code=409)
    return matches[0] if matches else None


async def owner_base_configuration(session, owner_key, owner_entity_id, org_id, user):
    """所属模块已校验实体的维护权限和范围；返回可管理库及当前绑定。"""
    from .positions import require_manager
    require_manager(user)
    current = await repo.owner_base(session, owner_key, owner_entity_id)
    if current:
        await get(session, KbKnowledgeBase, current.id, user, AUTHORIZATION)
    bases = await repo.manageable_owner_bases(session, user, org_id, owner_key, owner_entity_id)
    if current and all(base.id != current.id for base in bases):
        bases.append(current)
    return {"knowledge_base_id": str(current.id) if current else None,
            "bases": [{"id": str(base.id), "name": base.knowledge_base_name,
                       "is_review_exempt": base.is_review_exempt} for base in bases]}


async def set_base_review_exempt_in_session(session, base, user, is_review_exempt):
    """调用方已按知识库管理权限锁定目标库。"""
    if is_review_exempt is not None and base.is_review_exempt != is_review_exempt:
        await repo.save(session, KbKnowledgeBase, {"is_review_exempt": is_review_exempt}, user, base)


async def set_owner_base_in_session(session, owner_key, owner_entity_id, org_id, base_id, user, *, is_review_exempt=None):
    """所属业务须先锁定并校验实体；绑定后的读取资格由业务提供器判定。"""
    from .positions import require_manager
    from .position_repository import base_binding
    require_manager(user)
    await _cleanup_orphaned_owner_base(session, owner_key, owner_entity_id, user)
    current = await repo.owner_base(session, owner_key, owner_entity_id, for_update=True)
    if current:
        await get(session, KbKnowledgeBase, current.id, user, AUTHORIZATION, for_update=True)
    base = await get(session, KbKnowledgeBase, base_id, user, AUTHORIZATION, for_update=True) if base_id else None
    if current and base and current.id == base.id and base.org_id == org_id:
        await set_base_review_exempt_in_session(session, base, user, is_review_exempt)
        return
    if base:
        if base.org_id != org_id or not base.is_active:
            raise AppException("绑定知识库必须启用且与业务实体属于同一组织", status_code=422)
        if (base.owner_key and (base.owner_key, base.owner_entity_id) != (owner_key, owner_entity_id)) or await base_binding(session, base.id):
            raise AppException("该知识库已绑定其他业务实体或岗位，请选择独立知识库", status_code=409)
    if current and (not base or current.id != base.id):
        await repo.save(session, KbKnowledgeBase, {"owner_key": None, "owner_entity_id": None}, user, current)
    if base:
        await repo.save(session, KbKnowledgeBase, {"owner_key": owner_key, "owner_entity_id": owner_entity_id}, user, base)
        await set_base_review_exempt_in_session(session, base, user, is_review_exempt)


async def require_owner_org_in_session(session, owner_key, owner_entity_id, org_id):
    base = await repo.owner_base(session, owner_key, owner_entity_id)
    if base and base.org_id != org_id:
        raise AppException("业务实体已绑定知识库，请先解除绑定再修改所属组织", status_code=409)


async def release_owner_base_in_session(session, owner_key, owner_entity_id, user):
    """所属业务删除实体后解除来源关系，保留知识库和文档；调用方负责删除权限。"""
    base = await repo.owner_base(session, owner_key, owner_entity_id, for_update=True)
    if base:
        await repo.save(session, KbKnowledgeBase, {"owner_key": None, "owner_entity_id": None}, user, base)


async def grant_creator_management(session, base, user):
    """登记创建人的管理许可，供权限设置页面展示。"""
    await repo.save(session, KbBaseGrant, {"org_id": base.org_id, "knowledge_base_id": base.id,
        "operation_key": "manage", "user_id": user.user_id, "is_active": True}, user)


async def base_editor(item_id, user):
    require(user, AUTHORIZATION)
    async with get_session_context() as session:
        base = await get(session, KbKnowledgeBase, item_id, user, AUTHORIZATION)
        connection = await get(session, AiKnowledgeConnection, base.connection_id, user, AUTHORIZATION)
    engine = await client(connection, user)
    record = await engine.base(base.weknora_base_no)
    vision_config = record.get("vlm_config") or {}
    return {"knowledge_base_name": record.get("name", ""), "description": record.get("description", ""),
            "embedding_model_no": record.get("embedding_model_id") or "",
            "summary_model_no": record.get("summary_model_id") or "",
            "vision_model_no": (vision_config.get("model_id") or "") if vision_config.get("enabled") else "",
            "is_vision_enabled": vision_config.get("enabled") is True,
            "default_vision_model_no": None if vision_config.get("model_name") else connection.weknora_vision_model_no,
            "can_change_embedding": not record.get("embedding_model_id") or not await engine.base_has_documents(base.weknora_base_no),
            "is_active": base.is_active, "is_review_exempt": base.is_review_exempt,
            "source_hash_snapshot": base_snapshot(record)}


async def edit_base(item_id, payload, user):
    from .publication import resume_waiting_images

    require(user, AUTHORIZATION)
    if is_personal_base({"description": payload.description}):
        raise AppException("此描述前缀由个人知识库保留", status_code=422)
    async with get_session_context() as session:
        base = await get(session, KbKnowledgeBase, item_id, user, AUTHORIZATION)
        connection = await get(session, AiKnowledgeConnection, base.connection_id, user, AUTHORIZATION, for_update=True)
        base = await get(session, KbKnowledgeBase, item_id, user, AUTHORIZATION, for_update=True)
        if not connection.is_active or base.connection_id != connection.id:
            raise AppException("引擎连接已停用或变化，请刷新后重试", status_code=409)
        updated = await (await client(connection, user)).edit_base(base.weknora_base_no, payload)
        desc = updated.get("description") if isinstance(updated, dict) else payload.description
        next_flex = base_description_flex(base.flex_form, desc)
        values = {"knowledge_base_name": payload.knowledge_base_name,
                  "is_active": base.is_active if payload.is_active is None else payload.is_active,
                  "is_review_exempt": base.is_review_exempt if payload.is_review_exempt is None else payload.is_review_exempt,
                  "flex_form": next_flex}
        # 单纯修改视觉模型不改变 ERP 库快照，允许已排队任务沿用原版本。
        row = await repo.save(session, KbKnowledgeBase, values, user, base) if any(
            getattr(base, key) != value for key, value in values.items()) else base
        if row.is_active and (payload.is_vision_enabled is True or payload.vision_model_no):
            await resume_waiting_images(session, row.id, updated)
        await session.commit()
        return public_row(row)


def directory_snapshots(external, base_no):
    """首次关联与后续同步复用相同的来源校验，不信任上游跨库或重复记录。"""
    snapshots = []
    seen = set()
    for row in external:
        external_no = row.get("id")
        if (not isinstance(external_no, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", external_no)
                or row.get("knowledge_base_id") != base_no or external_no in seen):
            raise AppException("知识引擎文档目录来源无效", status_code=502)
        seen.add(external_no)
        name = row.get("file_name") if row.get("type") == "file" else row.get("title")
        snapshots.append({"weknora_knowledge_no": external_no,
                          "document_name": str(name or row.get("title") or row.get("file_name") or external_no)[:256],
                          "source_hash_snapshot": source_snapshot(row), "source_kind_key": row.get("type"),
                          "is_source_ready": row.get("parse_status") == "completed" and row.get("enable_status") == "enabled"})
    return snapshots


async def enrich_directory_contents(engine, snapshots, base_no):
    """首次同步纳管在线原文；文件来源仍只登记原件映射。"""
    manuals = [row for row in snapshots if row.get("source_kind_key") == "manual" and row.get("is_source_ready")]
    if not manuals:
        return
    metadata = await engine.document_metadata({row["weknora_knowledge_no"]: base_no for row in manuals})
    for snapshot in manuals:
        record = metadata.get(snapshot["weknora_knowledge_no"])
        if record is None or source_snapshot(record) != snapshot["source_hash_snapshot"]:
            raise AppException("同步期间文档来源发生变化，请重新同步", status_code=409)
        snapshot["content"] = engine.manual_content(record)


async def sync_base(item_id, user):
    require(user, AUTHORIZATION)
    async with get_session_context() as session:
        base = await get(session, KbKnowledgeBase, item_id, user, AUTHORIZATION)
        connection = await get(session, AiKnowledgeConnection, base.connection_id, user, AUTHORIZATION)
        before = connection.updated_at
    engine = await client(connection, user)
    external = await engine.documents(base.weknora_base_no)
    snapshots = directory_snapshots(external, base.weknora_base_no)
    await enrich_directory_contents(engine, snapshots, base.weknora_base_no)
    async with get_session_context() as session:
        base = await get(session, KbKnowledgeBase, item_id, user, AUTHORIZATION)
        fresh = await get(session, AiKnowledgeConnection, base.connection_id, user, AUTHORIZATION, for_update=True)
        if fresh.id != connection.id or fresh.updated_at != before:
            raise AppException("同步期间连接已修改，请重新同步", status_code=409)
        result = await repo.sync_documents(session, base, snapshots, user)
        await session.commit()
        return result


def _latest_updater_id(document, history):
    if history:
        latest = history[0]
        actor_id = (
            getattr(latest, "updated_by", None)
            or getattr(latest, "created_by", None)
            or getattr(latest, "publish_requested_by", None)
        )
        if actor_id is not None:
            return actor_id
    return document.updated_by or document.created_by


async def documents(
    user,
    base_id=None,
    *,
    query="",
    offset=0,
    limit=200,
    folder_id=None,
    include_engine_metadata=True,
    include_read_access=True,
):
    library_permission(user)
    async with get_session_context() as session:
        await repo.require_access_schema(session)
        folder_filter = {} if folder_id is None else {"folder_id": folder_id}
        records = await repo.management_documents(session, user, base_id, query=query, offset=offset, limit=limit, **folder_filter)
        if not records:
            return []
        doc_ids = [row[0].id for row in records]
        writable_ids = await repo.writable_document_ids(session, user, doc_ids)
        versions = await repo.version_summaries(session, doc_ids)
        # 只读访问不返回待发布版本及其他人员的授权明细。
        versions = [version for version in versions if version.document_id in writable_ids or version.status_code == "published"]
        read_access = (
            await read_access_summaries(session, [row[0] for row in records if row[0].id in writable_ids])
            if include_read_access else {}
        )
        by_document = defaultdict(list)
        for version in versions:
            by_document[version.document_id].append(version)
        # 创建人与最新更新人仅用于人工列表展示，不进入模型上下文。
        updater_ids_by_doc = {
            document.id: _latest_updater_id(document, by_document[document.id])
            for document, _base, _connection in records
        }
        if is_model_request():
            audit_names = {}
            updater_avatars = {}
            deletion_status = {
                document.id: {"can_delete": False, "delete_unavailable_reason": "删除知识文档仅允许人工在 ERP 办理"}
                for document, _base, _connection in records
            }
        else:
            actor_ids = {row[0].created_by for row in records if row[0].created_by}
            actor_ids.update(uid for uid in updater_ids_by_doc.values() if uid)
            audit_names = await repo.audit_user_names(session, actor_ids)
            updater_uid_set = {uid for uid in updater_ids_by_doc.values() if uid}
            updater_avatars = await avatar_service.urls_for_users(session, {uid: None for uid in updater_uid_set})
            has_write_perm = bool({AUTHORIZATION, CONTRIBUTE}.intersection(user.permissions))
            deletable_ids = await repo.deletable_document_ids(session, user, doc_ids) if has_write_perm else set()
            deletion_status = {}
            for document, _base, _connection in records:
                if document.id not in deletable_ids:
                    reason = (
                        "缺少知识文档维护权限" if not has_write_perm
                        else "文档不在你的删除范围内。你可以删除自己创建且仍有维护权限的文档"
                    )
                else:
                    reason = await document_deletion_reason(session, document, by_document[document.id], user)
                deletion_status[document.id] = {"can_delete": not reason, "delete_unavailable_reason": reason}
    groups = defaultdict(list)
    for record in records:
        groups[record[2].id, record[1].weknora_base_no].append(record)
    result = []
    for group in groups.values():
        reason = ""
        metadata = {}
        metadata_targets = {
            document.weknora_knowledge_no: base.weknora_base_no
            for document, base, _ in group
            if document.weknora_knowledge_no and (include_engine_metadata or not by_document[document.id])
        }
        if metadata_targets:
            try:
                engine = await client(group[0][2], user)
                metadata = await engine.document_metadata(metadata_targets)
            except AppException:
                reason = "未能核实引擎来源，编辑已关闭，请检查连接后刷新"
        for document, base, connection in group:
            remote = metadata.get(document.weknora_knowledge_no, {})
            engine_status = "unpublished"
            if document.weknora_knowledge_no:
                if reason:
                    engine_status = "unknown"
                elif not remote:
                    engine_status = "missing"
                elif (remote.get("knowledge_base_id") != base.weknora_base_no
                      or remote.get("parse_status") != "completed" or remote.get("enable_status") != "enabled"):
                    engine_status = "unavailable"
                else:
                    engine_status = "ready"
            history = by_document[document.id]
            can_write_base = (
                document.id in writable_ids
                and getattr(base, "org_id", None) == getattr(user, "org_id", None)
                and bool(getattr(base, "is_active", True))
            )
            if history:
                latest = history[0]
                published = next((row for row in history if row.status_code == "published"), None)
                replace = None
                if can_write_base:
                    from .governance import document_replace_status
                    replace = document_replace_status(document, latest, user.user_id, check_filename_ext=False)
                result.append({**public_row(document), "engine_status": engine_status, "document_type": latest.source_kind_key,
                               "can_edit": document.id in writable_ids and not document.owner_key and latest.source_kind_key == "manual" and latest.status_code not in {"generated", "review", "approved"},
                               "edit_unavailable_reason": "业务生成文档只读，请在业务页面重新生成" if document.owner_key else "",
                               "can_replace": bool(replace["can_revise"]) if replace is not None else False,
                               "replace_unavailable_reason": (replace["conflict_reason"] or "") if replace is not None else "",
                               "base_source_hash_snapshot": replace["base_source_hash_snapshot"] if replace is not None else "",
                               "latest_version_id": str(latest.id), "latest_version_no": latest.version_no,
                               "is_engine_baseline": latest.is_engine_baseline,
                               "version_status_code": latest.status_code, "publish_status_code": latest.publish_status_code,
                               "published_version_id": str(published.id) if published else None,
                               "published_version_no": published.version_no if published else None})
                continue
            source_matches = remote.get("knowledge_base_id") == base.weknora_base_no
            kind = remote.get("type") if source_matches else "unknown"
            kind = kind if kind in {"file", "manual", "url"} else "unknown"
            fresh = source_matches and source_snapshot(remote) == document.source_hash_snapshot
            can_edit = (kind == "manual" and fresh and connection.is_active
                        and remote.get("parse_status") not in {"pending", "processing", "running", "finalizing"})
            can_replace = (can_write_base and not document.owner_key and kind in {"file", "manual"} and fresh
                           and connection.is_active and remote.get("parse_status") not in {"pending", "processing", "running", "finalizing"})
            replace_reason = ""
            if can_write_base and not can_replace:
                replace_reason = (
                    "业务生成文档不支持替换原件" if document.owner_key else
                    reason or (
                        "该来源不支持上传覆盖" if kind not in {"file", "manual"} else
                        "来源已变化或正在处理，请同步后重试"
                    )
                )
            name = document.document_name
            if kind == "file" and isinstance(remote.get("file_name"), str):
                name = remote["file_name"][:256]
            result.append({**public_row(document), "engine_status": engine_status, "is_active": False, "is_model_safe": False, "document_name": name, "document_type": kind,
                           "can_edit": document.id in writable_ids and can_edit, "edit_unavailable_reason": reason or (
                               "仅在线 Markdown 支持编辑" if kind != "manual" else
                               "来源已变化或正在处理，请同步后重试" if not can_edit else ""),
                           "can_replace": can_replace, "replace_unavailable_reason": replace_reason,
                           "base_source_hash_snapshot": (document.source_hash_snapshot or "") if can_replace else ""})
    base_names = {str(document.id): base.knowledge_base_name for document, base, _connection in records}
    items = {row["id"]: {**row, "knowledge_base_name": base_names[row["id"]], "read_access": read_access.get(row["id"]), "can_contribute": UUID(row["id"]) in writable_ids,
                         **deletion_status[UUID(row["id"])]} for row in result}
    if not is_model_request():
        for document, _base, _connection in records:
            item = items[str(document.id)]
            item["created_by_name"] = audit_names.get(document.created_by)
            updater_id = updater_ids_by_doc.get(document.id)
            item["updated_by_name"] = audit_names.get(updater_id) if updater_id else None
            item["updated_by_avatar_url"] = (
                updater_avatars.get(updater_id)
                or (getattr(user, "avatar_url", None) if updater_id == user.user_id else None)
            ) if updater_id else None
    return [items[str(document.id)] for document, _base, _connection in records]


async def document_page(
    user,
    base_id,
    query,
    page,
    page_size,
    *,
    folder_id=None,
    include_engine_metadata=True,
    include_read_access=True,
):
    library_permission(user)
    if folder_id not in (None, "root") and base_id is None:
        raise AppException("筛选文件夹前请选择知识库", status_code=422)
    folder_filter = {} if folder_id is None else {"folder_id": folder_id}
    if page == 1:
        items = await documents(
            user,
            base_id,
            query=query,
            offset=0,
            limit=page_size,
            include_engine_metadata=include_engine_metadata,
            include_read_access=include_read_access,
            **folder_filter,
        )
        if len(items) < page_size:
            return {"items": items, "total": len(items)}
        async with get_session_context() as session:
            await repo.require_access_schema(session)
            total = await repo.management_document_count(session, user, base_id, query, **folder_filter)
        return {"items": items, "total": total}
    async with get_session_context() as session:
        await repo.require_access_schema(session)
        total = await repo.management_document_count(session, user, base_id, query, **folder_filter)
    if total == 0:
        return {"items": [], "total": 0}
    items = await documents(
        user,
        base_id,
        query=query,
        offset=(page - 1) * page_size,
        limit=page_size,
        include_engine_metadata=include_engine_metadata,
        include_read_access=include_read_access,
        **folder_filter,
    )
    return {"items": items, "total": total}


async def _can_read_original(session, user, document_id):
    if is_model_request() or "knowledge" not in user.enabled_plugin_keys or not {AUTHORIZATION, CONTRIBUTE}.intersection(user.permissions):
        return False
    return await repo.human_can_read(session, document_id, user)


register_file_access("kb_document", _can_read_original)


async def create_document(base_id, payload, user, *, from_file=False):
    from .governance import create_document as create_draft
    return await create_draft(base_id, payload, user, from_file=from_file)


async def update_document(item_id, payload, user):
    require(user, AUTHORIZATION)
    async with get_session_context() as session:
        document = await get(session, KbDocument, item_id, user, AUTHORIZATION)
        base = await get(session, KbKnowledgeBase, document.knowledge_base_id, user, AUTHORIZATION)
        connection = await get(session, AiKnowledgeConnection, base.connection_id, user, AUTHORIZATION)
    if payload.is_active:
        async with get_session_context() as session:
            history = await repo.version_history(session, [document.id])
            if not any(row.status_code == "published" and row.weknora_knowledge_no == document.weknora_knowledge_no for row in history):
                raise AppException("请先同步引擎生效基线，或完成 ERP 修订的审核发布", status_code=409)
        await (await client(connection, user)).verify_sources({document.weknora_knowledge_no: (base.weknora_base_no, document.source_hash_snapshot)})
    async with get_session_context() as session:
        current_connection = await get(session, AiKnowledgeConnection, connection.id, user, AUTHORIZATION, for_update=True)
        if current_connection.updated_at != connection.updated_at:
            raise AppException("确认期间连接已变化，请刷新后重新确认", status_code=409)
        fresh = await get(session, KbDocument, item_id, user, AUTHORIZATION)
        if fresh.source_hash_snapshot != document.source_hash_snapshot:
            raise AppException("文档已被重新同步，请刷新后确认", status_code=409)
        row = await repo.save(session, KbDocument, payload.model_dump(), user, fresh)
        await session.commit()
        return public_row(row)


async def document_editor(item_id, user):
    from .governance import editor
    return await editor(item_id, user)


async def document_metadata(item_id, user):
    async with get_session_context() as session:
        document, _ = await get_managed_or_contributed(session, KbDocument, item_id, user)
        versions = await repo.version_summaries(session, [document.id])
        latest = versions[0] if versions else None
        return {**public_row(document), "document_type": latest.source_kind_key if latest else "unknown",
                **await document_deletion_status(session, document, versions, user),
                "can_edit": bool(not document.owner_key and latest and latest.source_kind_key == "manual" and latest.status_code not in {"generated", "review", "approved"})}


async def edit_document(item_id, payload, user):
    from .governance import save_draft
    return await save_draft(item_id, payload, user)


async def grant_target(session, payload, user, *, for_update=False):
    """管理端写入也核实文档、库与连接范围，不能凭一个 UUID 跨范围授权。"""
    document = None
    if getattr(payload, "document_id", None) is not None:
        document = await get(session, KbDocument, payload.document_id, user, AUTHORIZATION, for_update=for_update)
    base_id = document.knowledge_base_id if document else payload.knowledge_base_id
    base = await get(session, KbKnowledgeBase, base_id, user, AUTHORIZATION, for_update=for_update and document is None)
    connection = await get(session, AiKnowledgeConnection, base.connection_id, user, AUTHORIZATION)
    if base.org_id != connection.org_id or (document and document.org_id != base.org_id):
        raise AppException("知识文档、知识库与连接的组织不一致", status_code=409)
    return document, base


async def grants(user, document_id=None, knowledge_base_id=None):
    from types import SimpleNamespace
    require(user, AUTHORIZATION)
    if (document_id is None) == (knowledge_base_id is None):
        raise AppException("请选择一份文档或一个知识库")
    async with get_session_context() as session:
        await repo.require_access_schema(session)
        document, base = await grant_target(session, SimpleNamespace(document_id=document_id, knowledge_base_id=knowledge_base_id), user)
        records = await repo.management_grants(session, user, document=document, base=base)
        return [{**public_row(row), "is_inherited": document is not None and row.knowledge_base_id is not None} for row in records]


async def read_access_summaries(session, documents):
    summaries = {str(document.id): {
        "document_id": str(document.id), "is_base_permissions_inherited": document.is_base_permissions_inherited,
        "has_read_grants": False, "subjects": [],
    } for document in documents}
    for document_id, user_id, role_id, department_id, base_id, name in await repo.read_audience_rows(session, [row.id for row in documents]):
        summary = summaries[str(document_id)]
        summary["has_read_grants"] = True
        summary["subjects"].append({"subject_type": "user" if user_id else "role" if role_id else "department",
                                    "subject_id": str(user_id or role_id or department_id), "subject_name": name or "未命名对象",
                                    "grant_source": "base" if base_id else "document"})
    if documents:
        for document_id, user_id, name in await repo.creator_audience_rows(session, [row.id for row in documents]):
            summary = summaries[str(document_id)]
            summary["has_read_grants"] = True
            summary["subjects"].append({"subject_type": "user", "subject_id": str(user_id),
                                        "subject_name": name, "grant_source": "creator"})
        for document_id, position_id, name in await repo.position_audience_rows(session, [row.id for row in documents]):
            summary = summaries[str(document_id)]
            summary["has_read_grants"] = True
            summary["subjects"].append({"subject_type": "position", "subject_id": str(position_id),
                "subject_name": name, "grant_source": "base"})
    return summaries


async def document_read_access(document_id, user):
    from .position_repository import requires_review
    if is_model_request():
        raise AppException("读取对象详情仅供 ERP 人工管理界面查看", status_code=403)
    async with get_session_context() as session:
        await repo.require_access_schema(session)
        document, permission = await get_managed_or_contributed(session, KbDocument, document_id, user)
        base = await get(session, KbKnowledgeBase, document.knowledge_base_id, user, permission)
        return {**(await read_access_summaries(session, [document]))[str(document.id)],
                "requires_review": await requires_review(session, document, base)}


async def require_read_audience(session, document):
    await repo.require_access_schema(session)
    summary = (await read_access_summaries(session, [document]))[str(document.id)]
    if not summary["has_read_grants"]:
        raise AppException("尚未配置有效的读取对象，请先设置整库读取授权或文档直接授权", status_code=409)
    return summary


async def write_grant(payload, user):
    require(user, AUTHORIZATION)
    async with get_session_context() as session:
        await repo.require_access_schema(session)
        document, base = await grant_target(session, payload, user, for_update=True)
        if getattr(base, "owner_key", None) == "mini.finance":
            raise AppException("财务知识库仅按本组织财务权限开放", 409)
        if getattr(base, "owner_key", None) == "mini.project":
            raise AppException("项目关联知识库的成员权限请在项目设置中管理", status_code=409)
        if not await repo.grant_subject_exists(session, payload, user):
            raise AppException("授权用户或角色不存在、已停用或不在管理范围内", status_code=404)
        row = await repo.find_grant(session, payload)
        row = await repo.save(session, KbReadGrant, {**payload.model_dump(), "org_id": base.org_id, "is_active": True}, user, row)
        await session.commit()
        return public_row(row)


async def batch_grants(payload, user):
    from .schemas import GrantWrite
    require(user, AUTHORIZATION)
    async with get_session_context() as session:
        await repo.require_access_schema(session)
        if payload.knowledge_base_id is not None:
            _document, base = await grant_target(session, payload, user, for_update=True)
            targets = [(None, base)]
        else:
            records = await repo.managed_documents_by_ids(session, user, payload.document_ids)
            if len(records) != len(payload.document_ids):
                raise AppException("所选文档已删除或不在管理范围内，请刷新后重试", status_code=404)
            targets = [(document, base) for document, base, _connection in records]
        if any(getattr(base, "owner_key", None) == "mini.finance" for _, base in targets):
            raise AppException("财务知识库仅按本组织财务权限开放", 409)
        if any(getattr(base, "owner_key", None) == "mini.project" for _, base in targets):
            raise AppException("项目关联知识库的成员权限请在项目设置中管理", status_code=409)
        subjects = ([{"user_id": item} for item in payload.user_ids] + [{"role_id": item} for item in payload.role_ids]
                    + [{"department_id": item} for item in payload.department_ids])
        if payload.action == "grant":
            for subject in subjects:
                document, base = targets[0]
                check = GrantWrite(document_id=document.id, **subject) if document else GrantWrite(knowledge_base_id=base.id, **subject)
                if not await repo.grant_subject_exists(session, check, user):
                    raise AppException("授权用户或角色不存在、已停用或不在管理范围内", status_code=404)
        changed = 0
        # 整批先校验再写入，同一事务提交；重复授权和重复撤销均幂等。
        for document, base in targets:
            for subject in subjects:
                grant = GrantWrite(document_id=document.id, **subject) if document else GrantWrite(knowledge_base_id=base.id, **subject)
                row = await repo.find_grant(session, grant)
                if payload.action == "grant":
                    if row is None or not row.is_active:
                        await repo.save(session, KbReadGrant, {**grant.model_dump(), "org_id": base.org_id, "is_active": True}, user, row)
                        changed += 1
                elif row is not None:
                    await repo.revoke(session, row, user)
                    changed += 1
        await session.commit()
        return {"document_count": len(payload.document_ids), "changed_count": changed}


async def set_document_inheritance(payload, user):
    require(user, AUTHORIZATION)
    ids = list(dict.fromkeys(payload.document_ids))
    async with get_session_context() as session:
        await repo.require_access_schema(session)
        records = await repo.managed_documents_by_ids(session, user, ids)
        if len(records) != len(ids):
            raise AppException("所选文档已删除或不在管理范围内，请刷新后重试", status_code=404)
        for document, _base, _connection in records:
            await repo.save(session, KbDocument, {"is_base_permissions_inherited": payload.is_base_permissions_inherited}, user, document)
        await session.commit()
        return {"document_count": len(records)}


async def document_deletion_reason(session, document, versions, user):
    if any(version.document_id == document.id and version.status_code in {"review", "approved"} for version in versions):
        return "文档正在审核或发布，请先撤回审核或处理发布任务再删除"
    return await business_scope.deletion_unavailable_reason(session, user, document)


async def document_for_deletion(session, document_id, user, *, for_update=False):
    contribution_permission(user)
    if AUTHORIZATION in user.permissions:
        try:
            document = await get(session, KbDocument, document_id, user, AUTHORIZATION, for_update=for_update)
            return document, AUTHORIZATION
        except AppException as error:
            if error.status_code not in {403, 404}:
                raise
    if CONTRIBUTE in user.permissions:
        document = await repo.owned_document_for_deletion(
            session, user, document_id, for_update=for_update,
        )
        if document is not None:
            return document, CONTRIBUTE
    raise AppException("文档不在你的删除范围内。你可以删除自己创建且仍有维护权限的文档", status_code=403)


async def document_deletion_status(session, document, versions, user):
    reason = ""
    if is_model_request():
        reason = "删除知识文档仅允许人工在 ERP 办理"
    else:
        try:
            await document_for_deletion(session, document.id, user)
        except AppException as error:
            if error.status_code not in {403, 404}:
                raise
            reason = ("缺少知识文档维护权限" if not {AUTHORIZATION, CONTRIBUTE}.intersection(user.permissions)
                      else "文档不在你的删除范围内。你可以删除自己创建且仍有维护权限的文档")
        if not reason:
            reason = await document_deletion_reason(session, document, versions, user)
    return {"can_delete": not reason, "delete_unavailable_reason": reason}


async def validate_documents_for_deletion(session, documents, user):
    # 全量检查历史版本，避免遗漏待审版本和旧原件。
    versions = await repo.version_history(session, [document.id for document in documents], limit=None)
    versions_by_document = defaultdict(list)
    for version in versions:
        versions_by_document[version.document_id].append(version)
    for document in documents:
        reason = await document_deletion_reason(session, document, versions_by_document[document.id], user)
        if reason:
            raise AppException(reason, status_code=409)
    return versions


async def remove_document_copies(session, base, connection, documents, versions, user):
    external_nos = {version.weknora_knowledge_no for version in versions if version.weknora_knowledge_no}
    external_nos.update(document.weknora_knowledge_no for document in documents if document.weknora_knowledge_no)
    if external_nos:
        engine = await client(connection, user)
        for external_no in sorted(external_nos):
            await engine.delete_document(external_no, base.weknora_base_no)
    for document in documents:
        await repo.revoke(session, document, user)


async def remove(item_id, user, model, permission):
    if model is not KbDocument:
        require(user, permission)
    if model in {KbDocument, KbKnowledgeBase} and is_model_request():
        raise AppException("删除知识文档或知识库仅允许人工在 ERP 办理", status_code=403)
    removed_personal_files = []
    async with get_session_context() as session:
        if model is KbReadGrant:
            await repo.require_access_schema(session)
        if model is KbDocument:
            row, permission = await document_for_deletion(session, item_id, user, for_update=True)
        else:
            row = await get(session, model, item_id, user, permission, for_update=model is KbKnowledgeBase)
        removed_personal_files = await remove_in_session(session, row, user, model, permission) or []
        await session.commit()
    for attachment in removed_personal_files:
        try:
            await file_service.delete_storage_object(attachment)
        except Exception as error:
            import logging
            logging.getLogger(__name__).warning("清理已删连接的个人知识库存储对象失败 (%s): %s", attachment.id, type(error).__name__)


async def remove_in_session(session, row, user, model, permission):
    """供岗位同步复用整库删除校验；事务由调用方提交。"""
    removed_personal_files = []
    if model is KbDocument:
        base = await get(session, KbKnowledgeBase, row.knowledge_base_id, user, permission)
        versions = await validate_documents_for_deletion(session, [row], user)
        connection = await get(session, AiKnowledgeConnection, base.connection_id, user, permission)
        await remove_document_copies(session, base, connection, [row], versions, user)
        return removed_personal_files
    if model is KbKnowledgeBase:
        documents = await repo.base_documents_for_deletion(session, row.id)
        await validate_documents_for_deletion(session, documents, user)
        connection = await get(session, AiKnowledgeConnection, row.connection_id, user, permission)
        engine = await client(connection, user)
        await engine.delete_base(row.weknora_base_no)
        for document in documents:
            await repo.revoke(session, document, user)
    if model is AiKnowledgeConnection:
        from . import personal_repository as personal_repo

        # 删除引擎连接只清理 ERP 侧企业库与个人库登记，不删除 WeKnora 远端数据。
        bases_to_clean, bindings_to_clean, docs_to_clean = await repo.connection_cleanup_records(session, row.id)
        for binding in bindings_to_clean:
            await repo.revoke(session, binding, user)
        for document in docs_to_clean:
            await repo.revoke(session, document, user)
        for base in bases_to_clean:
            if base.owner_key is not None or base.owner_entity_id is not None:
                await repo.save(session, KbKnowledgeBase, {"owner_key": None, "owner_entity_id": None}, user, base)
            await repo.revoke(session, base, user)
        other_active = [
            item for item in await personal_repo.active_connections(session, row.org_id)
            if item.id != row.id
        ]
        removed_personal_files = await personal_repo.cleanup_connection_personal_data(
            session, row.org_id, row.id, cleanup_untagged=not other_active,
        )
    if model is KbReadGrant:
        await grant_target(session, row, user, for_update=True)
    await repo.revoke(session, row, user)
    return removed_personal_files


async def subjects(user):
    require(user, AUTHORIZATION)
    async with get_session_context() as session:
        return await repo.subject_options(session, user)


async def base_business_members(item_id, user):
    """返回由业务实体（如项目协作）动态关联的成员及对应权限，不复制写入授权表。"""
    require(user, AUTHORIZATION)
    if is_model_request():
        raise AppException("知识库业务关联成员仅支持人工查看", status_code=403)
    async with get_session_context() as session:
        await repo.require_access_schema(session)
        base = await get(session, KbKnowledgeBase, item_id, user, AUTHORIZATION)
        owner_key = getattr(base, "owner_key", None)
        managed_by_owner = owner_key in business_scope.EXCLUSIVE_OWNERS
        if not base.is_active or not owner_key:
            return {"is_managed_by_owner": managed_by_owner, "owner_key": owner_key, "members": []}
        provider = business_scope.providers("BASE_MEMBER_DETAILS").get(owner_key)
        members = await provider(session, user, base) if provider is not None else []
        return {"is_managed_by_owner": managed_by_owner, "owner_key": owner_key, "members": members}


async def verify_managed_content(engine, records):
    managed = [record for record in records if record[0].is_managed_markdown]
    if not managed:
        return
    async with get_session_context() as session:
        approved = await repo.published_contents(session, [row[0].id for row in managed])
    metadata = await engine.document_metadata({document.weknora_knowledge_no: base.weknora_base_no
                                               for document, base, _ in managed})
    changed = []
    for document, base, _connection in managed:
        version = approved.get(document.id)
        record = metadata.get(document.weknora_knowledge_no, {})
        if (not version or version.content is None or record.get("knowledge_base_id") != base.weknora_base_no
                or record.get("type") != "manual" or record.get("title") != version.document_name
                or engine.manual_content(record) != version.content):
            changed.append(document.id)
    if changed:
        async with get_session_context() as session:
            for document_id in changed:
                await repo.mark_external_change(session, document_id)
            await session.commit()
        raise AppException("纳管文档发生外部变更，请管理员核对并提交审核，当前内容暂不可查询", status_code=409)


async def authorized_rows(user, document_ids=None, knowledge_base_ids=None, *, human_preview=False):
    require(user, READ)
    async with get_session_context() as session:
        records = await repo.readable_documents(session, user, document_ids, knowledge_base_ids,
                                                include_creator=not is_model_request(), human_preview=human_preview)
    return records


async def search(payload, user):
    from . import personal

    include_personal = bool(getattr(payload, "include_personal", False))
    personal_file_ids = getattr(payload, "personal_file_ids", None)
    reference_union = bool(getattr(payload, "reference_union", False))
    wants_personal = include_personal or personal_file_ids is not None
    explicit_shared = payload.document_ids is not None or payload.knowledge_base_ids is not None
    wants_shared = explicit_shared or not wants_personal

    records = []
    if wants_shared:
        if READ in user.permissions:
            if reference_union and payload.document_ids is not None and payload.knowledge_base_ids is not None:
                by_doc = {}
                for record in await authorized_rows(user, knowledge_base_ids=payload.knowledge_base_ids):
                    by_doc[record[0].id] = record
                for record in await authorized_rows(user, document_ids=payload.document_ids):
                    by_doc[record[0].id] = record
                records = list(by_doc.values())
            else:
                records = await authorized_rows(user, payload.document_ids, payload.knowledge_base_ids)
        elif not wants_personal:
            require(user, READ)

    results, diagnostics = [], []
    if records:
        groups = defaultdict(list)
        for record in records:
            groups[record[2].id].append(record)
        if len(groups) > 5:
            raise AppException("本次涉及引擎连接过多，请缩小文档范围")
        for group in groups.values():
            engine = await client(group[0][2], user)
            connection_diagnostic = None
            for offset in range(0, len(group), SEARCH_BATCH_SIZE):
                batch = group[offset:offset + SEARCH_BATCH_SIZE]
                mapping = {document.weknora_knowledge_no: (document, base) for document, base, _ in batch}
                await engine.verify_sources({no: (base.weknora_base_no, document.source_hash_snapshot) for no, (document, base) in mapping.items()})
                hits, diagnostic = await engine.search(
                    protected_text(payload.query),
                    {no: base.weknora_base_no for no, (_, base) in mapping.items()}, payload.limit)
                # 只核验召回的纳管来源；结果未核实前不返回给模型。
                hit_ids = {hit["knowledge_id"] for hit in hits}
                await verify_managed_content(engine, [record for record in batch if record[0].weknora_knowledge_no in hit_ids])
                connection_diagnostic = diagnostic
                if len(group) > SEARCH_BATCH_SIZE:
                    connection_diagnostic = {**diagnostic, "outcome": "batched_candidate_merge"}
                for hit in hits:
                    document, _ = mapping[hit["knowledge_id"]]
                    score = hit.get("score")
                    results.append({
                        "scope": "shared",
                        "document_id": str(document.id),
                        "document_name": protected_text(document.document_name, 256),
                        "source_hash_snapshot": document.source_hash_snapshot,
                        "chunk_no": external_chunk_no(hit.get("id")),
                        "chunk_index": chunk_index(hit.get("chunk_index")),
                        "content": protected_text(hit.get("content")),
                        "truncated": len(str(hit.get("content", ""))) > 2000,
                        "score": float(score) if type(score) in (int, float) and math.isfinite(score) else 0.0,
                    })
            if connection_diagnostic is not None:
                diagnostics.append(connection_diagnostic)
        # 网络请求期间可能撤权或停用：返回前重新从数据库验证，不用旧授权缓存。
        if results:
            hit_doc_ids = [UUID(row["document_id"]) for row in results]
            if reference_union and payload.document_ids is not None and payload.knowledge_base_ids is not None:
                fresh_ids = {
                    str(document.id)
                    for document, _, _ in await authorized_rows(user, hit_doc_ids, payload.knowledge_base_ids)
                }
                explicit_doc_set = set(payload.document_ids)
                explicit_hits = [doc_id for doc_id in hit_doc_ids if doc_id in explicit_doc_set]
                if explicit_hits:
                    fresh_ids.update(
                        str(document.id)
                        for document, _, _ in await authorized_rows(user, explicit_hits)
                    )
                current = fresh_ids
            else:
                fresh = await authorized_rows(user, hit_doc_ids, payload.knowledge_base_ids)
                current = {str(document.id) for document, _, _ in fresh}
            if any(row["document_id"] not in current for row in results):
                raise AppException("查询期间授权发生变化，请重新查询", status_code=409)

    personal_has_scope = False
    if wants_personal:
        personal_results, personal_diagnostics, personal_has_scope = await personal.search_personal(
            payload.query, user,
            file_ids=None if include_personal else personal_file_ids,
            limit=payload.limit,
        )
        results.extend(personal_results)
        diagnostics.extend(personal_diagnostics)

    if not records and not personal_has_scope:
        return {"results": [], "diagnostics": [], "recall_state": "empty_authorized_scope"}

    results.sort(key=lambda row: row["score"], reverse=True)
    return {"results": results[:payload.limit], "diagnostics": diagnostics[:6], "recall_state": "matched" if results else "no_confident_match"}


async def read_published_markdown(item_id: UUID, user):
    """人工阅读 ERP 保存的完整正式正文；模型仍使用受控检索与分块读取。"""
    require(user, READ)
    if is_model_request():
        raise AppException("完整原文仅供人工阅读", status_code=403)
    async with get_session_context() as session:
        await repo.require_access_schema(session)
        records = await repo.readable_documents(session, user, [item_id], include_creator=True)
        if not records:
            raise AppException("文档不存在或无权访问", status_code=404)
        document, _base, _connection = records[0]
        published = await repo.published_contents(session, [document.id])
        version = published.get(document.id)
        if (document.has_external_changes or not version or version.org_id != document.org_id
                or version.weknora_knowledge_no != document.weknora_knowledge_no
                or version.source_kind_key != "manual" or not isinstance(version.content, str)):
            raise AppException("此文档暂无可阅读的完整正式正文，请联系负责人核对", status_code=409)
        return {"document_id": str(document.id), "document_name": version.document_name,
                "version_no": version.version_no, "content": version.content}


async def material_read_document(item_id: UUID, user, page: int, page_size: int):
    """桌面知识库人工预览：已发布的 ERP 托管 Markdown 直接从数据库读取，避免多跳访问外部引擎。"""
    require(user, READ)
    if is_model_request():
        raise AppException("此知识库入口仅限人工操作", status_code=403)
    async with get_session_context() as session:
        records = await repo.readable_documents(session, user, [item_id], include_creator=True, human_preview=True)
        if not records:
            raise AppException("文档不存在或无权访问", status_code=404)
        document, _base, _connection = records[0]
        version = (await repo.published_contents(session, [document.id])).get(document.id)
        if (
            not document.has_external_changes
            and version is not None
            and version.org_id == document.org_id
            and version.weknora_knowledge_no == document.weknora_knowledge_no
            and version.source_kind_key == "manual"
            and isinstance(version.content, str)
        ):
            chunks = (
                [{"chunk_no": None, "chunk_index": 0, "content": version.content, "truncated": False}]
                if page == 1
                else []
            )
            return {
                "scope": "shared",
                "document_id": str(item_id),
                "document_name": protected_text(document.document_name, 256),
                "source_hash_snapshot": document.source_hash_snapshot,
                "page": page,
                "page_size": page_size,
                "total_chunks": 1,
                "chunks": chunks,
            }
    return await read_document(item_id, user, page, page_size, human_preview=True)


async def read_document(item_id: UUID, user, page, page_size, *, source_hash_snapshot=None, chunk_no=None,
                        human_preview=False, scope: str = "shared"):
    if scope == "personal":
        from . import personal
        return await personal.read_personal_document(
            item_id, user, page, page_size, source_hash_snapshot=source_hash_snapshot, chunk_no=chunk_no,
        )
    records = await authorized_rows(user, [item_id], human_preview=human_preview)
    if not records:
        raise AppException("文档不存在或无权访问", status_code=404)
    document, base, connection = records[0]
    engine = await client(connection, user)
    await verify_managed_content(engine, records)
    if chunk_no is not None:
        # 精确读块仍须验证文档授权及归属，不把引擎分块编号当作访问凭据。
        chunks = [await engine.read_chunk(document.weknora_knowledge_no, base.weknora_base_no,
                                          document.source_hash_snapshot, chunk_no)]
        total, page, page_size = 1, 1, 1
    else:
        chunks, total = await engine.read(
            document.weknora_knowledge_no, base.weknora_base_no,
            document.source_hash_snapshot, page, page_size,
        )
    fresh = await authorized_rows(user, [item_id], human_preview=human_preview)
    if not fresh:
        raise AppException("读取期间授权发生变化，请重试", status_code=409)
    return {
        "scope": "shared",
        "document_id": str(item_id),
        "document_name": protected_text(document.document_name, 256),
        "source_hash_snapshot": document.source_hash_snapshot,
        "page": page,
        "page_size": page_size,
        "total_chunks": total,
        "chunks": [{
            "chunk_no": external_chunk_no(row.get("id")),
            "chunk_index": chunk_index(row.get("chunk_index")),
            "content": protected_text(row.get("content")),
            "truncated": len(str(row.get("content", ""))) > 2000,
        } for row in chunks],
    }
