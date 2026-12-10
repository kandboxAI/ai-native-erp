"""人事提供有效主岗和兼岗，通用 AI 模块不反向依赖人事。"""
from zoneinfo import ZoneInfo

from app.framework.db.models import utc_now
from app.framework.db.session import get_session_context
from app.modules.ai_assistant.context_schemas import ContextContribution
from .ai_context_repository import current_positions


class HrContextProvider:
    async def current_context(self, user):
        today = utc_now().astimezone(ZoneInfo("Asia/Shanghai")).date()
        async with get_session_context() as session:
            rows = await current_positions(session, user, today)
        names = "、".join(row[1] for row in rows)
        return ContextContribution(facts=["当前岗位：" + names] if rows else [],
                                   variables={"positions": names or "无当前有效岗位"})


PROVIDER = HrContextProvider()
