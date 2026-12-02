"""工单处理和验收接入 Core 统一待办。"""

from app.core.exceptions import AppException
from app.modules.todo.registry import TodoType

from . import repository, service


async def sources(type_key, session, user):
    return await repository.repository.pending_user_ticket_ids(session, user.user_id, type_key)


async def present(type_key, session, todo, user):
    ticket = await repository.repository.get(session, todo.source_id, user)
    if ticket is None:
        return None
    if type_key == "ticket.handling":
        actions = [{"key": "accept", "label": "开始处理"}] if ticket.status_code in {"open", "assigned"} else [{"key": "complete", "label": "提交验收", "input": True}]
        summary = "请处理工单并提交验收。"
    else:
        actions = [{"key": "approve", "label": "验收通过"}, {"key": "reject", "label": "退回处理", "input": True}]
        summary = "请核对处理结果后完成验收。"
    return {"summary": summary, "targets": {"web": f"/tkt/tickets?id={ticket.id}"}, "actions": actions, "ticket_no": ticket.ticket_no, "status_name": service.STATUS_LABELS.get(ticket.status_code, ticket.status_code)}


async def execute(todo_id, action_key, body, user):
    if action_key not in {"accept", "start", "complete", "submit", "approve", "reject"}:
        raise AppException("当前待办操作不可用", 409)
    return await service.execute_todo(todo_id, action_key, user, getattr(body, "comment", None))


async def handling_sources(session, user):
    return await sources("ticket.handling", session, user)


async def review_sources(session, user):
    return await sources("ticket.review", session, user)


TODO_TYPES = [
    TodoType("ticket.handling", "工单处理", lambda session, todo, user: present("ticket.handling", session, todo, user), execute, handling_sources),
    TodoType("ticket.review", "工单验收", lambda session, todo, user: present("ticket.review", session, todo, user), execute, review_sources),
]
