"""履职事项接入统一待办；两端详情沿用本人履职核对及业务权限。"""
from datetime import datetime, time

from app.core.exceptions import AppException
from app.framework.datetime_local import local_now
from app.modules.todo import service as todos
from app.modules.todo.registry import TodoType

from . import review_repository as repo
from .review_models import EduDutyReviewTask as Task
from .review_rules import CHECK_TIMEZONE, RULE_BY_KEY, TODO_TYPE_KEY, missing_summary


async def publish_pending(session, org_id, assignments):
    responsible = {(cls.id, teacher_id, user_id) for cls, teacher_id, user_id in assignments}
    for task, cls in await repo.pending(session, org_id, unpublished_only=True):
        if (task.class_id, task.teacher_id, task.assignee_user_id) not in responsible:
            continue
        await todos.publish(session, user_ids=[task.assignee_user_id], org_id=task.org_id,
            todo_type_key=TODO_TYPE_KEY, source_id=task.id, dedup_key=f"{TODO_TYPE_KEY}:{task.id}",
            title=f"{cls.class_name} · {RULE_BY_KEY[task.rule_key].title}",
            summary=missing_summary(RULE_BY_KEY[task.rule_key], task.period_start, task.period_end),
            arrived_at=task.created_at,
            due_at=datetime.combine(task.period_end, time.max, tzinfo=CHECK_TIMEZONE))


async def present(session, todo, user):
    row = await repo.own_task(session, user, todo.source_id)
    if row is None or row[0].org_id != todo.org_id:
        return None
    task, class_name = row
    item = repo.item(task, class_name)
    # PC 待处理项直接进入所属业务填写页，班级、周期及职责沿用原入口参数。
    pending = item["status_code"] == "pending"
    web_target = item["web_entry_target"] if pending else f"/students/duty-eight?review_task_id={task.id}"
    return {"summary": item["summary"] if pending else task.handling_note or ("已逾期" if item["status_code"] == "expired" else "已找到对应记录"),
            "open_miniapp_directly": pending,
            "targets": {"web": web_target,
                        "miniapp": item["target"] if pending else
                        f"/pages/duty-eight/index?class_id={task.class_id}&review_task_id={task.id}"}}


async def sources(session, user):
    if not await repo.ready(session):
        return []
    # 查询时即排除跨周期事项，避免等待后台清理后才从待办和数量中消失。
    return repo.own_statement(user).where(Task.period_end >= local_now().date()).with_only_columns(Task.id).order_by(None)


async def execute(todo_id, action_key, body, user):
    raise AppException("请进入履职待办详情填写记录或情况说明", 409)


TODO_TYPES = [TodoType(TODO_TYPE_KEY, "班主任履职", present, execute, sources)]
