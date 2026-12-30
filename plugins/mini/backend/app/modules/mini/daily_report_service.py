"""日报编排；独立自助权限，复用员工账号绑定，不依赖报销权限。"""
from datetime import datetime
from decimal import Decimal
from uuid import UUID

from pydantic import ValidationError
from sqlalchemy.exc import IntegrityError

from app.auth.scope_filters import ensure_org_access, resolve_effective_data_scope
from app.core.exceptions import AppException
from app.framework.datetime_local import local_now
from app.framework.db.models import utc_now
from app.framework.db.session import get_session_context
from . import daily_report_repository as repo, employee_self_repository as employees, project_task_repository as task_repo
from .daily_report_schemas import TaskFeedback
from .models import ProjectTaskActivity
from .task_outline import task_progress, progress_for
from .project_task_service import record_status, check_dependency_status
from .progress_ai import content_hash, match_tasks, review_daily_report

SELF_PERMISSION = "mini:daily_report:self"


def can_view_all(user):
    return "mini:access" in user.permissions and resolve_effective_data_scope(user, "mini:access") in {"all", "organization", "department"}


def authorize(user):
    if "mini" not in user.enabled_plugin_keys or not (SELF_PERMISSION in user.permissions or can_view_all(user)):
        raise AppException("无权访问日报", status_code=403)


async def identity(session, user, *, required=True):
    if SELF_PERMISSION not in user.permissions:
        if not required:
            return None
        raise AppException("请先开通本人日报权限", status_code=403)
    bindings = await employees.current_binding(session, user.user_id, lock=True)
    person = await employees.active_employee(session, bindings[0].employee_id) if len(bindings) == 1 else None
    if (person is None or person.org_id != bindings[0].org_id or person.personnel_type_code != "internal"
            or person.employment_status_code not in {"active", "probation"}):
        if not required:
            return None
        raise AppException("请管理员维护唯一的在职内部员工账号绑定", status_code=403)
    ensure_org_access(user, person.org_id, SELF_PERMISSION)
    if await employees.own_org_name(session, person.org_id) is None:
        raise AppException("本人所属组织已停用或不存在", status_code=403)
    return person


async def options(user):
    authorize(user)
    async with get_session_context() as session:
        write_unavailable_reason = ""
        try:
            employee = await identity(session, user)
        except AppException as error:
            if error.status_code != 403:
                raise
            employee = None
            write_unavailable_reason = error.message
        projects = await repo.employee_projects(session, employee) if employee else []
        tasks = await repo.employee_tasks(session, employee) if employee else []
        filters = await repo.managed_projects(session, user) if can_view_all(user) else projects
        return {"can_view_all": can_view_all(user), "can_write": employee is not None,
                "write_unavailable_reason": write_unavailable_reason,
                "employee_name": await employees.display_name(session, employee) if employee else "",
                "today": local_now().date().isoformat(),
                "projects": [{"id": str(identity), "project_name": name} for identity, name in projects],
                "filter_projects": [{"id": str(identity), "project_name": name} for identity, name in filters],
                "tasks": [{"id": str(identity), "project_id": str(project_id), "task_name": name} for identity, project_id, name in tasks]}


class ReportAnalysis:
    def __init__(self, review, linked, unreported):
        self.review = review
        self.linked = linked
        self.unreported = unreported


def _public_links(items):
    return [{"id": str(item["id"]), "task_name": item.get("task_name") or "",
             "project_name": item.get("project_name") or "", "status_code": item.get("status_code") or "",
             "sections": item.get("sections", []), "priority_code": item.get("priority_code"),
             "planned_end_at": item.get("planned_end_at"), "estimated_hours": item.get("estimated_hours"),
             "progress_rate": item.get("progress_rate"), "actual_hours": item.get("actual_hours"),
             "updated_at": item.get("updated_at"), "suggestion": item.get("suggestion"),
             "is_synced": item.get("is_synced", False),
             "pending_predecessors": item.get("pending_predecessors", 0)} for item in items]


