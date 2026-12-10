"""班务待办安排读取契约：本人创建/接收的事项与当前业务可读范围取交集。"""
from sqlalchemy import Date, and_, cast, func, literal, or_, union_all
from sqlmodel import select

from app.modules.education.models import EduClass, EduStudent
from app.modules.todo.models import SysTodo, SysTodoAssignee
from app.modules.user_profile.models import SysUser
from app.framework.datetime_local import LOCAL_TIMEZONE
from .models import EduClassLog, EduClassLogTodo
from .repository import filtered_query, query
from .schemas import LogQuery


def plan_date():
    return cast(func.timezone(LOCAL_TIMEZONE.key, SysTodo.arrived_at), Date)


def plan_query(params, user):
    from .todo_repository import source_ids
    from .todo_types import FEE, INTERVIEW, MONTHLY_INTERVIEW, MANUAL_MONTHLY_INTERVIEW, MONTHLY_HOME_VISIT
    conditions = []
    for key in (FEE, INTERVIEW, MONTHLY_INTERVIEW, MANUAL_MONTHLY_INTERVIEW, MONTHLY_HOME_VISIT):
        sources = source_ids(user, is_fee=key == FEE, is_monthly=key == MONTHLY_INTERVIEW)
        sources = sources.where(EduStudent.org_id == SysTodo.org_id).correlate(SysTodo)
        if params.class_id:
            sources = sources.where(EduClass.id == params.class_id)
        conditions.append(and_(SysTodo.todo_type_key == key, SysTodo.source_id.in_(sources)))
    assigned = select(SysTodoAssignee.id).where(SysTodoAssignee.todo_id == SysTodo.id,
        SysTodoAssignee.org_id == SysTodo.org_id, SysTodoAssignee.user_id == user.user_id).exists()
    stmt = select(SysTodo).where(or_(*conditions), or_(SysTodo.created_by == user.user_id, assigned))
    if params.status_code:
        stmt = stmt.where(SysTodo.status_code == params.status_code)
    if params.keyword:
        stmt = stmt.where(or_(SysTodo.title.icontains(params.keyword, autoescape=True),
            SysTodo.summary.icontains(params.keyword, autoescape=True)))
    if params.log_type:
        stmt = stmt.where(SysTodo.todo_type_key == FEE if params.log_type == "催促缴费" else
            SysTodo.todo_type_key.in_([INTERVIEW, MONTHLY_INTERVIEW, MANUAL_MONTHLY_INTERVIEW]) if params.log_type == "访谈" else
            SysTodo.todo_type_key == MONTHLY_HOME_VISIT if params.log_type == "家访" else False)
    if params.date_from:
        stmt = stmt.where(plan_date() >= params.date_from)
    if params.date_to:
        stmt = stmt.where(plan_date() <= params.date_to)
    return stmt


def combined_query(params, user):
    logs = filtered_query(params, user)
    plans = plan_query(params, user)
    visible_logs = query(user, "class_log:list").with_only_columns(EduClassLog.id)
    linked = select(EduClassLogTodo.id).where(EduClassLogTodo.todo_id == SysTodo.id,
        EduClassLogTodo.org_id == SysTodo.org_id, EduClassLogTodo.log_id.in_(visible_logs)).exists()
    # 同一访谈可完成周/月两项待办，真实日志只出现一次，不再展示其安排占位行。
    plans = plans.where(~linked)
    return union_all(
        logs.with_only_columns(EduClassLog.id.label("id"), literal("log").label("row_kind"),
            EduClassLog.date.label("date"), EduClassLog.created_at.label("created_at")),
        plans.with_only_columns(SysTodo.id.label("id"), literal("todo").label("row_kind"),
            plan_date().label("date"), SysTodo.arrived_at.label("created_at")),
    ).subquery()


async def list_rows(session, params, user):
    combined = combined_query(params, user)
    total = (await session.exec(select(func.count()).select_from(combined))).one()
    # SQLModel 将单参数 select 当作标量查询；显式列出各列才能保留整行。
    entries = (await session.exec(select(combined.c.id, combined.c.row_kind, combined.c.date, combined.c.created_at)
        .order_by(combined.c.date.desc(), combined.c.created_at.desc(), combined.c.id)
        .offset((params.page - 1) * params.page_size).limit(params.page_size))).all()
    log_ids = [entry.id for entry in entries if entry.row_kind == "log"]
    todo_ids = [entry.id for entry in entries if entry.row_kind == "todo"]
    logs = (await session.exec(select(EduClassLog).where(EduClassLog.id.in_(log_ids)))).all()
    rows = (await session.exec(select(SysTodo).where(SysTodo.id.in_(todo_ids)))).all()
    linked = (await session.exec(select(SysTodo, EduClassLogTodo.log_id)
        .join(EduClassLogTodo, EduClassLogTodo.todo_id == SysTodo.id)
        .where(EduClassLogTodo.log_id.in_(log_ids), EduClassLogTodo.org_id == SysTodo.org_id,
            SysTodo.id.in_(plan_query(LogQuery(), user).with_only_columns(SysTodo.id)))
        .order_by(SysTodo.arrived_at.desc(), SysTodo.id))).all()
    all_todo_ids = todo_ids + [todo.id for todo, _ in linked]
    assignments = (await session.exec(select(SysTodoAssignee).join(SysTodo, SysTodo.id == SysTodoAssignee.todo_id)
        .where(SysTodo.id.in_(all_todo_ids), SysTodoAssignee.org_id == SysTodo.org_id))).all()
    user_ids = {todo.created_by for todo in rows + [todo for todo, _ in linked] if todo.created_by} | {a.user_id for a in assignments}
    users = dict((await session.exec(select(SysUser.id, SysUser.display_name).where(
        SysUser.id.in_(user_ids), SysUser.deleted_at.is_(None)))).all())
    return entries, logs, rows, linked, assignments, users, total
