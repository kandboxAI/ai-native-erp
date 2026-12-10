"""凌晨记录核对与本人待办处理；所有 SQL 留在 Repository。"""

from collections import defaultdict
from datetime import date
from types import SimpleNamespace

from app.core.exceptions import AppException
from app.framework.datetime_local import local_now
from app.framework.db.session import get_session_context
from app.modules.notification_center.service import notify
from app.modules.todo import service as todos

from . import review_repository as repo
from .review_rules import RULES, RULE_BY_KEY, check_day, period_bounds
from .todo_types import publish_pending


async def mark_handled(session, task, status, *, user_id=None, note=""):
    repo.mark_handled(session, task, status, user_id=user_id, note=note)
    todo = await repo.unified_todo(session, task)
    if todo is not None and todo.status_code == "pending":
        await todos.finish(session, todo, status_code="cancelled" if status == "expired" else "completed", user_id=user_id)


async def reconcile_log(session, user, body):
    """日志保存后按原证据口径关闭本人的有效履职待办，与日志一起提交。"""
    if not any(rule.log_type == body.log_type for rule in RULES):
        return
    if not await repo.ready(session):
        return
    for task, _ in await repo.pending_for_log(session, user, body):
        cls = SimpleNamespace(id=task.class_id, org_id=task.org_id)
        rule = RULE_BY_KEY[task.rule_key]
        end = min(task.period_end, local_now().date())
        if await repo.has_log(session, cls, user.user_id, rule, task.period_start, end):
            task.check_date = end
            await mark_handled(session, task, "recorded", user_id=user.user_id)


async def remind_pending(session, org_id, day, assignments):
    """每天每位班主任一条汇总；重复执行可补发尚未产生的站内提醒。"""
    responsible = {(cls.id, teacher_id, user_id) for cls, teacher_id, user_id in assignments}
    counts = defaultdict(int)
    created = 0
    for task, _ in await repo.pending(session, org_id):
        if (task.class_id, task.teacher_id, task.assignee_user_id) in responsible and task.status_code == "pending" and task.period_start <= day:
            counts[task.assignee_user_id] += 1
    for user_id, count in counts.items():
        event_key = f"edu_safe.duty_review:{org_id}:{day}:{user_id}"
        if await repo.reminder_exists(session, org_id, event_key):
            continue
        result = await notify(
            session, scene_key="edu_safe.duty_review.reminder", recipients=[user_id],
            actors={"homeroom_teacher": [user_id]}, org_id=org_id,
            business_type_code="edu_safe_duty_review", event_key=event_key,
            source_module_code="student_affairs", redirect_url="/students/duty-eight",
            payload={"title": "一天八到：履职记录待核实",
                     "content": f"截至{day}，您有{count}项班主任履职记录待核实（含本周、本月事项）。请进入“一天八到”查看、补充记录或填写说明。缺少记录不代表未履职。",
                     "targets": {"web": "/students/duty-eight", "miniapp": "/pages/duty-eight/index?review=1"}},
        )
        created += int(result.created)
    return created


async def recorded(session, cls, teacher_id, user_id, rule, start, end, cache):
    if rule.source == "log":
        return await repo.has_log(session, cls, user_id, rule, start, end)
    if rule.source == "patrol":
        return await repo.has_patrol(session, cls.org_id, user_id, start) or await repo.has_log(session, cls, user_id, rule, start, end)
    key = (cls.id, teacher_id, start)
    if key not in cache:
        cache[key] = await repo.daily_evidence(session, cls, teacher_id, start)
    if cache[key].get(rule.key, False):
        return True
    # 允许本人按职责补录班务日志；与现场打卡分开留痕，不伪造原打卡时间。
    if rule.source == "punch":
        return await repo.has_log(session, cls, user_id, rule, start, end)
    return False


