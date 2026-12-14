"""人工检查指定用户的读取边界，不返回该用户身份资料或文档正文。"""
from fastapi import HTTPException

from app.auth.service import build_authenticated_user
from app.core.exceptions import AppException
from app.framework.db.session import get_session_context
from app.framework.harness_context import is_model_request

from . import repository as repo, service as access
from .models import KbDocument


async def check(document_id, subject_id, actor):
    access.require(actor, access.AUTHORIZATION)
    if is_model_request():
        raise AppException("指定用户的权限检查仅支持人工操作", status_code=403)
    async with get_session_context() as session:
        await access.get(session, KbDocument, document_id, actor, access.AUTHORIZATION)
        subject = await repo.access_check_subject(session, subject_id, actor)
        if subject is None or subject.auth_user_id is None:
            raise AppException("检查对象不存在、未开通或超出人员范围", status_code=404)
        auth_user_id = subject.auth_user_id
    try:
        # 复用真实认证主体构建，不复制一套角色、组织和权限解析规则。
        target = await build_authenticated_user({"sub": str(auth_user_id), "tenant_id": str(actor.tenant_id)})
    except HTTPException:
        raise AppException("检查对象当前无法进入本租户", status_code=404) from None
    if target.tenant_schema != actor.tenant_schema or target.user_id != subject_id:
        raise AppException("检查对象与当前租户不匹配", status_code=404)
    async with get_session_context() as session:
        gates = await repo.access_check_gates(session, document_id, target)
    checks = [
        {"label": "知识功能已开通", "passed": "knowledge" in target.enabled_plugin_keys},
        {"label": "具有知识读取功能权限", "passed": access.READ in target.permissions},
        {"label": "命中文档直接或有效继承许可", "passed": gates["read_grant"]},
        {"label": "符合组织数据范围", "passed": gates["organization_scope"]},
        {"label": "符合业务对象范围", "passed": gates["business_scope"]},
        {"label": "存在当前有效发布版且连接、库、文档均可用", "passed": gates["published_and_available"]},
    ]
    return {"checks": checks, "can_request_retrieval": all(row["passed"] for row in checks),
        "message": "这是 ERP 当前条件核对；实际读取仍会校验引擎就绪状态、正文一致性及请求时权限。"}
