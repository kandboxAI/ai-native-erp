"""人工自助接入 WeKnora：先测试，再原子保存连接和独立密文。"""

from app.auth.scope_filters import resolve_write_org_id
from app.core.exceptions import AppException
from app.framework.db.ids import uuid7
from app.framework.db.session import get_session_context
from app.framework.harness_context import is_model_request
from app.integrations.knowledge.weknora import BoundCredential, WeKnoraClient, normalized_url

from . import repository as repo, secret_store, service as access
from .models import AiKnowledgeConnection, AiKnowledgeCredentialBinding, AiKnowledgeSecret


def require_human(user):
    access.require(user, access.CONNECTION)
    if is_model_request():
        raise AppException("引擎凭据仅允许管理员在 ERP 页面配置", status_code=403)


async def options(user):
    require_human(user)
    ready = True
    try:
        secret_store.cipher()
    except AppException:
        ready = False
    async with get_session_context() as session:
        schema_ready = await repo.configuration_schema_ready(session)
    return {"encryption_ready": ready, "schema_ready": schema_ready, "allowed_origins": secret_store.allowed_origins()}


async def connection_target(session, payload, user, item_id, *, for_update=False):
    require_human(user)
    org_id = resolve_write_org_id(user, payload.org_id, access.CONNECTION)
    origin = secret_store.require_allowed_origin(payload.base_url)
    supplied_key = secret_store.validate_api_key(payload.api_key)
    await repo.require_configuration_schema(session)
    if not await repo.binding_org_exists(session, org_id):
        raise AppException("组织不存在或已停用", status_code=422)
    current = await access.get(session, AiKnowledgeConnection, item_id, user, access.CONNECTION, for_update=for_update) if item_id else None
    if current and current.org_id != org_id:
        raise AppException("连接所属组织不可修改，请创建新连接", status_code=422)
    if supplied_key:
        credential = BoundCredential(uuid7(), supplied_key, origin, payload.weknora_tenant_no)
    else:
        if current is None:
            raise AppException("首次配置请输入 API Key", status_code=422)
        if normalized_url(current.base_url) != origin or current.weknora_tenant_no != payload.weknora_tenant_no:
            raise AppException("更换地址或外部空间时请重新填写 API Key", status_code=422)
        credential = await access.resolve_credential(current.credential_binding_id, user, org_id)
    return current, credential, supplied_key, {
        "org_id": org_id, "base_url": origin, "credential_binding_id": credential.binding_id,
        "weknora_tenant_no": payload.weknora_tenant_no,
    }


async def preview_models(payload, user, item_id=None):
    async with get_session_context() as session:
        _, credential, _, values = await connection_target(session, payload, user, item_id)
    return await WeKnoraClient(AiKnowledgeConnection(**values), credential).model_options()


async def configure(payload, user, item_id=None):
    async with get_session_context() as session:
        current, credential, supplied_key, values = await connection_target(session, payload, user, item_id, for_update=True)
        org_id = values["org_id"]
        origin = values["base_url"]
        binding_id = credential.binding_id
        if supplied_key:
            # 先检查主密钥，避免远端测试成功后才发现不能保存；测试失败不落库。
            encrypted = secret_store.encrypt(supplied_key, user.tenant_schema, org_id, binding_id)
        values.update(connection_name=payload.connection_name, is_active=payload.is_active,
                      weknora_rerank_model_no=payload.weknora_rerank_model_no)
        defaults = access.connection_model_values(payload, current)
        values.update(defaults)
        values["flex_form"] = access.connection_flex_values(payload, current)
        inspection = await WeKnoraClient(AiKnowledgeConnection(**values), credential).inspect()
        if payload.weknora_rerank_model_no and payload.weknora_rerank_model_no not in {
                row["external_no"] for row in inspection["rerank_models"]}:
            raise AppException("重排模型不属于当前引擎的 Rerank 模型，请清空或重新选择", status_code=422)
        access.validate_connection_models(defaults, inspection)
        if supplied_key:
            # 每个连接独立持有新绑定，替换密钥不会改动其他连接共享的旧绑定。
            await repo.save(session, AiKnowledgeCredentialBinding, {
                "id": binding_id, "org_id": org_id, "credential_name": "wk_" + binding_id.hex,
                "origin": origin, "weknora_tenant_no": payload.weknora_tenant_no, "is_active": True,
            }, user)
            await repo.save(session, AiKnowledgeSecret, {
                "org_id": org_id, "credential_binding_id": binding_id, "api_key_encrypted": encrypted,
            }, user)
            if current:
                await repo.invalidate_connection_documents(session, current.id, user)
        connection = await repo.save(session, AiKnowledgeConnection, values, user, current)
        await session.commit()
        return {"connection": access.public_row(connection), "inspection": inspection}