async def previous_plan(user, report_date, exclude_id=None):
    authorize(user)
    async with get_session_context() as session:
        employee = await identity(session, user)
        row = await repo.previous_report(session, user, employee, report_date, exclude_id)
        if row is None:
            return None
        links = await repo.links_for_reports(session, [row.id], employee=employee, planned_only=True)
        # 旧分析只存关联，不存栏目。只对已有且仍获授权的关联做正文匹配，不回写历史数据。
        linked = links[row.id]["linked_tasks"]
        planned = [item for item in linked if "next_plan" in item["sections"]]
        legacy = [item for item in linked if not item["sections"]]
        recovered, _ = match_tasks(legacy, [], "", row.next_plan, "")
        return {"report_date": row.report_date, "next_plan": row.next_plan,
                "tasks": planned + recovered}


def dump(row, labels, user, employee, review=None, links=None):
    fields = {"id", "org_id", "employee_id", "report_date", "status_code", "project_id", "task_id", "work_content", "next_plan", "blockers", "created_at", "updated_at"}
    matched = review is not None and review.content_hash == content_hash(row.model_dump())
    grouped = links or {"linked_tasks": [], "unreported_tasks": []}
    return {**row.model_dump(mode="json", include=fields), **labels,
            "review_id": getattr(review, "id", None) if matched else None,
            "review_text": review.review_text if matched else "",
            "can_confirm": bool(matched and row.status_code == "draft"),
            "analysis_error": "",
            "linked_tasks": grouped.get("linked_tasks") or [],
            "unreported_tasks": grouped.get("unreported_tasks") or [],
            "can_edit": employee is not None and row.user_id == user.user_id and row.employee_id == employee.id and row.org_id == employee.org_id}


async def list_reports(user, *, mine=False, page=1, page_size=20, **filters):
    authorize(user)
    start, end = filters.get("start_date"), filters.get("end_date")
    if start and end and start > end:
        raise AppException("开始日期不能晚于结束日期", status_code=422)
    view_all = can_view_all(user) and not mine
    async with get_session_context() as session:
        employee = await identity(session, user, required=not view_all)
        total, rows = await repo.page(session, user, employee, view_all, page=page, page_size=page_size, **filters)
        labels = await repo.labels(session, rows)
        link_map = await repo.links_for_reports(session, [row.id for row in rows])
        return {"items": [dump(row, labels.get(row.id, {}), user, employee, links=link_map.get(row.id)) for row in rows],
                "total": total, "page": page, "page_size": page_size}


async def get_report(user, report_id):
    authorize(user)
    view_all = can_view_all(user)
    async with get_session_context() as session:
        employee = await identity(session, user, required=not view_all)
        row = await repo.detail(session, user, employee, view_all, report_id)
        if row is None:
            raise AppException("日报不存在或无权查看", status_code=404)
        labels = await repo.labels(session, [row])
        review = await repo.latest_review(session, row.id)
        matched = review is not None and review.content_hash == content_hash(row.model_dump())
        owner = employee if employee and row.user_id == user.user_id and row.employee_id == employee.id else None
        link_map = await repo.links_for_reports(session, [row.id], employee=owner) if matched else {}
        return dump(row, labels.get(row.id, {}), user, employee, review, link_map.get(row.id))


async def save_report(user, report_id, body):
    authorize(user)
    if body.report_date > local_now().date():
        raise AppException("不能填写未来日期的日报", status_code=422)
    try:
        async with get_session_context() as session:
            employee = await identity(session, user)
            row = await repo.own_report(session, user.user_id, employee.id, report_id) if report_id else None
            if report_id and (row is None or row.org_id != employee.org_id):
                raise AppException("日报不存在或不属于本人当前任职组织", status_code=404)
            if await repo.same_day(session, employee.id, body.report_date, report_id):
                raise AppException("该日期已有日报，请修改已有记录", status_code=409)
            values = body.model_dump()
            values["status_code"] = "draft"
            row = await repo.save(session, row, employee, user.user_id, values)
            labels = await repo.labels(session, [row])
            result = dump(row, labels.get(row.id, {}), user, employee)
            await session.commit()
            return result
    except IntegrityError as error:
        if "uk_mini_daily_report_employee_id_report_date" in str(error.orig):
            raise AppException("该日期已有日报，请刷新后修改已有记录", status_code=409) from error
        raise


