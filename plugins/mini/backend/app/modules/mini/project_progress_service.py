"""按授权项目的任务和已提交日报归纳进展；不回写任务状态。"""
from datetime import timedelta
from decimal import Decimal

from app.core.exceptions import AppException
from app.framework.datetime_local import local_now, to_local_datetime
from app.framework.db.models import utc_now
from app.framework.db.session import get_session_context
from . import daily_report_repository as evidence
from . import project_task_repository as tasks
from .models import ProjectProgressBrief, ProjectProgressSource
from .project_access_service import can_manage_project
from .task_outline import task_progress
from .progress_ai import plain_text, summarize_project

STATUS_LABELS = {"todo": "待开始", "in_progress": "进行中", "blocked": "已阻塞", "done": "已完成", "cancelled": "已取消"}
DEFAULT_QUESTION = "请总结当前项目整体进展，并指出有卡点的任务。"


def period_bounds(period, today):
    monday = today - timedelta(days=today.weekday())
    if period == "last_week":
        return monday - timedelta(days=7), monday - timedelta(days=1)
    return (monday if period == "this_week" else today - timedelta(days=20)), today


def _prepare(task_rows, report_rows, now, since, until):
    last_report, grouped = {}, {}
    for row in report_rows:
        last_report[row.task_id] = max(last_report.get(row.task_id, row.report_date), row.report_date)
        item = grouped.setdefault(row.id, {"report_date": row.report_date.isoformat(),
            "work_tasks": [], "blocked_tasks": []})
        if getattr(row, "reported_hours", None):
            item["reported_hours"] = item.get("reported_hours", Decimal(0)) + row.reported_hours
        if row.is_work or row.is_work is None:
            item["work_tasks"].append(row.task_name)
            if getattr(row, "work_content", None):
                item["work_content"] = plain_text(row.work_content, 400)
        if row.is_blocker:
            item["blocked_tasks"].append(row.task_name)
            if getattr(row, "blockers", None):
                item["blockers"] = plain_text(row.blockers, 300)
    prepared = []
    for task in task_rows:
        open_task = task.status_code not in {"done", "cancelled"}
        planned = to_local_datetime(task.planned_end_at)
        completed = to_local_datetime(task.completed_at).date() if task.status_code == "done" and task.completed_at else None
        prepared.append({
            "task_name": task.task_name,
            "progress_rate": task_progress(task),
            "actual_hours": str(getattr(task, "actual_hours", 0)),
            "status": STATUS_LABELS.get(task.status_code, task.status_code),
            "planned_end_on": planned.date().isoformat() if planned else None,
            "overdue": bool(open_task and planned and planned < now),
            "completed_in_period": bool(completed and since <= completed <= until),
            "last_report_date": last_report[task.id].isoformat() if task.id in last_report else None,
        })
    return prepared, [t.id for t in task_rows], list(grouped.values()), list(grouped)


def _facts(prepared, reports):
    return {
        "total": len(prepared),
        "progress_rate": round(sum(t["progress_rate"] for t in prepared) / len(prepared), 1) if prepared else 0,
        "done": sum(t["status"] == STATUS_LABELS["done"] for t in prepared),
        "completed": sum(t["completed_in_period"] for t in prepared),
        "overdue": sum(t["overdue"] for t in prepared),
        "blocked": sum(t["status"] == STATUS_LABELS["blocked"] for t in prepared),
        "report_days": len({r["report_date"] for r in reports}),
        "reports": len(reports),
        "reported_hours": str(sum((r.get("reported_hours", 0) for r in reports), Decimal(0))),
    }


