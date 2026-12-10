from datetime import datetime, time, timedelta
from urllib.parse import urlencode

from app.core.exceptions import AppException
from app.framework.datetime_local import local_now
from app.framework.db.ids import uuid7
from app.framework.db.session import get_session_context
from app.modules.todo.registry import TodoType
from app.modules.todo import service as todos
from app.modules.notification_center.repository import repository as notifications
from app.modules.notification_center.service import notify
from . import todo_repository as repo
from .schemas import LogSave

FEE = "education.fee_followup"
INTERVIEW = "education.weekly_interview"
MONTHLY_INTERVIEW = "education.monthly_interview"
MONTHLY_HOME_VISIT = "education.monthly_home_visit"
# 手动约谈独立于后台排程，避免额外限制班主任身份或被扫描自动完成。
MANUAL_MONTHLY_INTERVIEW = "education.manual_monthly_interview"


def monthly_title(type_key, day):
    return f"{day.month}月{'家访' if type_key == MONTHLY_HOME_VISIT else '约谈'}"


def interview_period(todo):
    end = todo.due_at.astimezone(local_now().tzinfo).date()
    # 兼容旧待办的次月零点和新待办的当月月底，周期上界统一为次月一日。
    if todo.todo_type_key in {MONTHLY_INTERVIEW, MANUAL_MONTHLY_INTERVIEW, MONTHLY_HOME_VISIT} and end.day != 1:
        end = (end.replace(day=1) + timedelta(days=32)).replace(day=1)
    start = ((end - timedelta(days=1)).replace(day=1) if todo.todo_type_key in {MONTHLY_INTERVIEW, MANUAL_MONTHLY_INTERVIEW, MONTHLY_HOME_VISIT}
             else end - timedelta(days=7))
    return start, end


def interview_due_at(todo):
    if todo.todo_type_key in {MONTHLY_INTERVIEW, MANUAL_MONTHLY_INTERVIEW, MONTHLY_HOME_VISIT} and todo.due_at:
        return datetime.combine(interview_period(todo)[1], time.min, tzinfo=local_now().tzinfo) - timedelta(seconds=1)
    return todo.due_at


async def context(session, source_id, type_key, user, permission="class_log:list"):
    if permission not in user.permissions:
        return None
    if type_key == FEE and "education:fee:view" not in user.permissions:
        return None
    return await repo.student_context(session, source_id, user, permission, is_fee=type_key == FEE,
                                      is_monthly=type_key == MONTHLY_INTERVIEW)


