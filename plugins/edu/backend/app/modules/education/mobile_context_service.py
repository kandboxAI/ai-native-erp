"""移动页面所需的本人身份与监护关系，只返回最小业务字段。"""
from app.framework.db.session import get_session_context
from . import mobile_context_repository


async def current_context(user):
    async with get_session_context() as session:
        return await mobile_context_repository.self_context(session, user)
