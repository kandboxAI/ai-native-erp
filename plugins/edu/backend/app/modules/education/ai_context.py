"""教育身份提供器；教师可教课程不等于当前实际任课。"""
from zoneinfo import ZoneInfo

from app.framework.db.models import utc_now
from app.framework.db.session import get_session_context
from app.modules.ai_assistant.context_schemas import ContextContribution
from .ai_context_repository import current_assignments


class EducationContextProvider:
    async def current_context(self, user):
        today = utc_now().astimezone(ZoneInfo("Asia/Shanghai")).date()
        async with get_session_context() as session:
            heads, teaching = await current_assignments(session, user, today)
        result = ContextContribution(variables={
            "head_teacher_classes": "、".join(heads) or "无当前有效任职",
            "teaching_assignments": "；".join(teaching) or "无当前学期有效任课",
        })
        if heads:
            result.facts.append("当前担任班主任的班级：" + "、".join(heads))
        if teaching:
            result.facts.append("当前学期任课：" + "；".join(teaching))
        return result


PROVIDER = EducationContextProvider()
