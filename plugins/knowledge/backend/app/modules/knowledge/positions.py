"""岗位知识配置编排；负责人、审核及贡献复用现有知识治理流程。"""
from app.core.exceptions import AppException
from app.framework.db.session import get_session_context
from app.framework.harness_context import is_model_request

from . import position_repository as positions, repository as repo, service as access
from .models import KbDocument, KbKnowledgeBase, KbPositionBinding


def require_manager(user):
    access.require(user, access.AUTHORIZATION)
    if is_model_request():
        raise AppException("岗位知识绑定仅支持人工配置", status_code=403)


async def configuration(position_id, user):
    require_manager(user)
    async with get_session_context() as session:
        await repo.require_access_schema(session)
        position = await positions.position(session, position_id, user)
        if position is None:
            raise AppException("岗位不存在或不在管理范围内", status_code=404)
        row = await positions.binding(session, position_id)
        if row is not None and not await positions.binding_has_live_connection(session, row):
            row = None
        previous = None
        if row:
            previous = await positions.configuration_base(session, row.knowledge_base_id, user)
            if previous is None:
                raise AppException("无权管理当前绑定的岗位知识库", status_code=404)
        bases = [access.public_row(base) for base in await repo.manageable_owner_bases(session, user, position.org_id, None, None)]
        if previous and not any(base["id"] == str(previous.id) for base in bases):
            previous_base = access.public_row(previous)
            if not previous.is_active or previous.deleted_at is not None:
                previous_base.update(is_active=False, knowledge_base_name=previous.knowledge_base_name + "（已停用或删除，请选择新库）")
            bases.append(previous_base)
        return {"position": {"id": str(position.id), "org_id": str(position.org_id), "position_name": position.position_name},
                "binding": access.public_row(row) if row else None,
                "bases": bases}


async def configure(position_id, payload, user):
    require_manager(user)
    async with get_session_context() as session:
        await repo.require_access_schema(session)
        position = await positions.position(session, position_id, user, for_update=True)
        if position is None or (payload.is_active and not position.is_active):
            raise AppException("岗位不存在、已停用或不在管理范围内", status_code=404)
        row = await positions.binding(session, position_id, for_update=True)
        if row is not None and not await positions.binding_has_live_connection(session, row):
            await repo.revoke(session, row, user)
            row = None
        if payload.is_active and payload.knowledge_base_id is None:
            from .position_lifecycle import ensure_position_base_in_session
            if not await positions.lifecycle_creation_allowed(session, position):
                raise AppException("岗位或部门已停用，无法自动关联知识库", status_code=409)
            row = await ensure_position_base_in_session(session, position, user, row)
        else:
            row = await set_position_base_in_session(session, position, user, row,
                payload.knowledge_base_id if payload.is_active else None, overview_document_id=payload.overview_document_id)
        await session.commit()
        return access.public_row(row) if row else None


async def set_position_base_in_session(session, position, user, row, base_id, *, overview_document_id=None, is_review_exempt=None):
    """调用方已锁定岗位，修改关联时沿用知识库管理许可。"""
    require_manager(user)
    if row and row.knowledge_base_id != base_id:
        if await positions.configuration_base(session, row.knowledge_base_id, user) is None:
            raise AppException("无权管理原岗位知识库，不能变更绑定", status_code=404)
    if base_id is None:
        if row:
            await repo.revoke(session, row, user)
        return None
    base = await access.get(session, KbKnowledgeBase, base_id, user, access.AUTHORIZATION, for_update=True)
    if is_review_exempt is not None and row and row.is_active and row.knowledge_base_id == base.id and base.org_id == position.org_id:
        await access.set_base_review_exempt_in_session(session, base, user, is_review_exempt)
        return row
    if base.owner_key:
        raise AppException("该知识库已绑定业务实体，请使用独立岗位知识库", status_code=409)
    if base.org_id != position.org_id or not base.is_active:
        raise AppException("岗位知识库必须启用且与岗位属于同一组织", status_code=422)
    occupied = await positions.base_binding(session, base.id)
    if occupied and occupied.position_id != position.id:
        raise AppException("该知识库已关联其他岗位，请使用独立岗位知识库", status_code=409)
    if overview_document_id:
        document = await access.get(session, KbDocument, overview_document_id, user, access.AUTHORIZATION)
        if (document.knowledge_base_id != base.id or document.org_id != base.org_id or document.owner_key
                or not document.is_managed_markdown or not document.is_base_permissions_inherited):
            raise AppException("岗位说明须选择本库中继承整库读取许可的普通在线 Markdown 文档", status_code=422)
    await access.set_base_review_exempt_in_session(session, base, user, is_review_exempt)
    return await repo.save(session, KbPositionBinding, {"org_id": position.org_id, "position_id": position.id,
        "knowledge_base_id": base.id, "overview_document_id": overview_document_id, "is_active": True}, user, row)



async def members(base_id, user):
    require_manager(user)
    async with get_session_context() as session:
        await repo.require_access_schema(session)
        base = await access.get(session, KbKnowledgeBase, base_id, user, access.AUTHORIZATION)
        if not base.is_active:
            return []
        return await positions.current_members(session, user, base)
