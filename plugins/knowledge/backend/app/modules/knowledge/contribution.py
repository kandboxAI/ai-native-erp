"""贡献能力与正文访问边界；库管理许可包含继承文档的读取与编辑，贡献许可不自动授予正文读取。"""
from app.core.exceptions import AppException
from app.framework.harness_context import is_model_request

from . import repository as repo, service as access


async def require_content_access(session, document, versions, user):
    own_new = (not document.weknora_knowledge_no and versions
               and versions[0].created_by == user.user_id)
    if not own_new and not await repo.human_can_read(session, document.id, user):
        raise AppException("没有此文档的读取许可，不能查看或修改正文", status_code=403)


def require_draft_owner(latest, user):
    # 业务版本正文不可编辑；送审资格由库操作许可和业务对象范围共同控制。
    if latest and latest.is_business_generated:
        return
    if latest and latest.status_code in {"draft", "review", "approved"} and latest.created_by != user.user_id:
        raise AppException("该文档已有其他人员的待处理版本，请先完成或撤回原版本", status_code=409)


async def base_governance(base_id, user, *, payload=None, grants=(), revoke_id=None):
    """配置库贡献者/管理员；管理许可包含开启继承文档的读取与编辑，贡献许可不自动授予正文读取。"""
    from app.framework.db.session import get_session_context
    from .models import KbBaseGrant, KbKnowledgeBase
    from app.modules.workflow.runtime.service import workflow_runtime_service

    if is_model_request():
        raise AppException("库管理许可与审核配置仅支持人工操作", status_code=403)
    access.require(user, access.AUTHORIZATION)
    async with get_session_context() as session:
        base = await access.get(session, KbKnowledgeBase, base_id, user, access.AUTHORIZATION, for_update=True)

        def is_creator_grant(row):
            return row.operation_key == "manage" and row.user_id is not None and row.user_id == base.created_by

        if payload is not None:
            if payload.review_definition_id:
                await workflow_runtime_service.get_active_definition(session, "kb_document_version", base.org_id,
                    definition_id=payload.review_definition_id)
            await repo.save(session, KbKnowledgeBase, payload.model_dump(), user, base)
        if getattr(base, "owner_key", None) == "mini.finance" and (grants or revoke_id):
            raise AppException("财务知识库仅按本组织财务权限开放", 409)
        if getattr(base, "owner_key", None) == "mini.project" and (grants or revoke_id):
            raise AppException("项目关联知识库的成员权限请在项目设置中管理", status_code=409)
        # 整批许可共用事务，任何对象校验失败都不保存。
        for grant in grants:
            if not await repo.grant_subject_exists(session, grant, user):
                raise AppException("授权对象不存在、已停用或超出范围", status_code=404)
        for grant in grants:
            row = await repo.base_grant(session, base.id, grant)
            await repo.save(session, KbBaseGrant, {**grant.model_dump(), "org_id": base.org_id,
                "knowledge_base_id": base.id, "is_active": True}, user, row)
        if revoke_id:
            row = next((row for row in await repo.base_grants(session, base.id) if row.id == revoke_id), None)
            if row is None:
                raise AppException("库操作许可不存在", status_code=404)
            if is_creator_grant(row):
                raise AppException("知识库创建人的管理许可由系统保留", status_code=409)
            await repo.revoke(session, row, user)
        await session.commit()
        return {"review_definition_id": str(base.review_definition_id) if base.review_definition_id else None,
                "review_definitions": await workflow_runtime_service.definition_options(session,
                    business_type_code="kb_document_version", org_id=base.org_id),
                "grants": [{**access.public_row(row), "is_creator_grant": is_creator_grant(row)}
                           for row in await repo.base_grants(session, base.id)]}
