"""学生离校联办服务，协议与 SQL 分离。"""
from uuid import UUID
from app.core.exceptions import AppException
from app.framework.db.session import get_session_context
from . import student_archive_repository as repository
from .fee_notification_schemas import FeeReminderPayload
from .fee_notification_service import remind_fees
from .student_archive_schemas import ExitCreate
from .student_exit_service import student_exit_service


def require(user, permission):
    if permission not in user.permissions:
        raise AppException(f"缺少权限：{permission}", status_code=403)


class StudentArchiveService:
    async def remind(self, payload, user):
        require(user, "student:list")
        require(user, "student:fees:view")
        require(user, "notification_center:fee_remind")
        async with get_session_context() as session:
            students = await repository.reminder_students(session, payload.student_id, payload.line_ids, payload.mode, user)
        if not students:
            raise AppException("没有可提醒的欠费")
        result = await remind_fees(FeeReminderPayload(mode=payload.mode, students=students), user)
        return result.model_dump(mode="json")

    async def apply(self, payload: ExitCreate, user):
        return await student_exit_service.apply(payload, user)

    async def prepare(self, exit_id, user, starter_choices=None):
        return await student_exit_service.prepare(exit_id, user, starter_choices)

    async def update(self, exit_id, payload, user):
        return await student_exit_service.update(exit_id, payload, user)

    async def process(self, exit_id: UUID, event, user, department=None, note=None, approved=True, is_refund_required=None):
        return await student_exit_service.process(exit_id, event, user, department, note, approved, is_refund_required)

service = StudentArchiveService()
