"""按剩余工作日分批随机安排，每月覆盖一轮；后台扫描可重复执行。"""
import logging
from calendar import monthrange
from datetime import datetime, time, timedelta
from hashlib import sha256
from math import ceil

from fastapi import HTTPException

from app.auth.service import build_authenticated_user
from app.framework.datetime_local import local_now
from app.framework.db.session import get_session_context
from app.modules.notification_center.service import notify
from app.modules.todo import service as todos
from . import monthly_interview_repository as repo
from .todo_repository import link_log
from .todo_types import MONTHLY_INTERVIEW, interview_period

logger = logging.getLogger(__name__)


def daily_batch(day, contexts, recorded, existing):
    if day.weekday() >= 5:
        return []
    scheduled = {todo.source_id for todo in existing}
    # 月份和学生组成稳定的随机顺序，重启或同日重复扫描不会重新抽一批。
    recorded_ids = {student_id for _, student_id in recorded}
    remaining = list({ctx[0].id: ctx for ctx in contexts.values()
                      if ctx[0].id not in recorded_ids and ctx[0].id not in scheduled}.values())
    remaining.sort(key=lambda ctx: sha256(f"{day:%Y-%m}:{ctx[1].id}:{ctx[0].id}".encode()).digest())
    workdays = sum((day + timedelta(days=i)).weekday() < 5
                   for i in range(monthrange(day.year, day.month)[1] - day.day + 1))
    today_count = sum(todo.arrived_at.astimezone(local_now().tzinfo).date() == day for todo in existing)
    # 将今天已发的数量计入本日总量，避免每小时扫描都再发一批；月中启用按剩余天数安排。
    count = max(0, ceil((len(remaining) + today_count) / workdays) - today_count)
    return remaining[:count]


async def remind(session, todo, cls, user):
    await notify(session, scene_key="todo.assigned", recipients=[user.user_id], recipient_limit=[user.user_id],
        org_id=cls.org_id, source_module_code="student_affairs",
        event_key=f"todo.assigned:{todo.id}:{user.user_id}",
        redirect_url=f"/workbench?tab=todos&todo_id={todo.id}",
        payload={"title": f"{interview_period(todo)[0]:%Y年%m月}约谈", "content": "您有一项学生约谈待办，请登录查看并办理。",
            "targets": {"web": f"/workbench?tab=todos&todo_id={todo.id}",
                        "miniapp": f"/pages/todo-handle/index?id={todo.id}"}})


async def schedule_for_user(session, user, now):
    if "edu" not in user.enabled_plugin_keys or not {"class_log:list", "class_log:create", "class_log:detail"}.issubset(user.permissions):
        return 0
    day = now.date()
    next_month = (day.replace(day=1) + timedelta(days=32)).replace(day=1)
    end = datetime.combine(next_month, time.min, tzinfo=now.tzinfo)
    contexts, recorded, existing, assigned = await repo.snapshot(session, user, day, end)
    by_student = {student.id: (student, cls, name) for student, cls, name in contexts.values()}
    for todo in existing:
        if todo.status_code != "pending" or todo.source_id not in by_student:
            continue
        student, cls, _ = by_student[todo.source_id]
        # 任职变更后将原待办分配给当前班主任，旧办理人仍受实时业务范围校验。
        if todo.id not in assigned:
            await todos.publish(session, user_ids={user.user_id}, org_id=todo.org_id,
                todo_type_key=MONTHLY_INTERVIEW, source_id=todo.source_id,
                dedup_key=todo.dedup_key, title=todo.title, due_at=todo.due_at)
        log = recorded.get((cls.id, student.id))
        if log:
            pair = await todos.assigned_todo(session, todo.id, user.user_id, lock=True)
            if pair and pair[0].status_code == "pending":
                await link_log(session, pair[0], log.id)
                await todos.finish(session, pair[0], status_code="completed", user_id=log.created_by)
        elif todo.id not in assigned:
            await remind(session, todo, cls, user)
    selected = daily_batch(day, contexts, recorded, existing)
    for student, cls, name in selected:
        todo = await todos.publish(session, user_ids={user.user_id}, org_id=cls.org_id,
            todo_type_key=MONTHLY_INTERVIEW, source_id=student.id,
            dedup_key=f"{MONTHLY_INTERVIEW}:{student.id}:{day:%Y-%m}",
            title=f"{name} · {day:%Y年%m月}约谈", summary=cls.class_name, due_at=end - timedelta(seconds=1))
        if todo.status_code == "pending":
            await remind(session, todo, cls, user)
    return len(selected)


async def schedule_monthly_interviews():
    now = local_now()
    async with get_session_context() as session:
        month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        overdue = await repo.overdue(session, month_start)
        for todo in overdue:
            await todos.finish(session, todo, status_code="cancelled")
        if overdue:
            await session.commit()
        claims_list = await repo.candidates(session, now.date())
    for claims in claims_list:
        try:
            user = await build_authenticated_user(claims)
        except HTTPException:
            continue  # 停用账号或已移出租户的成员不生成任务。
        try:
            async with get_session_context() as session:
                await schedule_for_user(session, user, now)
                await session.commit()
        except Exception:
            logger.exception("月度约谈扫描失败，保留其他班主任的处理结果")
