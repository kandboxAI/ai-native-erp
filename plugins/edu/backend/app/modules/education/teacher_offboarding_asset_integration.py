"""教师离职交接对资产交接完成事件的处理。"""

from app.modules.asset_management.integration import (
    register_handover_completed,
    register_handover_receiver_validator,
    register_handover_source,
)
from app.core.exceptions import AppException
from app.auth.scope_filters import ensure_org_access

from .teacher_offboarding_repository import teacher_offboarding_repository as repo
from .teacher_offboarding_service import teacher_offboarding_service


async def _completed(session, handover, user) -> None:
    if handover.source_id is None:
        return
    offboarding = await repo.offboarding(session, handover.source_id, lock=True)
    if offboarding is None:
        return
    await teacher_offboarding_service.recompute_status(session, offboarding, user)
    session.add(offboarding)


async def _active_teacher_receiver(session, user_id, org_id) -> bool:
    return await repo.active_teacher_by_user(session, user_id, org_id) is not None


async def _source_context(session, handover, user):
    if "education:offboarding:view" not in user.permissions or handover.source_id is None:
        return None
    ob = await repo.offboarding(session, handover.source_id, user, "education:offboarding:view")
    if ob is None:
        return None
    if user.user_id not in {ob.teacher_user_id, ob.receiver_user_id}:
        try:
            ensure_org_access(user, handover.org_id, "education:offboarding:view")
        except AppException:
            return None
    return {"label": "离职交接", "document_no": ob.offboarding_no, "path": f"/education/offboarding/{ob.id}"}


async def _lock_source(session, handover):
    if handover.source_id is None or await repo.offboarding(session, handover.source_id, lock=True) is None:
        raise AppException("来源离职单不存在，不能继续办理资产交接", 409)


register_handover_completed("teacher_offboarding", _completed)
register_handover_receiver_validator(_active_teacher_receiver)
register_handover_source("teacher_offboarding", context=_source_context, lock=_lock_source)
