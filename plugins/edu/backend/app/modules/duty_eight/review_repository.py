"""核对使用当前租户内的班级记录；只输出待办所需班级与职责，不输出照片、正文或学生个人信息。

后台仅核对有效任职；本人接口按待办负责人、教师本人及有效任职收敛。
课堂、查寝、卫生复用一天八到既有事实口径；跨模块只读，不改源记录。
"""

from datetime import datetime, time, timedelta
from urllib.parse import urlencode

from sqlalchemy import func, inspect
from sqlalchemy.dialects.postgresql import insert
from sqlmodel import select

from app.core.exceptions import AppException
from app.framework.db.models import utc_now
from app.framework.db.tenant import get_tenant_schema
from app.framework.datetime_local import local_now
from app.modules.class_log.models import EduClassLog
from app.modules.education.models import EduClass, EduClassHeadTeacher, EduTeacher
from app.modules.education.scope import _open
from app.modules.masterdata.models import MdPerson
from app.modules.patrol.models import PatrolRecord
from app.modules.patrol.repository import record_area_condition
from app.modules.user_profile.models import SysUser
from app.modules.notification_center.models import NtfNotification
from app.modules.todo.models import SysTodo, SysTodoAssignee

from . import repository as duty_repo
from .review_models import EduDutyReviewBatch as Batch, EduDutyReviewTask as Task
from .review_rules import CHECK_TIMEZONE, RETIRED_RULES, RULE_BY_KEY, TODO_TYPE_KEY, missing_summary


async def ready(session):
    """未执行模型迁移的环境不启动检查；不在后台自动创建表。"""
    connection = await session.connection()
    return await connection.run_sync(lambda conn: all(
        inspect(conn).has_table(table.__tablename__, schema=get_tenant_schema())
        for table in (Batch, Task, SysTodo, SysTodoAssignee)
    ))


async def assignments(session, day):
    statement = (
        select(EduClass, EduTeacher.id, SysUser.id)
        .join(EduClassHeadTeacher, (EduClassHeadTeacher.class_id == EduClass.id) & (EduClassHeadTeacher.org_id == EduClass.org_id))
        .join(EduTeacher, EduTeacher.id == EduClassHeadTeacher.teacher_id)
        .join(MdPerson, MdPerson.party_id == EduTeacher.party_id)
        .join(SysUser, SysUser.id == MdPerson.user_id)
        .where(_open(EduClassHeadTeacher, day), EduClass.deleted_at.is_(None), EduClass.is_active.is_(True),
               EduTeacher.deleted_at.is_(None), EduTeacher.is_active.is_(True), MdPerson.deleted_at.is_(None),
               SysUser.deleted_at.is_(None), SysUser.is_active.is_(True))
        .distinct().order_by(EduClass.org_id, EduClass.id, EduTeacher.id)
    )
    return (await session.exec(statement)).all()


async def claim_batch(session, org_id, day):
    statement = insert(Batch).values(org_id=org_id, check_date=day).on_conflict_do_nothing(
        index_elements=["org_id", "check_date"]
    ).returning(Batch.id)
    return (await session.exec(statement)).scalar_one_or_none()


async def finish_batch(session, batch_id, assignments_count, task_count):
    batch = await session.get(Batch, batch_id)
    batch.assignment_count, batch.task_count = assignments_count, task_count
    session.add(batch)


async def daily_evidence(session, cls, teacher_id, day):
    punches, attendance, hygiene, residents, lines, _ = await duty_repo.evidence(
        session, [cls.id], day, pairs=[(cls.id, teacher_id)]
    )
    result = {p.slot_key: True for p in punches if p.org_id == cls.org_id}
    result["rollcall"] = bool(attendance)
    expected = {(assignment_id, student_id) for _, assignment_id, student_id in residents}
    result["dorm"] = expected <= {(assignment_id, student_id) for assignment_id, student_id, _ in lines}
    result.update({f"hygiene_{r.slot_key}": True for r in hygiene})
    return result


