"""预警查询、范围过滤与持久化；业务状态流转由 warning_service 编排。"""
from datetime import datetime, time

from sqlalchemy import func, or_
from sqlmodel import select

from app.auth.repository import repository as authorization
from app.auth.scope_filters import register_related_scope, scoped_conditions
from app.core.exceptions import AppException
from app.framework.datetime_local import LOCAL_TIMEZONE, local_now
from app.framework.db.models import utc_now
from app.modules.masterdata.models import MdPerson
from app.modules.user_profile.models import SysUser

from .models import EduClass, EduClassHeadTeacher, EduStudent, EduTeacher
from .scope import staff_class_ids
from .warning_models import EduWarnRule, EduWarnTicket as Ticket, EduWarnFollowup as Followup
from .warning_help_models import EduWarningBasis as Basis, EduWarningHelpPlan as Plan, EduWarningHelpMeasure as Measure, EduWarningHelpReview as Review
from .warning_rules import ACTIVE_STATUSES, CLOSED, DEFAULT_THRESHOLDS, RULES, RULE_BY_CODE, STATUS_LABELS, STATUS_CODES, closure_blockers, help_plan_blockers, review_is_current

LIST = "student_warning:list"
HANDLE = "student_warning:handle"
ASSIGN = "student_warning:assign"
REVIEW = "student_warning:review"
RULE = "student_warning:rule"

# 内部帮扶只对负责人员、班主任和任课人员开放；不沿用学生/家长的可见关系。
register_related_scope(Ticket.__tablename__, lambda table, user: or_(
    table.assignee_user_id == user.user_id, table.class_id.in_(staff_class_ids(user)),
    table.id.in_(select(Plan.ticket_id).join(Measure, Measure.plan_id == Plan.id).where(Measure.executor_user_id == user.user_id)),
))
register_related_scope(EduWarnRule.__tablename__, lambda table, user: table.org_id == user.org_id)


def has_permission(user, permission):
    return permission in user.permissions or "*:*:*" in user.permissions


def require(user, permission):
    if not has_permission(user, permission):
        raise AppException("没有此项预警帮扶操作权限", status_code=403)


def conditions(model, user, permission):
    require(user, permission)
    return scoped_conditions(model, user, permission)


def touch(row, actor):
    row.updated_at, row.updated_by = utc_now(), actor


async def save(session, row):
    session.add(row)
    await session.flush()
    return row


def log(session, ticket, actor, note, kind="system", display_name="系统"):
    row = Followup(org_id=ticket.org_id, ticket_id=ticket.id, visitor_name=display_name,
        content=note, kind_code=kind, created_by=actor, updated_by=actor)
    session.add(row)
    return row


async def get_ticket(session, ticket_id, user, permission=LIST, *, lock=False):
    query = select(Ticket).where(Ticket.id == ticket_id, *conditions(Ticket, user, LIST), *conditions(Ticket, user, permission))
    if lock:
        query = query.with_for_update().execution_options(populate_existing=True)
    row = (await session.exec(query)).first()
    if row is None:
        raise AppException("预警不存在或不在你的数据范围内", status_code=404)
    return row


async def ticket_by_no(session, name, user, permission):
    row = (await session.exec(select(Ticket.id).where(Ticket.ticket_no == name, *conditions(Ticket, user, LIST)))).first()
    if row is None:
        raise AppException("预警不存在或不在你的数据范围内", status_code=404)
    return await get_ticket(session, row, user, permission, lock=True)


async def plan_data(session, ticket):
    plan = (await session.exec(select(Plan).where(Plan.ticket_id == ticket.id, Plan.org_id == ticket.org_id))).first()
    measures = [] if plan is None else (await session.exec(select(Measure).where(Measure.plan_id == plan.id,
        Measure.org_id == ticket.org_id).order_by(Measure.created_at, Measure.id))).all()
    reviews = (await session.exec(select(Review).where(Review.ticket_id == ticket.id, Review.org_id == ticket.org_id)
        .order_by(Review.created_at, Review.id))).all()
    return plan, measures, reviews


async def bases(session, ticket):
    return (await session.exec(select(Basis).where(Basis.ticket_id == ticket.id, Basis.org_id == ticket.org_id)
        .order_by(Basis.created_at, Basis.id))).all()


