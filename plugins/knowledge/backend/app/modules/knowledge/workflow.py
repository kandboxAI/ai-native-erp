"""知识版本接入公共审批流；流程不能替代知识审核权限和冻结内容校验。"""

from app.core.exceptions import AppException
from app.framework.db.models import utc_now
from app.framework.harness_context import is_model_request
from app.modules.workflow.integration.registry import WorkflowBusinessAdapter, register_business_adapter, register_business_hooks
from app.modules.workflow.notification import send_notification
from app.modules.workflow.runtime.repository import runtime_repository

from . import repository as repo, service as access
from .governance import BUSINESS_TYPE, REVIEW, queue_publication, validate_frozen, version_context
from .models import KbDocumentVersion


async def version_for_hook(ctx, permission):
    if ctx.current_user is None:
        raise AppException("知识审核必须由人工登录身份办理", status_code=403)
    access.require(ctx.current_user, permission)
    # 与编辑、发布保持一致，先锁文档再锁版本，避免审核与后台发布互相等待。
    row, _, _, _ = await version_context(ctx.session, ctx.business_id, ctx.current_user, permission)
    if row.org_id != ctx.org_id:
        raise AppException("审核版本与流程组织不一致", status_code=409)
    validate_frozen(row)
    return row


async def started(ctx):
    row = await version_for_hook(ctx, access.contribution_permission(ctx.current_user))
    if row.status_code != "review" or row.wf_instance_id is not None:
        raise AppException("请从知识版本页面提交审核，不能直接发起其他版本的流程", status_code=409)
    row.wf_instance_id = ctx.instance_id
    await repo.save(ctx.session, KbDocumentVersion, {}, ctx.current_user, row)


async def before_action(ctx):
    if is_model_request():
        raise AppException("知识审核仅允许人工在 ERP 审批页面办理", status_code=403)
    row = await version_for_hook(ctx, REVIEW)
    if row.status_code != "review" or row.wf_instance_id != ctx.instance_id:
        raise AppException("版本已经结束审核或流程不匹配", status_code=409)


def finish(outcome):
    async def handler(ctx):
        await before_action(ctx)
        row = await repo.lock_version(ctx.session, ctx.business_id)
        row.status_code, row.reviewed_at, row.reviewed_by = outcome, utc_now(), ctx.current_user.user_id
        row.review_comment = (ctx.comment or "")[:2000]
        if outcome == "approved":
            _, document, base, connection = await version_context(ctx.session, row.id, ctx.current_user, REVIEW)
            # 排队与审批结果共用事务；后台核验解析成功后自动生效，无需发起人再次操作。
            queue_publication(row, document, base, connection, ctx.current_user.user_id)
        await repo.save(ctx.session, KbDocumentVersion, {}, ctx.current_user, row)
        instance = await runtime_repository.get_instance(ctx.session, ctx.instance_id)
        result = "审核已通过" if outcome == "approved" else "审核已驳回"
        title = f"{row.document_name} · v{row.version_no} {result}"
        content = f"{title}。审核通过后将自动发布，可打开版本查看发布进度。" if outcome == "approved" else f"{title}。"
        if ctx.comment:
            content += f" 审核意见：{ctx.comment}"
        await send_notification(
            ctx.session, scene_key="workflow.instance.completed",
            actors={"applicant": [instance.started_by]},
            business_type_code=BUSINESS_TYPE, business_id=row.id, org_id=row.org_id,
            event_key=f"workflow.instance.completed:{ctx.instance_id}",
            source_module_code="workflow", created_by=ctx.current_user.user_id,
            payload={"title": title, "content": content, "status_code": instance.status_code},
        )
    return handler


async def cancelled(ctx):
    if is_model_request():
        raise AppException("请在 ERP 人工撤回知识审核", status_code=403)
    row = await version_for_hook(ctx, access.contribution_permission(ctx.current_user))
    if row.status_code != "review" or row.wf_instance_id != ctx.instance_id:
        raise AppException("审核状态已变化", status_code=409)
    # 撤回也保留冻结版本，不把已经提交的内容重新变成可覆盖的草稿。
    row.status_code = "rejected"
    row.review_comment = "申请人撤回；重新修改须建立新版本"
    await repo.save(ctx.session, KbDocumentVersion, {}, ctx.current_user, row)


