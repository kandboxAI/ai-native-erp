"""班内专业只维护学籍专业，使用独立授权，不开放学生档案编辑。"""
from uuid import UUID

from app.core.exceptions import AppException
from app.framework.db.session import get_session_context

UPDATE_PERMISSION = "education:student-major:update"
IMPORT_PERMISSION = "education:student-major:import"


def permission_for(spec, action, permissions=()):
    from .teacher_scheduling_permissions import MANAGE, own_action
    if own_action(spec.key, action) and f"{spec.permission_prefix}:{action}" not in permissions and MANAGE in permissions:
        return MANAGE
    if spec.key == "studentMajor" and action in {"update", "import"}:
        dedicated = UPDATE_PERMISSION if action == "update" else IMPORT_PERMISSION
        legacy = f"student:{action}"
        return legacy if dedicated not in permissions and legacy in permissions else dedicated
    return f"{spec.permission_prefix}:{action}"


async def save_binding(payload, user):
    from .repository import ENTITY_SPECS
    permission = permission_for(ENTITY_SPECS["studentMajor"], "update", user.permissions)
    if permission not in user.permissions:
        raise AppException(f"缺少权限：{permission}", status_code=403)
    if "major_id" not in payload:
        raise AppException("请提供专业")
    try:
        student_id = UUID(str(payload["id"]))
        class_id = UUID(str(payload["class_id"])) if payload.get("class_id") else None
        major_id = UUID(str(payload["major_id"])) if payload.get("major_id") else None
    except (KeyError, ValueError, TypeError) as exc:
        raise AppException("学生、班级或专业编号格式不正确") from exc
    from .base_data_repository import update_student_major
    async with get_session_context() as session:
        result = await update_student_major(session, student_id, class_id, major_id, user, permission)
        await session.commit()
        return result