async def student_tickets(session, student_id, org_id):
    return (await session.exec(select(Ticket).where(Ticket.student_id == student_id, Ticket.org_id == org_id,
        Ticket.deleted_at.is_(None)).order_by(Ticket.created_at.desc(), Ticket.id.desc()))).all()


async def rule_rows(session, org_id):
    return (await session.exec(select(EduWarnRule).where(EduWarnRule.org_id == org_id, EduWarnRule.deleted_at.is_(None)))).all()


def settings(rule, code):
    return {"threshold_value": float(rule.threshold_value) if rule and rule.threshold_value is not None else DEFAULT_THRESHOLDS[code],
        "recovery_days": rule.recovery_days if rule else 5, "response_hours": rule.response_hours if rule else 24,
        "review_days": rule.review_days if rule else 14}


async def assignable(session, user_id, org_id):
    candidate = (await session.exec(select(SysUser).where(SysUser.id == user_id, SysUser.org_id == org_id,
        SysUser.is_active.is_(True), SysUser.deleted_at.is_(None)))).first()
    if candidate is None:
        raise AppException("负责人必须是本组织的有效用户", status_code=422)
    grants = await authorization.get_grants(session, candidate.id)
    if any(key not in grants.permissions or grants.permission_scopes.get(key) not in {"all", "organization", "department", "related"}
        for key in (LIST, HANDLE)):
        raise AppException("负责人须拥有预警查询及处理权限，并配置组织或关联数据范围", status_code=422)
    return candidate


async def assignees(session, org_id):
    from app.modules.notification_center.repository import repository as notifications
    eligible = None
    for key in (LIST, HANDLE):
        permission = await notifications.permission_by_key(session, key)
        if permission is None or not permission.is_active:
            return []
        ids = await notifications.user_ids_by_permission(session, permission.id, org_id)
        eligible = ids if eligible is None else eligible & ids
    if not eligible:
        return []
    users = (await session.exec(select(SysUser).where(SysUser.id.in_(eligible), SysUser.org_id == org_id,
        SysUser.deleted_at.is_(None), SysUser.is_active.is_(True)).order_by(SysUser.display_name, SysUser.id))).all()
    result = []
    for user in users:
        try:
            await assignable(session, user.id, org_id)
        except AppException:
            continue
        result.append({"value": str(user.id), "label": user.display_name or "未命名用户"})
    return result


async def default_assignee(session, ticket, facts):
    teacher_users = {fact.teacher_user_id for fact in facts if fact.teacher_user_id}
    candidates = list(teacher_users) if len(teacher_users) == 1 else []
    heads = (await session.exec(select(MdPerson.user_id).join(EduTeacher, EduTeacher.party_id == MdPerson.party_id)
        .join(EduClassHeadTeacher, EduClassHeadTeacher.teacher_id == EduTeacher.id).where(
            EduClassHeadTeacher.class_id == ticket.class_id, EduClassHeadTeacher.org_id == ticket.org_id,
            EduTeacher.org_id == ticket.org_id, EduTeacher.deleted_at.is_(None), MdPerson.deleted_at.is_(None),
            EduClassHeadTeacher.valid_from <= local_now().date(),
            or_(EduClassHeadTeacher.valid_to.is_(None), EduClassHeadTeacher.valid_to > local_now().date())))).all()
    for user_id in [*candidates, *heads]:
        if user_id is None:
            continue
        try:
            return await assignable(session, user_id, ticket.org_id)
        except AppException:
            continue
    return None


async def names(session, ticket):
    row = (await session.exec(select(MdPerson.full_name, EduClass.class_name)
        .select_from(EduStudent).join(MdPerson, MdPerson.party_id == EduStudent.party_id)
        .join(EduClass, EduClass.id == ticket.class_id).where(EduStudent.id == ticket.student_id,
            EduStudent.org_id == ticket.org_id, EduClass.org_id == ticket.org_id,
            EduStudent.deleted_at.is_(None), MdPerson.deleted_at.is_(None), EduClass.deleted_at.is_(None)))).first()
    return row or ("学生记录不可用", "班级记录不可用")