async def create(session, body, user):
    ctx = await context(session, body.source_id, body.todo_type_key, user)
    if ctx is None:
        raise AppException("学生不存在或无权创建该业务待办", 404)
    student, cls, name = ctx
    from app.auth.scope_filters import ensure_org_access
    ensure_org_access(user, cls.org_id, "todo:create")
    now = local_now()
    if body.todo_type_key == FEE and not await repo.has_outstanding_fees(session, student.id, user):
        raise AppException("该学生当前没有可催缴的欠费", 409)
    round_key = body.round_key
    due_at = body.due_at
    if body.todo_type_key == INTERVIEW:
        monday = now.date() - timedelta(days=now.weekday())
        round_key = monday.isoformat()
        due_at = datetime.combine(monday + timedelta(days=7), time.min, tzinfo=now.tzinfo)
    elif body.todo_type_key in {MANUAL_MONTHLY_INTERVIEW, MONTHLY_HOME_VISIT}:
        start = now.date().replace(day=1)
        end = (start + timedelta(days=32)).replace(day=1)
        round_key = start.strftime("%Y-%m")
        due_at = datetime.combine(end, time.min, tzinfo=now.tzinfo) - timedelta(seconds=1)
        if body.todo_type_key == MANUAL_MONTHLY_INTERVIEW:
            round_key = f"{round_key}:{uuid7()}"
    user_ids = set(body.user_ids)
    if user_ids - await notifications.active_user_ids(session, user_ids, cls.org_id):
        raise AppException("所选办理人不可用或不属于该组织", 422)
    roles = await notifications.roles_by_ids(session, body.role_ids)
    if len(roles) != len(set(body.role_ids)) or any(not role.is_active for role in roles.values()):
        raise AppException("所选角色不存在或已停用", 422)
    for role_id in body.role_ids:
        user_ids |= await notifications.user_ids_by_role(session, role_id, cls.org_id)
    if not body.user_ids and not body.role_ids:
        user_ids = {user.user_id}
    if not user_ids:
        raise AppException("所选范围内没有可用办理人", 422)
    label = {FEE: "学费催缴", INTERVIEW: "本周约谈", MANUAL_MONTHLY_INTERVIEW: "月度约谈",
             MONTHLY_HOME_VISIT: "月度家访"}[body.todo_type_key]
    title = (monthly_title(body.todo_type_key, now)
             if body.todo_type_key in {MANUAL_MONTHLY_INTERVIEW, MONTHLY_HOME_VISIT} else f"{name} · {label}")
    todo = await todos.publish(session, user_ids=user_ids, org_id=cls.org_id,
        todo_type_key=body.todo_type_key, source_id=student.id,
        dedup_key=f"{body.todo_type_key}:{student.id}:{round_key}",
        title=title, summary=cls.class_name, due_at=due_at,
        created_by=user.user_id, updated_by=user.user_id)
    if body.notify_assignees and todo.status_code == "pending":
        await notify(session, scene_key="todo.assigned", recipients=list(user_ids), recipient_limit=list(user_ids),
            org_id=cls.org_id, source_module_code="student_affairs", created_by=user.user_id,
            event_key=f"todo.assigned:{todo.id}", redirect_url=f"/workbench?tab=todos&todo_id={todo.id}",
            payload={"title": title if body.todo_type_key in {MANUAL_MONTHLY_INTERVIEW, MONTHLY_HOME_VISIT} else label, "content": "您有一项待办，请登录查看并办理。",
                     "targets": {"web": f"/workbench?tab=todos&todo_id={todo.id}",
                                 "miniapp": f"/pages/todo-handle/index?id={todo.id}"}})
    return todo


async def present(session, todo, user):
    ctx = await context(session, todo.source_id, todo.todo_type_key, user)
    if ctx is None:
        return None
    student, cls, name = ctx
    is_fee = todo.todo_type_key == FEE
    is_home_visit = todo.todo_type_key == MONTHLY_HOME_VISIT
    label = "学费催缴" if is_fee else (
        f"{interview_period(todo)[0]:%Y年%m月}{'家访' if is_home_visit else '约谈'}" if todo.todo_type_key in {MONTHLY_INTERVIEW, MANUAL_MONTHLY_INTERVIEW, MONTHLY_HOME_VISIT} else "本周约谈")
    is_manual_monthly = todo.todo_type_key in {MANUAL_MONTHLY_INTERVIEW, MONTHLY_HOME_VISIT}
    if is_manual_monthly:
        label = monthly_title(todo.todo_type_key, interview_period(todo)[0])
    record_title = label if is_manual_monthly else f"{label}记录"
    params = {"open_create": "1", "class_id": str(cls.id), "student_id": str(student.id),
              "log_type": "催促缴费" if is_fee else "家访" if is_home_visit else "访谈", "todo_id": str(todo.id)}
    actions = []
    if is_fee and "class_log:create" in user.permissions:
        if await context(session, todo.source_id, todo.todo_type_key, user, "class_log:create"):
            actions = [{"key": "record_followup", "label": "记录跟进", "input": True},
                       {"key": "complete_followup", "label": "完成跟进", "input": True}]
    mobile_params = {"class_id": str(cls.id), "student_id": str(student.id),
                     "log_type": params["log_type"], "title": "学费催缴跟进" if is_fee else record_title}
    if not is_fee:
        mobile_params["todo_id"] = str(todo.id)
    if is_fee:
        bills = await repo.outstanding_bills(session, student.id, user)
        amount = sum(bill.balance_amount for bill in bills)
        summary = f"{cls.class_name} · 当前欠费 {amount:.2f} 元 · {len(bills)} 笔待缴账单"
    else:
        # 展示待办的原周期，填写日期也必须落在该周期内。
        start, end = interview_period(todo) if todo.due_at else (None, None)
        period = f"{start:%Y-%m-%d} 至 {(end - timedelta(days=1)):%Y-%m-%d}" if start else label
        summary = f"{cls.class_name} · {'家访' if is_home_visit else '约谈'}周期：{period} · 需填写{params['log_type']}记录"
        params["title"] = record_title
        # 过期补录默认带入原周期最后一天，避免新月份的日期被服务端拒绝。
        record_date = min(local_now().date(), end - timedelta(days=1)) if end else local_now().date()
        params["date"] = mobile_params["date"] = record_date.isoformat()
    targets = {"web": "/students/tasks?" + urlencode(params),
               "miniapp": "/pages/class-log-form/index?" + urlencode(mobile_params)}
    if todo.status_code != "pending":
        log = await repo.completed_log(session, todo, user)
        targets = ({"web": "/students/tasks?" + urlencode({"log_id": str(log.id)}),
                    "miniapp": f"/pages/class-log-detail/index?id={log.id}"} if log else {})
        prefix = f"{cls.class_name} · " if is_fee else f"{cls.class_name} · {'家访' if is_home_visit else '约谈'}周期：{period} · "
        if todo.status_code == "cancelled" and todo.todo_type_key in {MONTHLY_INTERVIEW, MANUAL_MONTHLY_INTERVIEW}:
            summary = prefix + "已取消"
        else:
            summary = prefix + ("已完成，查看办理记录" if log else "关联记录不可用或无权查看")
    if is_manual_monthly:
        summary = f"{name} · {summary}"
    return {"title": label if is_manual_monthly else f"{name} · {label}", "summary": summary,
            "due_at": interview_due_at(todo),
            "targets": targets,
            "open_miniapp_directly": todo.todo_type_key in {MONTHLY_INTERVIEW, MANUAL_MONTHLY_INTERVIEW},
            "actions": actions}


