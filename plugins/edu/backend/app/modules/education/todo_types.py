"""学生催缴和班主任学期出账待办。"""
from datetime import datetime, time
from hashlib import sha256
from uuid import UUID

from app.core.exceptions import AppException
from app.framework.datetime_local import LOCAL_TIMEZONE
from app.framework.db.session import get_session_context
from app.modules.message_bus.service import enqueue_event
from app.modules.notification_center.repository import repository as accounts
from app.modules.todo import service as todos
from app.modules.todo.registry import TodoType
from .action_todo_repository import empty_sources, source_tables_available
from .action_todos import TODO_TYPES as ACTION_TODO_TYPES
from .lesson_resource_todos import TODO_TYPES as RESOURCE_TODO_TYPES
from .safety_home_checkins import TODO_TYPE as HOME_CHECKIN_TODO
from .collection_repository import TERM_BILLS_ISSUED, TERM_ISSUE_TABLES, repository
from .family_notice_repository import head_teacher_user_ids

COLLECTION_REMINDER = "education.collection_payment"
TERM_COLLECTION_TODO = "education.term_collection"


async def sources(session, user):
    return repository.student_sources(user.user_id)


async def present(session, todo, user):
    if not await repository.owns_student(session, user.user_id, todo.source_id, todo.org_id):
        return None
    return {"actions": [{"key": "acknowledge", "label": "我已知晓"}]}


async def execute(todo_id, action_key, body, user):
    async with get_session_context() as session:
        pair = await todos.assigned_todo(session, todo_id, user.user_id, lock=True)
        if pair is None or action_key != "acknowledge":
            raise AppException("待办不存在或无法办理", 404)
        todo, assignee = pair
        if (todo.todo_type_key != COLLECTION_REMINDER or todo.status_code != "pending"
                or assignee.status_code != "pending" or not await present(session, todo, user)):
            raise AppException("待办已处理或当前不可办理", 409)
        await todos.finish(session, todo, status_code="completed", user_id=user.user_id)
        await session.commit()
        return {"status_code": todo.status_code}


async def publish_term_collection_todos(session, *, org_id, term_name, due_date, issued_by_class, created_by):
    for (class_id, class_name), bill_ids in issued_by_class.items():
        recipients = await accounts.active_user_ids(
            session, await head_teacher_user_ids(session, class_id), org_id,
        )
        if not recipients:
            continue
        bill_ids = sorted(map(str, bill_ids))
        event = enqueue_event(
            session, producer_module_code="education", event_type_code=TERM_BILLS_ISSUED,
            routing_key="education.term_bills_issued",
            payload={"class_id": str(class_id), "bill_ids": bill_ids}, created_by=created_by,
        )
        batch_key = sha256(",".join(bill_ids).encode()).hexdigest()
        deadline = datetime.combine(due_date, time.max, tzinfo=LOCAL_TIMEZONE) if due_date else None
        await todos.publish(
            session, user_ids=recipients, org_id=org_id, source_id=event.id,
            todo_type_key=TERM_COLLECTION_TODO, dedup_key=f"{TERM_COLLECTION_TODO}:{class_id}:{batch_key}",
            title="缴费待办", summary=f"{class_name} · {term_name} · 新增 {len(bill_ids)} 张账单",
            due_at=deadline, created_by=created_by, updated_by=created_by,
        )


async def term_collection_sources(session, user):
    if not await source_tables_available(session, *TERM_ISSUE_TABLES):
        return empty_sources()
    return repository.term_issue_sources(user)


async def term_collection_item(session, todo, user):
    if not await source_tables_available(session, *TERM_ISSUE_TABLES):
        return None
    remaining = await repository.term_issue_remaining(session, todo.source_id, user)
    if not remaining:
        return None
    return {
        "summary": f"{todo.summary} · 剩余 {remaining} 人待处理",
        "open_miniapp_directly": True,
        "targets": {
            "web": f"/students/fee-collections?issue_key={todo.id}",
            "miniapp": f"/pages/fee-collection/index?issue_key={todo.id}",
        },
    }


async def execute_term_collection(todo_id, action_key, body, user):
    raise AppException("请通过班级收款登记处理缴费待办", 409)


async def term_issue_context(session, todo_id, user):
    pair = await todos.assigned_todo(session, todo_id, user.user_id)
    if pair is None or pair[0].todo_type_key != TERM_COLLECTION_TODO:
        raise AppException("缴费待办不存在或无权访问", 404)
    payload = await repository.term_issue_payload(session, pair[0].source_id, user)
    if not payload:
        raise AppException("缴费待办不存在或无权访问", 404)
    return UUID(payload["class_id"]), {UUID(bill_id) for bill_id in payload["bill_ids"]}


from .league_workflow import INTERVIEW_TYPE, REGISTRATION_TYPE, VOLUNTEER_TYPE

TODO_TYPES = [
    VOLUNTEER_TYPE,
    INTERVIEW_TYPE,
    REGISTRATION_TYPE,
    *ACTION_TODO_TYPES,
    *RESOURCE_TODO_TYPES,
    HOME_CHECKIN_TODO,
    TodoType(COLLECTION_REMINDER, "缴费提醒", present, execute, sources),
    TodoType(TERM_COLLECTION_TODO, "缴费待办", term_collection_item,
             execute_term_collection, term_collection_sources),
]