async def summary(session, version_id):
    if is_model_request():
        return "知识文档版本审核，请在 ERP 人工办理"
    row = await repo.lock_version(session, version_id)
    return f"{row.document_name} · v{row.version_no}" if row else None


async def detail(session, version_id):
    if is_model_request():
        return {"fields": [{"label": "提示", "value": "知识审核原文仅供 ERP 人工界面读取"}], "tables": []}
    row = await repo.lock_version(session, version_id)
    if row is None:
        return {"fields": [{"label": "提示", "value": "版本不存在"}], "tables": []}
    history = await repo.version_history(session, [row.document_id])
    before = next((item for item in history if item.status_code == "published"), None)
    await repo.require_access_schema(session)
    document = await repo.workflow_document(session, row.document_id, row.org_id)
    audience = (await access.read_access_summaries(session, [document]))[str(document.id)] if document else None
    subjects = audience["subjects"] if audience else []
    grant_labels = {"base": "继承知识库", "document": "文档直接授权", "creator": "创建人默认权限"}
    audience_text = "；".join(
        f"{'用户' if item['subject_type'] == 'user' else '角色'}：{item['subject_name']}"
        f"（{grant_labels[item['grant_source']]}）" for item in subjects
    ) or "暂无有效读取对象，请先配置读取授权"
    if row.source_kind_key == "manual" and before is None and row.version_no == 1:
        body_fields = [
            {"label": "版本对比", "value": "首次发布，暂无生效版本"},
            {"label": f"待审核正文 v{row.version_no}", "type": "markdown", "value": row.content},
        ]
    elif row.source_kind_key == "manual":
        # 基线只保存来源快照；缺失原文不能用空串替代，否则会误报整篇新增。
        old_content = before.content if before else None
        body_fields = [{
            "label": f"待审核正文 v{row.version_no}", "type": "markdown_diff", "value": row.content,
            "old_value": old_content,
            "old_label": f"当前生效版本 v{before.version_no}" if before else "当前无生效版本",
            "unavailable_reason": (
                "引擎同步基线未保存 ERP 正文副本，暂时无法计算差异；请先核对引擎原文。"
                if before and before.is_engine_baseline else "缺少完整版本正文，暂时无法计算差异；请核对原文或原件。"
            ),
        }]
    else:
        body_fields = [
            {"label": "当前生效版本", "value": f"v{before.version_no}" if before else "尚无生效版本"},
            {"label": "待审核原件", "value": row.document_name if row.file_id else "原件不可用",
             "file_id": str(row.file_id) if row.file_id else None},
        ]
    return {"fields": [
        {"label": "审核说明", "value": "审核通过后自动发布，解析核验成功即按 ERP 文档授权进入 AI 检索，无需发起人再次提交；请核查敏感内容、适用范围与变更原因。"},
        {"label": "文档", "value": row.document_name}, {"label": "版本", "value": str(row.version_no)},
        {"label": "变更原因", "value": row.change_reason}, {"label": "冻结内容哈希", "value": row.content_hash_snapshot},
        {"label": "当前读取许可对象", "value": audience_text},
        {"label": "读取范围说明", "value": "以上为当前有效的许可配置，实际读取还需知识读取权限和组织数据范围；后续授权、撤权实时生效。"},
        *body_fields,
    ], "tables": []}


async def detail_access(session, version_id, user):
    # 普通知识审批保持既有流程读取契约；业务绑定文档再取知识权限与实体范围交集。
    owner = await repo.workflow_owner(session, version_id)
    if owner is None:
        return True
    permission = next((key for key in (REVIEW, access.AUTHORIZATION, access.READ) if key in user.permissions), None)
    return bool(permission and await repo.get_row(session, KbDocumentVersion, version_id, user, permission))


register_business_adapter(WorkflowBusinessAdapter(business_type_code=BUSINESS_TYPE, label="知识文档版本审核",
                          start_permission=access.AUTHORIZATION, start_permissions=(access.CONTRIBUTE,), record_model=KbDocumentVersion, summary=summary, detail=detail, detail_access=detail_access, notifies_result=True))
register_business_hooks(BUSINESS_TYPE, {"started": started, "before_action": before_action,
                        "completed": finish("approved"), "rejected": finish("rejected"), "cancelled": cancelled})
