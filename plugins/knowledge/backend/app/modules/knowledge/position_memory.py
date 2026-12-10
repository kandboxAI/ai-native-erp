"""岗位共同记忆自动修订；只维护当前成员岗位库中的固定文档。"""
from app.core.exceptions import AppException
from app.framework.db.models import utc_now
from app.framework.db.session import get_session_context
from app.modules.llm_gateway.privacy import redact_messages

from . import governance as versions, position_repository as positions, repository as repo, service as access
from .models import AiKnowledgeConnection, KbDocument, KbDocumentVersion, KbKnowledgeBase, KbPositionBinding

TITLE = "岗位工作.md"
MAX_MEMORY_CHARS = 12000


async def context(session, position_id, user, *, writing=False):
    access.require(user, access.READ)
    if writing:
        access.require(user, access.CONTRIBUTE)
    await repo.require_access_schema(session)
    await repo.require_version_schema(session)
    # 先锁绑定再复核实时任职，首次创建和后续修订使用同一个事务边界。
    binding = await positions.binding(session, position_id, for_update=True)
    rows = await positions.current_bindings(session, user)
    match = next((row for row in rows if row[0].id == getattr(binding, "id", None)), None)
    if match is None:
        raise AppException("只能访问本人当前有效岗位的共同记忆", status_code=403)
    permission = access.CONTRIBUTE if writing else access.READ
    base = await access.get(session, KbKnowledgeBase, binding.knowledge_base_id, user, permission, for_update=True)
    document = await positions.memory_document(session, base.id)
    history = []
    if document:
        document = await access.get(session, KbDocument, document.id, user, permission, for_update=True)
        if (document.owner_key or not document.is_managed_markdown or not document.is_base_permissions_inherited
                or document.has_external_changes):
            raise AppException("岗位记忆须为继承整库读取许可且无外部变更的普通在线文档", status_code=409)
        history = await repo.version_history(session, [document.id])
        await versions.require_content_access(session, document, history, user)
    return binding, base, document, history


def writable_token(document, history, user):
    latest = history[0] if history else None
    versions.require_draft_owner(latest, user)
    token = versions.edit_token(document, latest)
    if token is None or (latest and latest.status_code in versions.OPEN_STATES):
        raise AppException("岗位记忆已有待处理版本或暂无可编辑正文，请待发布完成后重新读取", status_code=409)
    return token


async def read(payload, user):
    async with get_session_context() as session:
        _, base, document, history = await context(session, payload.position_id, user)
        published = next((row for row in history if row.status_code == "published"), None)
        token = None
        if document and access.CONTRIBUTE in user.permissions:
            try:
                token = writable_token(document, history, user)
            except AppException:
                pass  # 其他成员仍可读取正式正文，但不能覆盖待发布版本。
        return {"position_id": str(payload.position_id), "knowledge_base_id": str(base.id),
                "document_id": str(document.id) if document else None,
                "source_hash_snapshot": token, "version_no": published.version_no if published else None,
                "content": access.protected_text(published.content, MAX_MEMORY_CHARS) if published else "",
                "can_update": access.CONTRIBUTE in user.permissions and (document is None or token is not None)}


async def update(payload, user):
    async with get_session_context() as session:
        binding, base, document, history = await context(session, payload.position_id, user, writing=True)
        latest = history[0] if history else None
        if document:
            if writable_token(document, history, user) != payload.source_hash_snapshot:
                raise AppException("岗位记忆已变化，请重新读取后合并", status_code=409)
            if latest is None or latest.content is None or len(latest.content) > MAX_MEMORY_CHARS:
                raise AppException("缺少完整正式正文，不能自动修订", status_code=409)
            content = versions.replace_fragments(latest.content, payload.replacements)
        else:
            if payload.source_hash_snapshot is not None:
                raise AppException("岗位记忆文档已变化，请重新读取", status_code=409)
            content = payload.content
        if not content or not content.strip() or len(content) > MAX_MEMORY_CHARS:
            raise AppException("岗位记忆正文不能为空或超过 12000 字符，请合并精简重复经验", status_code=422)
        protected, _ = redact_messages([{"role": "user", "content": content}])
        if protected[0]["content"] != content:
            raise AppException("岗位共同记忆不能包含敏感个人信息或凭据，请仅保留通用工作方法", status_code=422)
        if latest and latest.content == content:
            return {"document_id": str(document.id), "version_id": str(latest.id), "status_code": latest.status_code,
                    "publish_status_code": latest.publish_status_code, "unchanged": True}
        if document is None:
            document = await repo.save(session, KbDocument, {"org_id": base.org_id, "knowledge_base_id": base.id,
                "document_name": TITLE, "source_hash_snapshot": "", "is_active": False,
                "is_model_safe": False, "is_managed_markdown": True, "is_base_permissions_inherited": True}, user)
        connection = await access.get(session, AiKnowledgeConnection, base.connection_id, user, access.CONTRIBUTE)
        if await positions.requires_review(session, document, base):
            raise AppException("目标已不属于有效岗位库，不能自动发布", status_code=409)
        await access.require_read_audience(session, document)
        row = KbDocumentVersion(org_id=base.org_id, document_id=document.id, version_no=latest.version_no + 1 if latest else 1,
            source_kind_key="manual", document_name=TITLE, content=content, content_hash_snapshot="",
            base_source_hash_snapshot=document.source_hash_snapshot, status_code="approved", submitted_at=utc_now(),
            change_reason="DSH 自动整理岗位共同经验", review_comment="岗位共同记忆自动发布，无需人工确认或审核")
        row.content_hash_snapshot = versions.version_hash(row)
        versions.queue_publication(row, document, base, connection, user.user_id, requires_review=False)
        row = await repo.save(session, KbDocumentVersion, row.model_dump(), user)
        if binding.overview_document_id is None:
            await repo.save(session, KbPositionBinding, {"overview_document_id": document.id}, user, binding)
        await session.commit()
        return {"document_id": str(document.id), "version_id": str(row.id), "status_code": row.status_code,
                "publish_status_code": row.publish_status_code, "unchanged": False}
