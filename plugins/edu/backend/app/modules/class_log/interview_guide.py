"""读取已随学生画像保存的访谈提纲。"""

from datetime import date
from uuid import UUID

from app.core.exceptions import AppException
from app.framework.db.session import get_session_context
from app.framework.harness_context import is_model_request
from app.modules.education.student_portrait_service import student_portrait_service

from . import repository
from .schemas import Input
from .summary_rules import protected_text


class GuideInput(Input):
    student_id: UUID
    class_id: UUID
    date: date


async def read(body: GuideInput, user):
    if is_model_request():
        raise AppException("AI辅助访谈仅供人工查看", 403)
    for key in ("class_log:create", "student:list"):
        if key not in user.permissions:
            raise AppException(f"缺少权限：{key}", 403)
    if "edu" not in user.enabled_plugin_keys:
        raise AppException("教育模块当前不可用", 403)
    async with get_session_context() as session:
        context = await repository.interview_student(session, body, user)
        guide, version_id, version_no, org_id = await student_portrait_service.interview_guide(
            session, user, str(body.student_id)
        )
    if org_id != context["org_id"]:
        raise AppException("学生画像与所选班级归属不一致", 409)
    names = context["redaction_names"]
    return {
        "opening": protected_text(guide.opening, names),
        "questions": [
            {key: protected_text(value, names) for key, value in question.model_dump().items()}
            for question in guide.questions
        ],
        "closing": protected_text(guide.closing, names),
        "portrait_version_id": str(version_id),
        "portrait_version_no": version_no,
    }
