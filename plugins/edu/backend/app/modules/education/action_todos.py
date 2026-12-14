"""教务业务待办。来源仍由业务处理，待办随办理环节增减。"""

import logging
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from functools import partial
from typing import Callable

from app.auth.repository import repository as auth
from app.core.exceptions import AppException
from app.framework.datetime_local import LOCAL_TIMEZONE, local_now, to_local_datetime
from app.framework.db.ids import uuid7
from app.framework.db.session import get_session_context
from app.modules.todo import service as todos
from app.modules.todo.registry import TodoType

from . import action_todo_repository as repo

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Stage:
    key: str
    label: str
    permission: str
    read_permission: str
    model: type
    query: Callable
    web: str = ""
    miniapp: str = ""
    direct: bool = True
    time_sensitive: bool = False
    extra_tables: tuple[str, ...] = ()
    scope: type | None = None

    @property
    def scope_model(self):
        return self.scope or self.model

    @property
    def type_key(self):
        return f"education.{self.key}"


SCHEDULE = "education:schedule-change:"
LEAVE = "education:teacher-leave:"
CHECK = "education:teaching-check:"
EVALUATION = "education:lesson-evaluation:"
GRADE = "education:grade:"
HOMEWORK = "homework_collection:"

STAGES = (
    Stage("schedule_counterpart", "调代课待确认", SCHEDULE+"apply", SCHEDULE+"view",
        repo.EduScheduleChange, partial(repo.schedule_query, True),
        "/education/schedule-changes?record_id={id}&org_id={org_id}",
        "/pages/schedule-change-detail/index?id={id}&org_id={org_id}", time_sensitive=True),
    Stage("schedule_review", "调代课待审批", SCHEDULE+"approve", SCHEDULE+"view",
        repo.EduScheduleChange, partial(repo.schedule_query, False),
        "/education/schedule-changes?record_id={id}&org_id={org_id}",
        "/pages/schedule-change-detail/index?id={id}&org_id={org_id}",
        direct=False, time_sensitive=True),
    Stage("teacher_leave_review", "教师请假待审批", LEAVE+"approve", LEAVE+"view",
        repo.EduTeacherLeave, repo.leave_query,
        "/education/teacher-leaves?record_id={id}", "/pages/teacher-leave/index?id={id}",
        direct=False, time_sensitive=True, extra_tables=("edu_teacher_leave_item",)),
    Stage("lesson_plan_submit", "教案待提交", "lesson_plan:submit", "lesson_plan:list",
        repo.EduLessonPlanAssignment, repo.plan_query, "/education/lesson-plan-check?record_id={id}",
        extra_tables=("edu_lesson_plan_check_task", "edu_lesson_plan_requirement")),
    Stage("rectification_submit", "教学整改待办理", CHECK+"submit", CHECK+"view",
        repo.EduTeachingRectification, partial(repo.rectification_query, False),
        "/education/teaching-checks?record_id={id}"),
    Stage("rectification_review", "教学整改待复核", CHECK+"review", CHECK+"view",
        repo.EduTeachingRectification, partial(repo.rectification_query, True),
        "/education/teaching-checks?record_id={id}"),
    Stage("lesson_evaluation_submit", "听评课待评价", EVALUATION+"score", EVALUATION+"view",
        repo.EduLessonEvaluationAssignment, partial(repo.evaluation_query, False),
        "/education/lesson-evaluations?record_id={id}&assignment_id={source_id}",
        extra_tables=("edu_eval_lesson_task",), scope=repo.EduLessonEvaluationTask),
    Stage("lesson_evaluation_review", "听评课待审核", EVALUATION+"approve", EVALUATION+"view",
        repo.EduLessonEvaluationAssignment, partial(repo.evaluation_query, True),
        "/education/lesson-evaluations?record_id={id}&assignment_id={source_id}",
        direct=False, extra_tables=("edu_eval_lesson_task",), scope=repo.EduLessonEvaluationTask),
    Stage("grade_review", "考试成绩待发布", GRADE+"review", GRADE+"view",
        repo.EduExamRegister, partial(repo.grade_query, True), "/education/exam-grades?exam_id={id}", direct=False),
    Stage("grade_resubmit", "班级成绩待录入", GRADE+"entry", GRADE+"view",
        repo.EduExamClassSheet, partial(repo.grade_query, False), "/education/exam-grades/sheets?exam_id={id}&sheet_id={source_id}"),
    Stage("homework_submit", "作业待提交", HOMEWORK+"submit", HOMEWORK+"list",
        repo.EduHomeworkRecipient, partial(repo.homework_query, False), miniapp="/pages/homework-detail/index?id={id}",
        extra_tables=("edu_homework_task", "edu_res_homework_policy"), scope=repo.EduHomeworkTask),
    Stage("homework_correct", "作业待订正", HOMEWORK+"submit", HOMEWORK+"list",
        repo.EduHomeworkRecipient, partial(repo.homework_query, True), miniapp="/pages/homework-detail/index?id={id}",
        extra_tables=("edu_homework_task", "edu_res_homework_correction"), scope=repo.EduHomeworkTask),
)