def attach_suggestions(linked, mentioned, allowed):
    updates = mentioned.get("updates", []) if isinstance(mentioned, dict) else []
    candidates = {row["id"]: row for row in linked if row["id"] in allowed}
    for raw in updates:
        if not isinstance(raw, dict) or not isinstance(raw.get("task_id"), str):
            continue
        task = candidates.pop(raw["task_id"], None)
        if not task or not {"work_content", "blockers"}.intersection(task["sections"]):
            continue
        try:
            update = TaskFeedback.model_validate({**raw, "updated_at": task["updated_at"]})
        except ValidationError:
            continue
        if "work_content" not in task["sections"]:
            update.progress_rate, update.added_hours = None, Decimal(0)
            if update.status_code != "blocked":
                update.status_code = None
        if update.blocker:
            update.status_code = "blocked"
        if update.status_code == "done":
            update.progress_rate = 100
        elif update.progress_rate == 100:
            if update.status_code:
                update.progress_rate = None
            else:
                update.status_code = "done"
        elif update.progress_rate and not update.status_code and task["status_code"] == "todo":
            update.status_code = "in_progress"
        if update.status_code or update.progress_rate is not None or update.added_hours:
            task["suggestion"] = update.model_dump(mode="json", exclude={"updated_at", "task_id"})


async def complete_review(user, report: dict) -> ReportAnalysis:
    async with get_session_context() as session:
        employee = await identity(session, user)
        projects, tasks = await repo.review_context(session, employee)
    visible = {**report, "project_name": "", "task_name": ""}
    prepared = [{
        "id": str(task_id),
        "project_name": project_name,
        "task_name": task_name,
        "status_code": status,
        "priority_code": priority,
        "planned_end_at": planned.isoformat() if planned else None,
        "actual_hours": str(hours),
        "estimated_hours": str(estimated),
        "pending_predecessors": pending, "progress_rate": 100 if status == "done" else progress,
        "updated_at": updated_at,
    } for task_id, project_name, task_name, status, priority, planned, hours, estimated, pending, progress, updated_at in tasks]
    review_text, mentioned = await review_daily_report(user, visible, list(projects), prepared[:60])
    linked, unreported = match_tasks(prepared, mentioned, report.get("work_content"), report.get("next_plan"), report.get("blockers"))
    attach_suggestions(linked, mentioned, {task["id"] for task in prepared[:60]})
    return ReportAnalysis(review_text, linked, unreported)


async def analyze_report(user, report_id, body):
    saved = await save_report(user, report_id, body)
    try:
        outcome = await complete_review(user, saved)
        failure = ""
    except AppException as error:
        failure = error.message
        outcome = None
    async with get_session_context() as session:
        employee = await identity(session, user)
        holder = await repo.own_report(session, user.user_id, employee.id, UUID(str(saved["id"])))
        if (not holder or holder.org_id != employee.org_id or holder.status_code != "draft"
                or content_hash(holder.model_dump()) != content_hash(saved)
                or holder.updated_at != datetime.fromisoformat(saved["updated_at"])):
            raise AppException("日报已变更，请重新加载后分析", status_code=409)
        if not outcome:
            await repo.clear_task_links(session, holder.id, user.user_id)
            await session.commit()
            return {**saved, "review_text": "", "can_confirm": False, "analysis_error": failure,
                    "linked_tasks": [], "unreported_tasks": []}
        applied = await repo.applied_tasks(session, holder.id, holder.org_id)
        for task in outcome.linked:
            task["is_synced"] = UUID(str(task["id"])) in applied
        await repo.replace_task_links(session, holder, outcome.linked, outcome.unreported, user.user_id)
        review = await repo.add_review(session, holder, content_hash(saved), outcome.review, user.user_id)
        review_id = review.id
        await session.commit()
    return {**saved, "review_id": review_id, "review_text": outcome.review, "can_confirm": True, "analysis_error": "",
            "linked_tasks": _public_links(outcome.linked), "unreported_tasks": _public_links(outcome.unreported)}


async def update_task_status(user, task_id, status_code):
    """从日报直接改本人负责或参与的任务状态；不改日报正文，也不自动根据正文改状态。"""
    authorize(user)
    async with get_session_context() as session:
        employee = await identity(session, user)
        row = await repo.assigned_task(session, employee, task_id)
        if row is None:
            raise AppException("任务不存在或不是本人负责、参与的任务", status_code=404)
        previous = row.status_code
        previous_rate = task_progress(row)
        await check_dependency_status(session, row, status_code)
        await task_repo.set_status(session, row, status_code, user.user_id)
        record_status(session, row, user, previous)
        if previous_rate != task_progress(row):
            task_repo.record_activity(session, row, user, "progress", f"进度 {previous_rate}% → {task_progress(row)}%")
        await session.commit()
        return {"id": str(row.id), "status_code": row.status_code}


