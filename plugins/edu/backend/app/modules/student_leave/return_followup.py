"""三轮未归提醒后的人工核实；共用来源行锁和通用待办，不重复推送。"""
from datetime import UTC, timedelta
from app.core.exceptions import AppException
from app.framework.datetime_local import local_now, format_display_datetime
from app.framework.db.session import get_session_context
from app.modules.todo import lifecycle_service as lifecycle, service as todos
from app.modules.todo.registry import TodoType
from .repository import repository, touch

TYPE_KEY = "student_leave.return_followup"
REQUIRED = {"student_leave:detail", "student_leave:return"}


def aware(value):
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value


def same_cycle(leave):
    return leave.return_reminder_due_at_snapshot is not None and aware(leave.return_reminder_due_at_snapshot) == aware(leave.to_at)


def needs_followup(leave, now):
    return (leave.leave_scope_code == "off_campus" and leave.status_code == "approved"
            and leave.returned_at is None and aware(leave.to_at) <= aware(now)
            and same_cycle(leave) and leave.return_reminder_closed_at is None
            and (leave.return_reminder_count >= 3 or aware(now) >= aware(leave.to_at) + timedelta(hours=3)))


async def can_handle(session, leave, user):
    if not REQUIRED.issubset(user.permissions):
        return False
    return (await repository.get_scoped(session, leave.id, user, "detail") is not None
            and await repository.get_scoped(session, leave.id, user, "return") is not None)


async def sync(session, leave, actor_id=None):
    now = local_now()
    active = needs_followup(leave, now)
    recipients = set()
    if active:
        candidates = set(await repository.return_followup_teachers(session, leave, now.date()))
        candidates.update(await repository.return_staff_candidates(session, leave.org_id))
        for user_id, user in (await lifecycle.recipient_contexts(session, candidates) if candidates else {}).items():
            if await can_handle(session, leave, user):
                recipients.add(user_id)
    await lifecycle.sync_source(session, type_key=TYPE_KEY, row=leave, active=active, user_ids=recipients,
        title="请假未归核实", summary=f"请假单 {leave.request_no} 尚未确认返校，请核实；关闭提醒不等于销假。",
        actor_id=actor_id, arrived_at=now, due_at=None)


async def sources(session, user):
    return repository.return_followup_sources(user, local_now()) if REQUIRED.issubset(user.permissions) else lifecycle.empty_sources()


async def present(session, todo, user):
    if not REQUIRED.issubset(user.permissions):
        return None
    leave = await repository.get_scoped(session, todo.source_id, user, "detail")
    if leave is None or not await can_handle(session, leave, user):
        return None
    if todo.status_code == "pending" and not needs_followup(leave, local_now()):
        return None
    info = await repository.display_info(session, leave)
    summary = f"{info.get('student_name') or '学生'} · {leave.request_no} · 应返校 {format_display_datetime(leave.to_at)}。"
    summary += "已停止自动推送，请核实。关闭提醒不代表学生已返校。"
    if leave.return_reminder_close_reason:
        summary += f"核实记录：{leave.return_reminder_close_reason}"
    return {"summary": summary, "open_label": "请假详情", "targets": {
        "web": f"/students/leave/applications?leave_id={leave.id}", "miniapp": f"/pages/leave-detail/index?id={leave.id}"},
        "actions": [{"key": "confirm_returned", "label": "确认已返校并销假"},
                    {"key": "close_return_reminders", "label": "已核实，关闭提醒", "input": True}]}


async def execute(todo_id, action_key, body, user):
    if action_key not in {"confirm_returned", "close_return_reminders"} or not REQUIRED.issubset(user.permissions):
        raise AppException("无权执行未归核实操作", 403)
    async with get_session_context() as session:
        pair = await todos.assigned_todo(session, todo_id, user.user_id)
        if pair is None or pair[0].todo_type_key != TYPE_KEY:
            raise AppException("核实待办不存在或无权办理", 404)
        # 来源→待办的锁序与扫描、直接销假保持一致。
        leave = await repository.get_scoped(session, pair[0].source_id, user, "return", for_update=True)
        if leave is None or not await can_handle(session, leave, user):
            raise AppException("无权处理这张请假单", 403)
        pair = await todos.assigned_todo(session, todo_id, user.user_id, lock=True)
        if (pair is None or pair[0].status_code != "pending" or pair[1].status_code != "pending"
                or pair[0].source_id != leave.id or pair[0].org_id != leave.org_id
                or pair[0].todo_type_key != TYPE_KEY or not needs_followup(leave, local_now())):
            raise AppException("核实待办已结束或请假时段已变化，请刷新", 409)
        if action_key == "confirm_returned":
            from .service import service
            await service.mark_returned_in_session(session, leave, user)
        else:
            comment = (body.comment or "").strip()
            if not comment or len(comment) > 1000:
                raise AppException("请填写1至1000字的核实及关闭原因；关闭提醒不代表返校", 422)
            leave.return_reminder_closed_at = local_now()
            leave.return_reminder_closed_by = user.user_id
            leave.return_reminder_close_reason = comment
            touch(leave, user.user_id)
            session.add(leave)
            await sync(session, leave, user.user_id)
        await session.commit()
        return {"status": "returned" if action_key == "confirm_returned" else "reminders_closed"}


async def reconcile_pending(session, excluded=()):
    for leave in await repository.return_followup_pending_rows(session, lifecycle.pending_source_ids([TYPE_KEY]), excluded):
        await sync(session, leave)


TODO_TYPE = TodoType(TYPE_KEY, "请假未归核实", present, execute, sources)