async def brief(scope, project_id, question: str | None, period="recent"):
    weekly = period != "recent"
    question = (question or "").strip() or ("请根据本期日报生成项目周报。" if weekly else DEFAULT_QUESTION)
    if len(question) > 200:
        raise AppException("问题请控制在 200 字以内", status_code=422)
    now = local_now()
    today = now.date()
    since, until = period_bounds(period, today)
    async with get_session_context() as session:
        project = await tasks.project(session, scope, project_id)
        if project is None:
            raise AppException("项目不存在或不在当前授权数据范围内", status_code=404)
        if not await can_manage_project(session, scope, project):
            raise AppException("仅项目负责人或授权管理人员可生成项目分析", status_code=403)
        viewer = scope.user if tasks.manages_projects(scope.user) else None
        task_rows, report_rows = await evidence.project_evidence(session, project, since=since, until=until, report_viewer=viewer)
        prepared, task_ids, reports, report_ids = _prepare(task_rows, report_rows, now, since, until)
        project_name, org_id = project.project_name, project.org_id
    facts = _facts(prepared, reports)
    title = f"{project_name} · {'项目周报' if weekly else '进度分析'}（{since} 至 {until}）"
    overview = (f"期间完成 {facts['completed']} 项，关联日报 {len(reports)} 份，覆盖 {facts['report_days']} 天。"
                f"关联日报确认新增 {facts['reported_hours']} 小时。截至 {today} 执行进度 {facts['progress_rate']}%，已完成 {facts['done']}/{facts['total']} 项，逾期 {facts['overdue']} 项，阻塞 {facts['blocked']} 项。")
    if not reports:
        overview += "本期没有关联的已提交日报，无法据此判断实际投入。"
    risks = [dict(t, task_id=str(identity)) for t, identity in zip(prepared, task_ids)
             if t["overdue"] or t["status"] == STATUS_LABELS["blocked"]]
    ranked = sorted(prepared, key=lambda t: (not (t["overdue"] or t["status"] == STATUS_LABELS["blocked"]),
                                              not t["completed_in_period"], not t["last_report_date"]))
    warning = ""
    if prepared:
        try:
            analysis = await summarize_project(scope.user, question, project_name, ranked, reports,
                context={"kind": "周报" if weekly else "进度分析", "since": str(since), "until": str(until),
                         "today": str(today), "facts": facts})
        except AppException as error:
            if error.status_code not in (502, 503, 504):
                raise
            warning = "AI 暂不可用，以下为系统汇总，可稍后重新生成。"
            analysis = ""
            for label, names in [
                ("期间完成", [t["task_name"] for t in prepared if t["completed_in_period"]]),
                ("日报涉及", [t["task_name"] for t in prepared if t["last_report_date"]]),
                ("当前需跟进", [t["task_name"] for t in risks]),
            ]:
                if names:
                    analysis += f"{label}（{len(names)} 项）：" + "、".join(names[:12]) + ("等" if len(names) > 12 else "") + "\n"
    else:
        analysis = "该项目当前没有任务。"
    summary = f"{title}\n{overview}\n\n{analysis}".strip()
    async with get_session_context() as session:
        row = ProjectProgressBrief(
            org_id=org_id, project_id=project_id, question_text=question, summary_text=summary,
            generated_at=utc_now(), created_by=scope.user_id, updated_by=scope.user_id,
        )
        session.add(row)
        await session.flush()
        for task_id in task_ids:
            session.add(ProjectProgressSource(
                org_id=org_id, brief_id=row.id, task_id=task_id, created_by=scope.user_id, updated_by=scope.user_id,
            ))
        for report_id in report_ids:
            session.add(ProjectProgressSource(
                org_id=org_id, brief_id=row.id, report_id=report_id, created_by=scope.user_id, updated_by=scope.user_id,
            ))
        await session.commit()
        return {
            "summary_text": summary, "warning": warning, "facts": facts, "risks": risks,
            "since": str(since), "until": str(until),
            "sources": [{key: r[key] for key in ("report_date", "work_tasks", "blocked_tasks")} for r in reports],
            "generated_at": row.generated_at.isoformat(),
            "task_count": len(task_ids),
            "report_count": len(report_ids),
        }