async def apply_feedback(session, user, employee, report, updates):
    entries = {entry.task_id: entry for entry in updates}
    links = await repo.feedback_links(session, report, list(entries))
    if len(links) != len(entries):
        raise AppException("只能同步今日工作或问题阻碍已关联的任务", status_code=403)
    if entries.keys() & await repo.applied_tasks(session, report.id, report.org_id):
        raise AppException("本日报已同步过该任务，请勿重复登记", status_code=409)
    pending = {}
    for link in links:
        entry = entries[link.task_id]
        task = await repo.assigned_task(session, employee, link.task_id)
        if not task:
            raise AppException("任务已变更或不再由本人负责、参与", status_code=403)
        if entry.updated_at != task.updated_at or task.status_code == "cancelled":
            raise AppException(f"「{task.task_name}」已变更，请重新分析", status_code=409)
        if not link.is_work and (entry.added_hours or entry.progress_rate is not None or entry.status_code != "blocked"):
            raise AppException("仅关联问题阻碍时只能登记阻塞", status_code=422)
        status = entry.status_code or task.status_code
        if entry.blocker and status != "blocked":
            raise AppException("填写阻塞原因时请选择已阻塞", status_code=422)
        rate = progress_for(status, entry.progress_rate, task_progress(task))
        if entry.progress_rate is not None and rate != entry.progress_rate:
            raise AppException("进度与任务状态不一致，请核对", status_code=422)
        if entry.added_hours + task.actual_hours >= Decimal("100000000"):
            raise AppException("累计工时超出上限", status_code=422)
        if status == task.status_code and rate == task_progress(task) and not entry.added_hours and not entry.blocker:
            raise AppException(f"「{task.task_name}」未填写变更，请取消勾选或补充", status_code=422)
        pending[task.id] = (task, entry, status, rate)
    # 锁定后按依赖顺序写入，允许同一份日报同时完成前置和后置任务。
    while pending:
        for key, (task, entry, status, rate) in list(pending.items()):
            try:
                await check_dependency_status(session, task, status)
            except AppException as error:
                if error.status_code != 409:
                    raise
                conflict = error
                continue
            old_rate, old_status = task_progress(task), task.status_code
            task.actual_hours += entry.added_hours
            task.progress_rate = rate
            await task_repo.set_status(session, task, status, user.user_id)
            record_status(session, task, user, old_status)
            message = (f"{report.report_date} 日报 · 进度 {old_rate}% → {rate}%，"
                       f"新增 {entry.added_hours} 小时，累计 {task.actual_hours} 小时")
            if entry.blocker:
                message += f"。阻塞原因：{entry.blocker}"
            session.add(ProjectTaskActivity(task_id=task.id, org_id=task.org_id, report_id=report.id,
                event_key="daily_progress", reported_hours=entry.added_hours, content=message,
                created_by=user.user_id, actor_name_snapshot=user.display_name))
            del pending[key]
            break
        else:
            raise conflict


async def confirm_report(user, report_id, body=None):
    authorize(user)
    async with get_session_context() as session:
        employee = await identity(session, user)
        row = await repo.own_report(session, user.user_id, employee.id, report_id)
        if row is None or row.org_id != employee.org_id:
            raise AppException("日报不存在或不属于本人当前任职组织", status_code=404)
        review = await repo.latest_review(session, row.id)
        if review is None or review.content_hash != content_hash(row.model_dump()):
            raise AppException("请先完成 AI 分析；若修改了内容，请重新分析后再提交", status_code=409)
        if row.status_code != "draft" or (body and body.review_id != review.id):
            raise AppException("日报已提交或分析版本已变化，请重新加载", status_code=409)
        if body and body.updates:
            await apply_feedback(session, user, employee, row, body.updates)
        row.status_code = "submitted"
        row.updated_at, row.updated_by = utc_now(), user.user_id
        session.add(row)
        labels = await repo.labels(session, [row])
        link_map = await repo.links_for_reports(session, [row.id])
        result = dump(row, labels.get(row.id, {}), user, employee, review, link_map.get(row.id))
        await session.commit()
        return result