async def execute(todo_id, action_key, body, user):
    from .service import service
    async with get_session_context() as session:
        pair = await todos.assigned_todo(session, todo_id, user.user_id, lock=True)
        if pair is None:
            raise AppException("待办不存在或无权办理", 404)
        todo, assignee = pair
        if todo.status_code != "pending" or assignee.status_code != "pending":
            raise AppException("待办已办理，请刷新列表", 409)
        if todo.todo_type_key != FEE or action_key not in {"record_followup", "complete_followup"}:
            raise AppException("请进入业务详情办理", 422)
        ctx = await context(session, todo.source_id, todo.todo_type_key, user, "class_log:create")
        if ctx is None:
            raise AppException("当前无权办理该学生的催缴跟进", 403)
        if not body.comment:
            raise AppException("请填写跟进情况或完成原因", 422)
        student, cls, _ = ctx
        result = await service.save_in_session(session, LogSave(class_id=cls.id, student_id=student.id,
            date=local_now().date(), log_type="催促缴费", title="学费催缴跟进", content=body.comment), user)
        if action_key == "complete_followup":
            from uuid import UUID
            await repo.link_log(session, todo, UUID(str(result["id"])), user.user_id)
            await todos.finish(session, todo, status_code="completed", user_id=user.user_id)
        await session.commit()
        return {"log_id": result["id"], "status_code": todo.status_code}


async def fee_sources(session, user):
    return repo.source_ids(user, is_fee=True)


async def interview_sources(session, user):
    return repo.source_ids(user, is_fee=False)


async def monthly_interview_sources(session, user):
    return repo.source_ids(user, is_fee=False, is_monthly=True)


TODO_TYPES = [TodoType(FEE, "学费催缴", present, execute, fee_sources, create),
              TodoType(INTERVIEW, "本周约谈", present, execute, interview_sources, create),
              TodoType(MONTHLY_INTERVIEW, "本月约谈", present, execute, monthly_interview_sources),
              TodoType(MANUAL_MONTHLY_INTERVIEW, "月度约谈", present, execute, interview_sources, create),
              TodoType(MONTHLY_HOME_VISIT, "月度家访", present, execute, interview_sources, create)]
