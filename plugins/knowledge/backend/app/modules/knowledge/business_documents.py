"""业务模块公开的版本归档契约，统一通过知识库发布队列写入引擎。"""
from app.core.exceptions import AppException
from app.framework.harness_context import is_model_request
from . import repository as repo, service as access
from . import business_repository as business_repo
from .models import KbDocument, KbDocumentVersion, KbKnowledgeBase
from .version_content import version_hash
from app.framework.db.models import utc_now


async def validate_archive_base(session, user, base_id, org_id):
    access.require(user, access.AUTHORIZATION)
    base = await access.get(session, KbKnowledgeBase, base_id, user, access.AUTHORIZATION)
    if base.org_id != org_id or not base.is_active:
        raise AppException("请选择同组织且已启用的知识库", 422)
    return base


async def archive_status(session, user, *, owner_key, entity_id, org_id, base_id=None):
    """业务归档配置检查；不授予整库读取，也不向引擎发送业务正文。"""
    if "knowledge" not in user.enabled_plugin_keys:
        return {"status": "plugin_disabled", "message": "知识库功能未开通，请联系管理员"}
    from .business_scope import providers
    guard = providers().get(owner_key)
    if guard is None or not await business_repo.entity_visible(session, guard(user, entity_id, org_id, for_write=True)):
        raise AppException("业务对象不在知识文档可用范围内", 404)
    base, connection = await business_repo.archive_target(session, org_id, base_id)
    if not connection:
        return {"status": "engine_missing", "message": "知识库引擎未配置或已停用，请管理员先完成连接"}
    try:
        await access.client(connection, user)  # 校验密钥配置及固定目标，不发起网络请求。
    except AppException:
        return {"status": "engine_unconfigured", "message": "知识库引擎凭据不可用，请管理员重新配置连接"}
    if not base:
        return {"status": "target_missing", "message": "尚未配置可用的归档目标库，请管理员选择已有库或创建专用知识库"}
    return {"status": "ready", "message": "已配置归档目标，归档后仍需审核发布",
            "knowledge_base_id": str(base.id), "knowledge_base_name": base.knowledge_base_name}


async def append_snapshot(session, user, *, owner_key, entity_id, org_id, content, title, base_id=None,
                          configured_target=False, generated_at=None, skip_unchanged=False, publish_on_save=False):
    if "knowledge" not in user.enabled_plugin_keys:
        raise AppException("知识库功能未开通", 404)
    # 拥有者的写权限由调用方的公开业务 Service 校验；这里再次核实注册的实体范围。
    from .business_scope import providers
    guard = providers().get(owner_key)
    if guard is None or not await business_repo.entity_visible(session, guard(user, entity_id, org_id, for_write=True)):
        raise AppException("业务对象不在知识文档可用范围内", 404)
    document = await business_repo.find_document(session, owner_key, entity_id, org_id, lock=True)
    if document is None:
        if not configured_target:
            access.require(user, access.AUTHORIZATION)
        if base_id is None:
            raise AppException("首次关联请选择知识库", 422)
        if configured_target:
            # 仅供已校验业务实体及持久化组织配置的公开 Service 使用；不接受 API 直传此标志。
            base, _ = await business_repo.archive_target(session, org_id, base_id, lock=True)
            if base is None:
                raise AppException("归档目标库不可用，请联系管理员", 409)
        else:
            base = await access.get(session, KbKnowledgeBase, base_id, user, access.AUTHORIZATION, for_update=True)
        if base.org_id != org_id or not base.is_active:
            raise AppException("请选择同组织且已启用的知识库", 422)
        document = await repo.save(session, KbDocument, dict(org_id=org_id, knowledge_base_id=base.id,
            owner_key=owner_key, owner_entity_id=entity_id, document_name=title,
            source_hash_snapshot="", is_active=False, is_model_safe=False), user)
    elif base_id is not None and base_id != document.knowledge_base_id:
        raise AppException("该业务文档已关联其他知识库，不能覆盖历史归属", 409)
    elif skip_unchanged:
        versions, _ = await business_repo.snapshots(session, document.id, page_size=1)
        if versions and versions[0].content == content and versions[0].document_name == title:
            if publish_on_save:
                if versions[0].status_code == "generated" and await business_repo.has_open_version(session, document.id):
                    raise AppException("该文档已有待处理版本，请先处理原版本", 409)
                await _publish_snapshot(session, versions[0], document, user)
            return {"document_id": document.id, "version_id": versions[0].id, "version_no": versions[0].version_no}
    if publish_on_save and await business_repo.has_open_version(session, document.id):
        raise AppException("上一版作业归档仍待处理，处理后重新保存可同步本次修改", 409)
    if not content or len(content) > 200000:
        raise AppException("文档正文为空或超出长度上限", 422)
    latest = await business_repo.maximum_version(session, document.id)
    row = KbDocumentVersion(org_id=org_id, document_id=document.id, version_no=latest + 1,
        is_business_generated=True,
        business_generated_at=generated_at or utc_now(),
        source_kind_key="manual", document_name=title, content=content,
        status_code="draft" if publish_on_save else "generated",
        base_source_hash_snapshot=document.source_hash_snapshot, content_hash_snapshot="",
        change_reason="业务同步归档" if publish_on_save else "业务生成归档；尚未进入知识审核发布")
    row.content_hash_snapshot = version_hash(row)
    saved = await repo.save(session, KbDocumentVersion, row.model_dump(), user)
    if publish_on_save:
        await _publish_snapshot(session, saved, document, user)
    return {"document_id": document.id, "version_id": row.id, "version_no": row.version_no}