def deadline(ticket, plan):
    if ticket.status_code == "open":
        return ticket.due_at
    return datetime.combine(plan.review_date, time.max, tzinfo=LOCAL_TIMEZONE) if plan else ticket.due_at


def capabilities(ticket, user, measures=()):
    return {"can_handle": has_permission(user, HANDLE) and ticket.assignee_user_id == user.user_id,
        "can_assign": has_permission(user, ASSIGN), "can_review": has_permission(user, REVIEW),
        "can_execute": has_permission(user, HANDLE) and any(item.executor_user_id == user.user_id for item in measures)}


def view(ticket, student_name, class_name, plan=None, user=None):
    rule = RULE_BY_CODE[ticket.rule_code]
    due = deadline(ticket, plan)
    return {"id": str(ticket.id), "name": ticket.ticket_no, "org_id": str(ticket.org_id),
        "student": str(ticket.student_id), "student_name": student_name, "student_group": class_name,
        "class_id": str(ticket.class_id), "term_id": str(ticket.term_id) if ticket.term_id else None,
        "rule": ticket.rule_code, "rule_title": rule.title, "category": ticket.category, "level": ticket.level,
        "status_code": ticket.status_code, "status": "已作废" if ticket.conclusion_code == "invalid" else "特殊结案" if ticket.conclusion_code == "exception" else STATUS_LABELS[ticket.status_code],
        "trigger_date": ticket.trigger_date.isoformat(), "deadline": due.isoformat() if due else "",
        "assignee_user_id": str(ticket.assignee_user_id) if ticket.assignee_user_id else None,
        "owner_name": ticket.owner_name, "is_overdue": ticket.status_code != CLOSED and due is not None and due < utc_now(),
        "is_ready_to_close": ticket.is_ready_to_close, "verified_note": ticket.verified_note,
        "close_note": ticket.close_note, "conclusion_code": ticket.conclusion_code, "source_no": ticket.ticket_no,
        "evidence": ticket.evidence, "rule_snapshot": ticket.rule_snapshot,
        "ai": {"summary": ticket.summary, "root_cause": rule.description, "owner": ticket.owner_name,
            "model": "规则引擎", "suggestions": list(rule.suggestions)},
        **(capabilities(ticket, user) if user else {})}


async def list_warnings(session, user, params):
    filters = conditions(Ticket, user, LIST)
    query = (select(Ticket, MdPerson.full_name, EduClass.class_name, Plan)
        .join(EduStudent, EduStudent.id == Ticket.student_id).join(MdPerson, MdPerson.party_id == EduStudent.party_id)
        .join(EduClass, EduClass.id == Ticket.class_id).outerjoin(Plan, Plan.ticket_id == Ticket.id)
        .where(*filters, EduStudent.org_id == Ticket.org_id, EduClass.org_id == Ticket.org_id,
            MdPerson.deleted_at.is_(None), EduStudent.deleted_at.is_(None), EduClass.deleted_at.is_(None)))
    if params.keyword.strip():
        word = f"%{params.keyword.strip()}%"
        query = query.where(or_(MdPerson.full_name.ilike(word), Ticket.ticket_no.ilike(word), EduClass.class_name.ilike(word)))
    code = STATUS_CODES.get(params.status, params.status)
    if code:
        query = query.where(Ticket.status_code == code)
    if params.level:
        query = query.where(Ticket.level == params.level)
    if params.category:
        query = query.where(Ticket.category == params.category)
    if params.class_id:
        query = query.where(Ticket.class_id == params.class_id)
    if params.assignee_user_id:
        query = query.where(Ticket.assignee_user_id == params.assignee_user_id)
    if params.only_mine:
        query = query.where(or_(Ticket.assignee_user_id == user.user_id,
            Ticket.id.in_(select(Plan.ticket_id).join(Measure, Measure.plan_id == Plan.id).where(Measure.executor_user_id == user.user_id))))
    if params.only_unassigned:
        query = query.where(Ticket.assignee_user_id.is_(None), Ticket.status_code != CLOSED)
    if params.only_active:
        # 顶部预警摘要先在数据库排除结案记录，再分页，避免历史记录挤掉待处理预警。
        query = query.where(Ticket.status_code.in_(ACTIVE_STATUSES))
    if params.only_overdue:
        query = query.where(Ticket.status_code != CLOSED, or_(
            (Ticket.status_code == "open") & (Ticket.due_at < utc_now()),
            (Ticket.status_code != "open") & (Plan.review_date < local_now().date()),
            (Plan.id.is_(None)) & (Ticket.due_at < utc_now())))
    # 汇总和分页使用完全相同的授权、筛选条件，不截取前 500 条冒充全量。
    sub = query.subquery()
    total = (await session.exec(select(func.count()).select_from(sub))).one()
    counts = (await session.exec(select(sub.c.status_code, func.count()).group_by(sub.c.status_code))).all()
    summary = {"total": total, "pending": 0, "following": 0, "reviewing": 0, "closed": 0}
    keys = {"open": "pending", "following": "following", "reviewing": "reviewing", "closed": "closed"}
    for status, count in counts:
        summary[keys[status]] = count
    rows = (await session.exec(query.order_by(Ticket.created_at.desc(), Ticket.id.desc())
        .offset((params.page - 1) * params.page_size).limit(params.page_size))).all()
    return {"list": [view(ticket, student, cls, plan, user) for ticket, student, cls, plan in rows],
        "total": total, "summary": summary, "categories": [rule.category for rule in RULES]}