async def has_log(session, cls, user_id, rule, start, end):
    statement = select(func.count()).select_from(EduClassLog).where(
        EduClassLog.org_id == cls.org_id, EduClassLog.class_id == cls.id,
        EduClassLog.created_by == user_id, EduClassLog.deleted_at.is_(None),
        EduClassLog.date >= start, EduClassLog.date <= end, EduClassLog.log_type == rule.log_type,
    )
    if rule.key == "talk":
        statement = statement.where(EduClassLog.student_id.is_not(None))
    return (await session.exec(statement)).one() > 0


async def has_patrol(session, org_id, user_id, day):
    start = datetime.combine(day, time.min, tzinfo=CHECK_TIMEZONE)
    count = (await session.exec(select(func.count()).select_from(PatrolRecord).where(
        PatrolRecord.org_id == org_id, PatrolRecord.inspector_user_id == user_id, record_area_condition("logistics"),
        PatrolRecord.checked_at >= start, PatrolRecord.checked_at < start + timedelta(days=1),
    ))).one()
    return count > 0


async def save_missing(session, cls, teacher_id, user_id, rule, start, end, day):
    if end < local_now().date():
        return False
    statement = insert(Task).values(
        org_id=cls.org_id, class_id=cls.id, teacher_id=teacher_id, assignee_user_id=user_id,
        rule_key=rule.key, period_start=start, period_end=end, check_date=day,
    ).on_conflict_do_nothing(index_elements=["teacher_id", "class_id", "rule_key", "period_start"]).returning(Task.id)
    return (await session.exec(statement)).scalar_one_or_none() is not None


async def pending(session, org_id, *, unpublished_only=False):
    statement = select(Task, EduClass).join(
        EduClass, (EduClass.id == Task.class_id) & (EduClass.org_id == Task.org_id)
    ).where(Task.org_id == org_id, Task.status_code == "pending", EduClass.deleted_at.is_(None),
            Task.rule_key.not_in(RETIRED_RULES), Task.period_end >= local_now().date())
    if unpublished_only:
        statement = statement.where(~select(SysTodo.id).where(
            SysTodo.todo_type_key == TODO_TYPE_KEY, SysTodo.source_id == Task.id,
            SysTodo.org_id == Task.org_id,
        ).exists())
    return (await session.exec(statement)).all()


async def overdue(session):
    return (await session.exec(select(Task).where(
        Task.status_code == "pending", Task.period_end < local_now().date(),
    ))).all()


async def pending_for_log(session, user, body):
    keys = [rule.key for rule in RULE_BY_KEY.values() if rule.log_type == body.log_type]
    return (await session.exec(own_statement(user).where(
        Task.status_code == "pending", Task.class_id == body.class_id,
        Task.rule_key.in_(keys), Task.period_start <= body.date, Task.period_end >= body.date,
        Task.period_end >= local_now().date(),
    ))).all()


async def unified_todo(session, task):
    """只读取本模块发布的投影，状态写入由 todo 公开服务负责。"""
    return (await session.exec(select(SysTodo).where(
        SysTodo.todo_type_key == TODO_TYPE_KEY, SysTodo.source_id == task.id,
        SysTodo.org_id == task.org_id,
    ))).first()


async def own_task(session, user, task_id):
    return (await session.exec(own_statement(user).where(Task.id == task_id))).first()


async def reminder_exists(session, org_id, event_key):
    """只核对本组织本次汇总的事件是否已生成；不读取通知内容或他人消息。"""
    return (await session.exec(select(NtfNotification.id).where(
        NtfNotification.org_id == org_id, NtfNotification.event_key == event_key,
    ).limit(1))).first() is not None


def mark_handled(session, task, status, *, user_id=None, note=""):
    task.status_code = status
    task.handled_at = task.updated_at = utc_now()
    task.handled_by = task.updated_by = user_id
    task.handling_note = note
    session.add(task)


