from uuid import UUID, uuid4
from fastapi import status
from app.auth.schemas import AuthenticatedUser
from app.core.exceptions import AppException
from app.framework.db.session import get_session_context
from app.modules.notification_center.service import notify
from .fee_notification_repository import fee_reminder_user_ids
from .fee_notification_schemas import FeeReminderPayload, FeeReminderResult
FEE_REMINDER_SCENE_KEY = "education.fee.reminder"


def _bad_request(message):
    return AppException(message, status_code=status.HTTP_400_BAD_REQUEST)

async def remind_fees(payload: FeeReminderPayload, user: AuthenticatedUser) -> FeeReminderResult:
    if payload.create_followup_todo and not payload.todo_round_key:
        raise _bad_request("同时创建催缴待办时，请提供本轮催缴标识 todo_round_key")
    if payload.mode == "self" and len(payload.students) != 1:
        raise _bad_request("提醒本人只能选择当前学生")
    reminded_by = (user.display_name or user.email or "").strip()
    delivered, unmatched, failed = 0, [], []
    async with get_session_context() as session:
        for student in payload.students:
            if payload.create_followup_todo:
                from app.modules.todo.service import create_in_session
                from app.modules.todo.schemas import TodoCreate
                try:
                    student_id = UUID(student.student_id)
                except ValueError:
                    raise _bad_request("创建催缴待办需要明确的学生 ID")
                # 催缴办理人与学生、监护人分别确定；此入口分配给当前发起人。
                await create_in_session(session, TodoCreate(todo_type_key="education.fee_followup",
                    source_id=student_id, round_key=payload.todo_round_key), user)
            user_ids = await fee_reminder_user_ids(session, student.student_id, student.student_name)
            if not user_ids:
                unmatched.append(student.student_name)
                continue
            fee_summary = "、".join(f"{item.item_name} {item.amount:.2f}元" for item in student.items)
            result = await notify(
                session,
                scene_key=FEE_REMINDER_SCENE_KEY,
                actors={"student_and_guardians": user_ids},
                business_type_code=None,
                payload={
                    "student_id": student.student_id,
                    "student_name": student.student_name,
                    "class_name": student.class_name,
                    "fee_summary": fee_summary,
                    "items": [item.model_dump() for item in student.items],
                    "reminded_by": reminded_by,
                },
                org_id=user.org_id,
                event_key=f"{FEE_REMINDER_SCENE_KEY}:{student.student_id}:{uuid4().hex}"[:128],
                source_module_code="fee",
                created_by=user.user_id,
            )
            if result.created and result.recipient_count:
                delivered += 1
            else:
                failed.append(student.student_name)
        await session.commit()
    return FeeReminderResult(student_count=len(payload.students), delivered_count=delivered, unmatched_names=unmatched, failed_names=failed)