async def detail(session, ticket, user):
    plan, measures, reviews = await plan_data(session, ticket)
    student, cls = await names(session, ticket)
    data = view(ticket, student, cls, plan, user)
    followups = (await session.exec(select(Followup).where(Followup.ticket_id == ticket.id,
        Followup.org_id == ticket.org_id, Followup.deleted_at.is_(None)).order_by(Followup.created_at, Followup.id))).all()
    users = (await session.exec(select(SysUser.id, SysUser.display_name).where(SysUser.org_id == ticket.org_id,
        SysUser.deleted_at.is_(None)))).all()
    labels = dict(users)
    data.update({"plan": plan.model_dump(mode="json") if plan else None,
        "closure_blockers": closure_blockers(ticket, plan, measures, reviews),
        "review_close_blockers": help_plan_blockers(ticket, plan, measures),
        "exception_close_blockers": closure_blockers(ticket, plan, measures, reviews, exceptional=True),
        "latest_review_is_current": review_is_current(ticket, plan, measures, reviews),
        "measures": [{**item.model_dump(mode="json"), "executor_name": labels.get(item.executor_user_id, "账号不可用"),
            "can_complete": has_permission(user, HANDLE) and user.user_id in {ticket.assignee_user_id, item.executor_user_id}} for item in measures],
        "reviews": [item.model_dump(mode="json") for item in reviews],
        "bases": [item.model_dump(mode="json") for item in await bases(session, ticket)],
        "followups": [{"date": row.created_at.isoformat(), "visitor": row.visitor_name,
            "content": row.content, "kind_code": row.kind_code} for row in followups],
        **capabilities(ticket, user, measures), "assignees": await assignees(session, ticket.org_id)
            if has_permission(user, ASSIGN) or has_permission(user, HANDLE) else []})
    return data


async def pending_notifications(session):
    return (await session.exec(select(Ticket).where(Ticket.status_code.in_(ACTIVE_STATUSES),
        Ticket.deleted_at.is_(None)).order_by(Ticket.id))).all()


async def options(session, user):
    rows = (await session.exec(select(Ticket.class_id, EduClass.class_name, Ticket.assignee_user_id, Ticket.owner_name)
        .join(EduClass, EduClass.id == Ticket.class_id).where(*conditions(Ticket, user, LIST),
            EduClass.org_id == Ticket.org_id, EduClass.deleted_at.is_(None)).distinct())).all()
    classes = {str(cls): label for cls, label, _, _ in rows}
    owners = {str(owner): label for _, _, owner, label in rows if owner}
    return {"classes": [{"value": key, "label": value} for key, value in sorted(classes.items(), key=lambda row: row[1])],
        "assignees": [{"value": key, "label": value} for key, value in sorted(owners.items(), key=lambda row: row[1])]}