async def _publish_snapshot(session, row, document, user):
    from .governance import queue_business_publication

    base, connection = await business_repo.archive_target(session, document.org_id, document.knowledge_base_id)
    if base is None:
        raise AppException("归档目标库不可用，请联系管理员", 409)
    await queue_business_publication(session, row, document, base, connection, user)


async def append_owner_snapshot(session, user, *, base_owner_key, base_entity_id,
                                owner_key, entity_id, org_id, content, title, publish_on_save=False):
    """业务已校验写权限，正文仅写入该对象已绑定且启用的知识库。"""
    await repo.require_version_schema(session)
    base = await repo.owner_base(session, base_owner_key, base_entity_id)
    if base is None or base.org_id != org_id or not base.is_active:
        return None
    snapshot = await append_snapshot(session, user, owner_key=owner_key, entity_id=entity_id, org_id=org_id,
                                     content=content, title=title, base_id=base.id,
                                      configured_target=True, skip_unchanged=True, publish_on_save=publish_on_save)
    return {"knowledge_base_id": str(base.id), "version_id": str(snapshot["version_id"])}


async def prepare_snapshot(session, user, version_id):
    if is_model_request():
        raise AppException("业务归档版本须由人工选择送审", 403)
    permission = access.contribution_permission(user)
    version = await access.get(session, KbDocumentVersion, version_id, user, permission)
    document = await access.get(session, KbDocument, version.document_id, user, permission, for_update=True)
    version = await repo.lock_version(session, version.id)
    if not document.owner_key or version.status_code != "generated":
        raise AppException("只能将业务生成归档转为送审草稿", 409)
    if await business_repo.has_open_version(session, document.id):
        raise AppException("该文档已有待处理版本，请先完成或撤回现有审核", 409)
    if version_hash(version) != version.content_hash_snapshot:
        raise AppException("归档正文已变化，不能作为审核依据", 409)
    if not version.is_business_generated:
        raise AppException("旧业务归档尚未转换，请先完成统一版本转换", 409)
    # 同一版本进入送审，不复制正文、不分配另一个版本号；业务正文始终不可编辑。
    version.status_code = "draft"
    version.base_source_hash_snapshot = document.source_hash_snapshot
    version.content_hash_snapshot = version_hash(version)
    await repo.save(session, KbDocumentVersion, {}, user, version)
    return {"version_id": str(version.id), "status_code": "draft"}


async def bound_document(session, user, *, owner_key, entity_id, org_id):
    if "knowledge" not in user.enabled_plugin_keys:
        return None
    return await business_repo.find_document(session, owner_key, entity_id, org_id, user=user)


async def snapshot_history(session, user, *, owner_key, entity_id, org_id, version_id=None, page=1, page_size=20):
    """拥有者范围内读取业务版本；不隐含全库读取或管理授权。正文仅在单版请求中返回。"""
    document = await bound_document(session, user, owner_key=owner_key, entity_id=entity_id, org_id=org_id)
    if document is None:
        return None, [], 0
    rows, total = await business_repo.snapshots(session, document.id, version_id=version_id, page=page, page_size=page_size)
    return document, rows, total


async def snapshot_backup(session, user, *, owner_key):
    access.require(user, access.AUTHORIZATION)
    return await business_repo.snapshot_backup(session, user, owner_key)


async def mark_business_snapshot(session, user, *, owner_key, entity_id, org_id, version_id, content, generated_at=None):
    """仅供历史转换：校验业务归属及原始正文，原 ID/编号/审核状态保持不变。"""
    access.require(user, access.AUTHORIZATION)
    if is_model_request():
        raise AppException("历史业务版本转换仅允许人工维护", 403)
    from .business_scope import providers
    guard = providers().get(owner_key)
    if guard is None or not await business_repo.entity_visible(session, guard(user, entity_id, org_id, for_write=True)):
        raise AppException("业务对象不在知识文档可用范围内", 404)
    document = await bound_document(session, user, owner_key=owner_key, entity_id=entity_id, org_id=org_id)
    version = await repo.lock_version(session, version_id)
    if document is None or version is None or version.document_id != document.id or version.org_id != org_id:
        raise AppException("旧业务归档与知识版本关联不一致，停止转换", 409)
    if version.content != content or version_hash(version) != version.content_hash_snapshot:
        raise AppException("旧业务归档与知识正文不一致，停止转换", 409)
    version.is_business_generated = True
    version.business_generated_at = generated_at or version.business_generated_at or version.created_at
    await repo.save(session, KbDocumentVersion, {}, user, version)
    return {"document_id": document.id, "version_id": version.id, "version_no": version.version_no}


async def owner_library(session, user, *, owner_key, entity_id, org_id, version_ids=(), lock=False):
    """业务页已验证对象可见性，知识库再验证当前绑定、库访问权和版本可读性。"""
    if is_model_request() or "knowledge" not in user.enabled_plugin_keys or not {
        access.READ, access.CONTRIBUTE, access.AUTHORIZATION
    }.intersection(user.permissions):
        return None, {}
    base = await repo.owner_base(session, owner_key, entity_id, for_update=lock)
    if not base or not base.is_active or base.org_id != org_id:
        return None, {}
    if not await repo.library_includes(session, user, base.id):
        return None, {}
    library = {"id": str(base.id), "name": base.knowledge_base_name, "can_read": access.READ in user.permissions}
    if not version_ids or not library["can_read"]:
        return library, {}
    rows = await business_repo.owner_reference_versions(session, user, base, version_ids)
    return library, {
        version_id: {"version_id": str(version_id), "version_no": number,
                     "current_version_id": str(current_id), "current_version_no": current_number,
                     "id": str(document_id), "document_name": name, "document_type": kind}
        for version_id, number, current_id, current_number, document_id, name, kind in rows
    }
