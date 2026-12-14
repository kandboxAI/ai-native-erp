from app.auth.scope_filters import ensure_org_access
from app.core.exceptions import AppException
from app.framework.datetime_local import to_local_datetime
from app.framework.db.session import get_session_context
from app.modules.workflow.runtime.service import workflow_runtime_service

from . import extension_repository as repository
from .models import EduLeaveExtension
from .schemas import StudentLeaveExtensionItem

BUSINESS_TYPE = "student_leave_extension"


async def apply_extension(leave_id, payload, user):
    async with get_session_context() as session:
        leave = await repository.require_parent(session, leave_id, user, lock=True)
        ensure_org_access(user, leave.org_id, "student_leave:create")
        await require_extension_applicant(session, leave, user)
        rows = await repository.history(session, leave.id)
        to_at = to_local_datetime(payload.to_at)
        if leave.status_code != "approved" or leave.returned_at is not None:
            raise AppException("只有已批准且尚未销假的请假可以续假", 409)
        if to_at <= leave.to_at:
            raise AppException("续假结束时间必须晚于当前已批准的结束时间", 400)
        if any(row.status_code in {"draft", "submitted"} for row in rows):
            raise AppException("已有待审批续假，请先处理该申请", 409)
        if not payload.reason.strip():
            raise AppException("请填写续假原因", 400)
        extension = await repository.add(session, EduLeaveExtension(
            org_id=leave.org_id, leave_id=leave.id, previous_to_at=leave.to_at,
            to_at=to_at, reason=payload.reason.strip(), applicant_user_id=user.user_id,
            status_code="draft", created_by=user.user_id, updated_by=user.user_id,
        ))
        await workflow_runtime_service.start(
            business_type_code=BUSINESS_TYPE, business_id=extension.id, org_id=leave.org_id,
            variables={}, current_user=user, session=session, start_comment="提交续假申请",
        )
        await session.commit()
        return StudentLeaveExtensionItem.model_validate(extension)


async def require_extension_applicant(session, leave, user):
    from .service import service
    if not await service.can_apply_extension(session, leave, user):
        raise AppException("只有学生本人或监护人可以发起续假", 403)
