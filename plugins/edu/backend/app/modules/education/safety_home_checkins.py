"""放假到家打卡的班级名单、学生与家长待办及办理规则。"""
from collections import defaultdict

from app.core.exceptions import AppException
from app.framework.db.models import utc_now
from app.framework.db.session import get_session_context
from app.modules.todo import service as todos
from app.modules.todo.registry import TodoType

from . import safety_notice_repository as repo
from .safety_notice_models import EduSafetyHomeCheckin as Checkin

TYPE_KEY = "education.holiday_home_checkin"
TITLE = "平安到家打卡"
ACTION = "confirm_home"


def checkin_summary(title):
    instruction = "请在安全到家后确认。"
    return f"{title}\n{instruction}" if title else instruction


async def publish_assignees(session, row, user_ids, title, actor=None):
    await todos.publish(
        session, user_ids=user_ids, org_id=row.org_id, source_id=row.id,
        todo_type_key=TYPE_KEY, dedup_key=f"{TYPE_KEY}:{row.id}", title=TITLE,
        summary=checkin_summary(title),
        created_by=actor, updated_by=actor,
    )


async def publish_roster(session, batch, audience, title):
    accounts = account_ids_by_student(audience)
    for row in await repo.record_checkin_roster(session, batch, audience):
        if accounts[row.student_id]:
            await publish_assignees(session, row, accounts[row.student_id], title)


def account_ids_by_student(audience):
    accounts = defaultdict(set)
    for person in audience:
        if person["user_id"]:
            accounts[person["student_id"]].add(person["user_id"])
    return accounts


async def fill_missing_accounts(session, batch, audience, title, actor):
    now = utc_now()
    accounts = {a["student_id"]: a["user_id"] for a in audience if not a["is_guardian"] and a["user_id"]}
    guardians = account_ids_by_student(a for a in audience if a["is_guardian"])
    for row in await repo.checkin_roster(session, batch):
        if row.checked_in_at:
            continue
        student_user_id = row.student_user_id or accounts.get(row.student_id)
        has_guardian = row.has_guardian_account or bool(guardians[row.student_id])
        if row.student_user_id != student_user_id or row.has_guardian_account != has_guardian:
            row.student_user_id = student_user_id
            row.has_guardian_account = has_guardian
            row.updated_at, row.updated_by = now, actor
            await repo.save(session, row)
        assignees = guardians[row.student_id] | ({student_user_id} if student_user_id else set())
        if assignees:
            await publish_assignees(session, row, assignees, title, actor)


async def statistics(session, notification_id, user):
    batch = await repo.checkin_batch(session, notification_id, user)
    if batch is None:
        raise AppException("到家打卡批次不存在或不在授权范围内", 404)
    roster = await repo.checkin_roster(session, batch)
    items = [{"student_id": row.student_id, "student_name": row.student_name_snapshot,
              "status": "已打卡" if row.checked_in_at else "未打卡",
              "has_account": row.student_user_id is not None or row.has_guardian_account,
              "checked_in_at": row.checked_in_at} for row in roster]
    confirmed = sum(row.checked_in_at is not None for row in roster)
    return {"class_name": batch.class_name_snapshot, "total": len(items), "confirmed_count": confirmed,
            "pending_count": sum(item["has_account"] and item["checked_in_at"] is None for item in items),
            "no_account_count": sum(not item["has_account"] for item in items),
            "items": items}


async def sources(session, user):
    return repo.authorized_checkins(user.user_id, Checkin.id).where(Checkin.checked_in_at.is_(None))


async def present(session, todo, user):
    pair = await repo.authorized_checkin(session, user.user_id, todo.source_id, todo.org_id)
    if pair is None:
        return None
    row, title = pair
    # 用原通知标题重新生成摘要，已下发待办也不再显示旧截止时间。
    is_student = row.student_user_id == user.user_id
    summary = checkin_summary(title) if is_student else f"{title or TITLE}\n请在{row.student_name_snapshot}安全到家后确认。"
    if row.checked_in_at:
        return {"summary": f"{summary}\n到家打卡已提交。"}
    return {
        "summary": summary,
        "priority_summary": "到家后确认安全。",
        "actions": [{"key": ACTION, "label": "我已安全到家" if is_student else f"确认{row.student_name_snapshot}已安全到家"}],
    }


async def execute(todo_id, action_key, body, user):
    async with get_session_context() as session:
        pair = await todos.assigned_todo(session, todo_id, user.user_id, lock=True)
        if pair is None or pair[0].todo_type_key != TYPE_KEY or action_key != ACTION:
            raise AppException("到家打卡待办不存在或无权办理", 404)
        todo, assignee = pair
        source = await repo.authorized_checkin(session, user.user_id, todo.source_id, todo.org_id)
        if source is None:
            raise AppException("仅学生本人或收到该待办的有效家长可以提交到家打卡", 403)
        row, _ = source
        if row.checked_in_at:
            return {"checked_in_at": row.checked_in_at}
        now = utc_now()
        if todo.status_code != "pending" or assignee.status_code != "pending":
            raise AppException("到家打卡待办已关闭", 409)
        row.checked_in_at = row.updated_at = now
        row.checked_in_by = row.updated_by = user.user_id
        await repo.save(session, row)
        await todos.finish(session, todo, status_code="completed", user_id=user.user_id)
        await session.commit()
        return {"checked_in_at": now}


TODO_TYPE = TodoType(TYPE_KEY, TITLE, present, execute, sources)