async def run_review(*, day: date | None = None):
    """框架负责租户上下文和 EDU 启用检查；每个组织每天只提交一轮。"""
    # 手动入口可在两点前生成当天事项，仍复用批次和周期去重。
    day = day or check_day(local_now())
    if day is not None and day > local_now().date():
        raise AppException("不能生成未来日期的履职待办", 422)
    async with get_session_context() as session:
        if not await repo.ready(session):
            return
        # 逾期清理不受凌晨两点及当日生成批次限制，跨日后下一轮即可关闭。
        overdue = await repo.overdue(session)
        cache = {}
        for task in overdue:
            rule = RULE_BY_KEY[task.rule_key]
            cls = SimpleNamespace(id=task.class_id, org_id=task.org_id)
            # 其他业务可能在当天已登记，先核对原周期，避免把已有记录误记为逾期。
            found = await recorded(session, cls, task.teacher_id, task.assignee_user_id,
                                   rule, task.period_start, task.period_end, cache)
            await mark_handled(session, task, "recorded" if found else "expired")
        if overdue:
            await session.commit()
        if day is None:
            return
        grouped = defaultdict(list)
        processed, skipped, task_count, reminder_count = 0, 0, 0, 0
        for assignment in await repo.assignments(session, day):
            grouped[assignment[0].org_id].append(assignment)
        for org_id, assignments in grouped.items():
            batch_id = await repo.claim_batch(session, org_id, day)
            if batch_id is None:
                skipped += 1
                # 升级前的待核实事项补入统一待办，不删除旧业务记录。
                await publish_pending(session, org_id, assignments)
                # 旧批次也能补齐新增的汇总提醒，不重建待办；通知按事件标识去重。
                reminder_count += await remind_pending(session, org_id, day, assignments)
                await session.commit()
                continue
            cache, created = {}, 0
            # 补录以后，旧的待核实事项也重新核对；人工说明和不适用不被覆盖。
            for task, cls in await repo.pending(session, org_id):
                rule = RULE_BY_KEY[task.rule_key]
                end = min(task.period_end, day)
                if await recorded(session, cls, task.teacher_id, task.assignee_user_id, rule, task.period_start, end, cache):
                    await mark_handled(session, task, "recorded")
                task.check_date = end
                session.add(task)
            for cls, teacher_id, user_id in assignments:
                for rule in RULES:
                    start, end = period_bounds(rule, day)
                    if not await recorded(session, cls, teacher_id, user_id, rule, start, min(end, day), cache):
                        created += await repo.save_missing(session, cls, teacher_id, user_id, rule, start, end, day)
            await repo.finish_batch(session, batch_id, len(assignments), created)
            await publish_pending(session, org_id, assignments)
            reminder_count += await remind_pending(session, org_id, day, assignments)
            # 批次标记与待办一起提交，失败回滚后下一轮可以重试。
            await session.commit()
            processed += 1
            task_count += created
        return {"check_date": str(day), "processed_org_count": processed,
                "skipped_org_count": skipped, "created_task_count": task_count,
                "created_reminder_count": reminder_count}


async def list_tasks(user, params):
    async with get_session_context() as session:
        if not await repo.ready(session):
            raise AppException("履职核对尚未完成数据库升级，请联系管理员", 503)
        return await repo.list_own(session, user, params)


async def handle_task(user, task_id, body):
    async with get_session_context() as session:
        if not await repo.ready(session):
            raise AppException("履职核对尚未完成数据库升级，请联系管理员", 503)
        task, name = await repo.require_own(session, user, task_id)
        if task.status_code == "pending" and task.period_end < local_now().date():
            await mark_handled(session, task, "expired")
            await session.commit()
        if task.status_code != "pending":
            return repo.item(task, name)
        result_message = "待办已处理"
        if task.rule_key == "phone_return":
            await mark_handled(session, task, "exempt", user_id=user.user_id, note="手机发还已无需系统登记")
        elif body.action == "recheck":
            # 班级标识和组织由已授权的待办取得，不接受客户端指定核对范围。
            cls = SimpleNamespace(id=task.class_id, org_id=task.org_id)
            rule = RULE_BY_KEY[task.rule_key]
            end = min(task.period_end, local_now().date())
            if await recorded(session, cls, task.teacher_id, user.user_id, rule, task.period_start, end, {}):
                await mark_handled(session, task, "recorded", user_id=user.user_id)
                result_message = "已找到对应记录，待办已完成"
            else:
                # 缺记录是正常核对结果，不是请求参数错误；保持待核实。
                task.check_date = end
                session.add(task)
                result_message = "核对完成，仍未找到对应记录，已保留为待核实；可补充记录或填写情况说明"
        else:
            await mark_handled(session, task, "exempt" if body.action == "exempt" else "explained",
                               user_id=user.user_id, note=body.note)
        await session.commit()
        return {**repo.item(task, name), "result_message": result_message}