def own_statement(user):
    # 本人任务不依赖角色名称，也不会授予源业务页面或其他班级的读取权限。
    return select(Task, EduClass.class_name).join(
        EduClass, (EduClass.id == Task.class_id) & (EduClass.org_id == Task.org_id)
    ).join(EduTeacher, EduTeacher.id == Task.teacher_id).where(
        Task.assignee_user_id == user.user_id, EduTeacher.party_id == user.party_id,
        EduTeacher.deleted_at.is_(None), EduTeacher.is_active.is_(True), EduClass.deleted_at.is_(None),
        select(EduClassHeadTeacher.id).where(
            EduClassHeadTeacher.class_id == Task.class_id, EduClassHeadTeacher.teacher_id == Task.teacher_id,
            EduClassHeadTeacher.org_id == Task.org_id, _open(EduClassHeadTeacher, local_now().date()),
        ).exists(),
    )


async def list_own(session, user, params):
    statement = own_statement(user)
    if params.status_code != "all":
        statement = statement.where(Task.status_code == params.status_code)
    if params.status_code == "pending":
        statement = statement.where(Task.period_end >= local_now().date())
    if params.class_id:
        statement = statement.where(Task.class_id == params.class_id)
    if params.task_id:
        statement = statement.where(Task.id == params.task_id)
    total = (await session.exec(select(func.count()).select_from(statement.subquery()))).one()
    rows = (await session.exec(statement.order_by(Task.created_at.desc(), Task.id.desc())
        .offset((params.page - 1) * params.page_size).limit(params.page_size))).all()
    return {"items": [item(task, name) for task, name in rows], "total": total,
            "page": params.page, "page_size": params.page_size}


async def require_own(session, user, task_id):
    row = (await session.exec(own_statement(user).where(Task.id == task_id).with_for_update(of=Task))).first()
    if row is None:
        raise AppException("待办不存在或无权处理", 404)
    return row


def item(task, class_name):
    rule = RULE_BY_KEY[task.rule_key]
    source_query = {"duty_review": "1", "class_id": str(task.class_id), "class_name": class_name,
                    "teacher_id": str(task.teacher_id), "date": str(task.period_start),
                    "date_from": str(task.period_start), "date_to": str(min(task.period_end, local_now().date())),
                    "rule_key": rule.key}
    if rule.log_type:
        source_query["log_type"] = rule.log_type
    if rule.source == "hygiene":
        source_query["slot_key"] = rule.key.removeprefix("hygiene_")
    entry_query = {**source_query, "open_create": "1", "entry_title": f"{rule.title}工作记录",
                   "entry_date": str(min(task.period_end, local_now().date()))}
    entry_path = "/students/tasks" if rule.source in {"punch", "patrol"} else rule.web_path
    mobile_target = f"{rule.path}?{urlencode(source_query)}"
    if rule.source in {"punch", "patrol", "log"}:
        mobile_target = "/pages/class-log-form/index?" + urlencode({
            "class_id": str(task.class_id), "date": str(min(task.period_end, local_now().date())),
            "log_type": rule.log_type, "title": f"{rule.title}工作记录"})
    elif rule.source == "attendance":
        mobile_target = f"/pages/attendance-form/index?{urlencode(source_query)}"
    elif rule.key == "phone_return":
        # 发还须选择已有收取批次，不能进入创建收取批次的表单。
        mobile_target = f"/pages/phone-records/index?{urlencode({'class_id': str(task.class_id)})}"
    return {"id": str(task.id), "class_id": str(task.class_id), "class_name": class_name,
            "rule_key": rule.key, "title": rule.title, "period_start": str(task.period_start),
            "period_end": str(task.period_end), "check_date": str(task.check_date),
            "status_code": "expired" if task.status_code == "pending" and task.period_end < local_now().date() else task.status_code,
            "summary": missing_summary(rule, task.period_start, task.period_end),
            "handling_note": task.handling_note, "created_at": task.created_at.isoformat(),
            "target": mobile_target, "web_target": f"{rule.web_path}?{urlencode(source_query)}",
            "web_entry_target": f"{entry_path}?{urlencode(entry_query)}"}
