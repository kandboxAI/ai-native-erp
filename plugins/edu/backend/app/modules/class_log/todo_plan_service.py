"""班务日志与待办占位行共用一张列表，安排不写入真实日志或统计依据。"""
from app.core.exceptions import AppException
from app.framework.datetime_local import local_now, format_display_datetime
from . import todo_plan_repository as repo, todo_repository, repository
from .todo_types import (FEE, MANUAL_MONTHLY_INTERVIEW, MONTHLY_HOME_VISIT,
                         context, interview_due_at, interview_period, monthly_title)


async def list_logs(session, params, user):
    if "class_log:list" not in user.permissions or "edu" not in user.enabled_plugin_keys:
        raise AppException("无权查看班务日志", 403)
    entries, logs, todos, linked, assignments, users, total = await repo.list_rows(session, params, user)
    items = {}

    def assignee_names(todo_ids):
        return sorted({users.get(a.user_id, "已删除用户") for a in assignments if a.todo_id in todo_ids})

    for log in logs:
        data = await repository.item(session, log, full=False)
        origins = [todo for todo, log_id in linked if log_id == log.id]
        data.update(row_kind="log", status_code="completed", status_label="已完成", can_handle=False,
            source_label="、".join(sorted({"手动创建" if todo.created_by else "后台生成" for todo in origins})) or "直接记录",
            assignee_names=assignee_names({todo.id for todo in origins}) or [data["teacher"]],
            due_at=format_display_datetime(interview_due_at(origins[0])) if origins else None, is_overdue=False)
        items[("log", log.id)] = data
    for todo in todos:
        ctx = await context(session, todo.source_id, todo.todo_type_key, user)
        if ctx is None:
            continue
        student, cls, name = ctx
        mine = next((a for a in assignments if a.todo_id == todo.id and a.user_id == user.user_id), None)
        can_handle = bool(todo.status_code == "pending" and mine and mine.status_code == "pending"
            and await context(session, todo.source_id, todo.todo_type_key, user, "class_log:create"))
        log = await todo_repository.completed_log(session, todo, user) if todo.status_code == "completed" else None
        is_fee = todo.todo_type_key == FEE
        title = (monthly_title(todo.todo_type_key, interview_period(todo)[0])
                 if todo.todo_type_key in {MANUAL_MONTHLY_INTERVIEW, MONTHLY_HOME_VISIT} else todo.title)
        arrived_at = format_display_datetime(todo.arrived_at)
        data = {"id": str(todo.id), "row_kind": "todo", "todo_id": str(todo.id),
            "date": arrived_at[:10], "log_type": "催促缴费" if is_fee else "家访" if todo.todo_type_key == MONTHLY_HOME_VISIT else "访谈", "title": title,
            "class_id": str(cls.id), "class_name": todo.summary, "student_id": str(student.id), "student_name": name,
            "teacher": "", "content": "", "parent_summary": "", "parent_visible": False, "published_at": None,
            "created_at": arrived_at, "version": 1, "photos": [], "status_code": todo.status_code,
            "status_label": {"completed": "已完成", "cancelled": "已取消"}.get(todo.status_code)
                or ("待跟进" if is_fee else "待家访" if todo.todo_type_key == MONTHLY_HOME_VISIT else "待约谈"),
            "source_label": "手动创建" if todo.created_by else "后台生成",
            "assignee_names": assignee_names({todo.id}), "due_at": format_display_datetime(interview_due_at(todo)),
            "is_overdue": bool(todo.status_code == "pending" and todo.due_at and todo.due_at < local_now()),
            "can_handle": can_handle, "log_id": str(log.id) if log else None}
        items[("todo", todo.id)] = data
    return {"items": [items[(e.row_kind, e.id)] for e in entries if (e.row_kind, e.id) in items],
        "total": total, "page": params.page, "page_size": params.page_size}