def date_text(value):
    if value is None:
        return ""
    local = to_local_datetime(value) if isinstance(value, datetime) else value
    day = f"{local.month}月{local.day}日"
    return f"{day} {local:%H:%M}" if isinstance(local, datetime) else day


def date_range(start, end):
    if not start or not end or start == end:
        return date_text(start or end)
    if isinstance(start, datetime) and isinstance(end, datetime):
        local_start, local_end = to_local_datetime(start), to_local_datetime(end)
        if local_start.date() == local_end.date():
            return f"{date_text(local_start)}–{local_end:%H:%M}"
    return f"{date_text(start)} 至 {date_text(end)}"


def fact(label, value):
    return f"{label} {value}" if value else ""


def summary(stage, row, *, include_people=True):
    title = " · ".join(filter(None, (stage.label, row["caption"])))
    person = row["person"] if include_people else None
    other_person = row["other_person"] if include_people else None
    context = [fact("班级", row["klass"]), fact("科目", row["course"])]
    timing = []
    if stage.key.startswith("schedule_"):
        kind = {"swap": "调课", "substitute": "代课", "self_study": "改自习"}.get(row["caption"], "调代课")
        action = "待确认" if stage.key == "schedule_counterpart" else "待审批"
        title = " · ".join(filter(None, (f"{kind}{action}", row["course"])))
        context = [fact("申请教师", person), fact("代课教师" if kind == "代课" else "对方教师", other_person),
            fact("班级", row["klass"])]
        original = " ".join(filter(None, (date_text(row["starts"]), row["slot"])))
        timing = [fact("原课次", original), fact("原教室", row["place"]), fact("调整至", date_text(row["ends"]))]
    elif stage.key == "teacher_leave_review":
        context = [fact("请假教师", person), fact("所属学校", row["place"])]
        remaining = f"{row['remaining']} 节待安排" if row["remaining"] else "无待安排课次"
        impact = f"影响 {row['total']} 节课，{remaining}" if row["total"] else "不影响课次"
        timing = [fact("请假时间", date_range(row["starts"], row["ends"])), impact]
    elif stage.key.startswith("lesson_evaluation_"):
        context += [fact("授课教师", person), fact("评课人", other_person)]
        lesson = " ".join(filter(None, (date_text(row["starts"]), row["slot"])))
        timing = [fact("听课时间", lesson), fact("教室", row["place"])]
    elif stage.key.startswith("grade_"):
        context.append(fact("登记教师", person))
        exam_date = date_range(row["starts"], row["ends"])
        timing = [fact("考试日期", exam_date) if exam_date else fact("提交时间", date_text(row["submitted"]))]
    elif stage.key == "lesson_plan_submit":
        context.append(f"已交 {row['total'] - row['remaining']} / {row['total']} 份")
        if row["returned"]:
            context.append(f"{row['returned']} 份待补交")
        timing = [fact("截止", date_text(row["deadline"]))]
    elif stage.key.startswith("rectification_"):
        context.append(fact("责任人", person))
        timing = [fact("整改期限", date_text(row["ends"]))]
    elif stage.key.startswith("homework_"):
        context.append(fact("发布教师", person))
        timing = [fact("截止", date_text(row["deadline"]))]
    lines = [" · ".join(filter(None, group)) for group in (context, timing)]
    return title[:256].rstrip(" ·"), "\n".join(filter(None, lines))


def deadline(stage, row):
    if row["deadline"] is not None:
        return row["deadline"]
    if stage.key.startswith("schedule_") and row["starts"]:
        return datetime.combine(row["starts"], row["clock"] or time.min, LOCAL_TIMEZONE)
    if isinstance(row["ends"], date) and stage.key.startswith("rectification_"):
        return datetime.combine(row["ends"], time.max, LOCAL_TIMEZONE)
    return None


def priority(stage, due, now):
    if stage.time_sensitive and due and due <= now + timedelta(days=2):
        return "urgent"
    return "important" if stage.time_sensitive or stage.key.startswith("rectification_") else "normal"


async def sources(stage, session, user):
    return await repo.source_ids(session, stage, user)


async def present(stage, session, todo, user):
    row = await repo.detail(session, stage, todo, user)
    if row is None:
        return None
    arguments = {"id": row["record_id"], "source_id": row["source_id"], "org_id": row["org_id"]}
    targets = {platform: path.format(**arguments)
        for platform, path in (("web", stage.web), ("miniapp", stage.miniapp)) if path}
    title, body = summary(stage, row)
    _, priority_summary = summary(stage, row, include_people=False)
    return {"title": title, "summary": body, "priority_summary": priority_summary,
        "targets": targets, "open_miniapp_directly": bool(stage.miniapp)}


async def execute(*_):
    raise AppException("请从待办进入原业务办理", 409)


TODO_TYPES = [
    TodoType(stage.type_key, stage.label, partial(present, stage), execute, partial(sources, stage))
    for stage in STAGES
]


def scope_allows(stage, grants, account, organizations, org_id):
    for permission in {stage.permission, stage.read_permission}:
        if permission not in grants.permissions:
            return False
        scope = grants.permission_scopes.get(permission, grants.data_scope_code)
        if not stage.direct and scope not in {"all", "organization", "department"}:
            return False
        if (scope != "all" and account.org_access_mode_code != "all"
                and org_id != account.org_id and org_id not in organizations):
            return False
    return True


async def sync_stage(session, stage):
    if not await repo.ready_and_lock(session, stage.type_key, (stage.model.__tablename__, *stage.extra_tables)):
        return
    pending = await todos.pending_for_type(session, stage.type_key)
    eligible_reviewers = await repo.approval_users(session, stage.permission) if not stage.direct else set()
    identities = {}
    by_org = {}
    remaining = set(pending)
    cancelled = set()
    now = local_now()
    cursor = None
    seen_sources = set()
    while rows := await repo.pending_page(session, stage, cursor, 300):
        cursor = rows[-1]["source_id"]
        candidates = {row["assignee_id"] for row in rows if row["assignee_id"]} if stage.direct else eligible_reviewers
        unknown = candidates - identities.keys()
        for id in unknown:
            identities[id] = None
        for id, account in (await repo.login_users(session, unknown)).items():
            grants = await auth.get_grants(session, id)
            organizations = {row.org_id for row in await auth.get_user_orgs(session, id)}
            identities[id] = (grants, account, organizations)
        for row in rows:
            id, org_id = row["source_id"], row["org_id"]
            if id in seen_sources:
                continue
            seen_sources.add(id)
            if stage.direct:
                identity = identities.get(row["assignee_id"])
                recipients = {row["assignee_id"]} if identity and scope_allows(stage, *identity, org_id) else set()
            else:
                if org_id not in by_org:
                    by_org[org_id] = {id for id in eligible_reviewers
                        if identities.get(id) and scope_allows(stage, *identities[id], org_id)}
                recipients = by_org[org_id]
            if not recipients:
                cancelled.add(id)
                continue
            remaining.discard(id)
            due = deadline(stage, row)
            title, body = summary(stage, row)
            values = dict(title=title, summary=body, due_at=due, priority_code=priority(stage, due, now))
            if id in pending:
                todo, assignees = pending[id]
                await todos.refresh_pending(session, todo, assignees, recipients, **values)
            else:
                await todos.publish(session, todo_type_key=stage.type_key, source_id=id, org_id=org_id,
                    dedup_key=f"{stage.type_key}:{id}:{uuid7()}", user_ids=recipients, **values)
    if remaining:
        cancelled |= await repo.cancelled_sources(session, stage, remaining)
        for id in remaining:
            await todos.finish(session, pending[id][0], status_code="cancelled" if id in cancelled else "completed")


async def sync_education_todos():
    for stage in STAGES:
        try:
            async with get_session_context() as session, session.begin():
                await sync_stage(session, stage)
        except Exception:
            logger.exception("教务待办同步失败：%s", stage.type_key)
