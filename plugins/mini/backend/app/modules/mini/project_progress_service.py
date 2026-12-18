"""按授权项目的任务和已提交日报归纳进展；不回写任务状态。"""
from datetime import timedelta

from app.core.exceptions import AppException
from app.framework.datetime_local import local_now
from app.framework.db.models import utc_now
from app.framework.db.session import get_session_context
from . import daily_report_repository as evidence
from . import project_task_repository as tasks
from .models import ProjectProgressBrief, ProjectProgressSource
from .progress_ai import plain_text, summarize_project

STATUS_LABELS = {"todo": "待开始", "in_progress": "进行中", "blocked": "已阻塞", "done": "已完成", "cancelled": "已取消"}
DEFAULT_QUESTION = "请总结当前项目整体进展，并指出有卡点的任务。"


def _prepare(task_rows, report_rows, today):
    last_report = {}
    reports = []
    report_ids = []
    for report, employee_name, task_name in report_rows:
        last_report[report.task_id] = max(last_report.get(report.task_id, report.report_date), report.report_date)
        report_ids.append(report.id)
        reports.append({
            "report_date": report.report_date.isoformat(),
            "task_name": task_name or "",
            "employee_name": employee_name or "",
            "work_content": plain_text(report.work_content, 400),
            "blockers": plain_text(report.blockers, 300),
        })
    prepared = []
    task_ids = []
    for task in task_rows:
        task_ids.append(task.id)
        open_task = task.status_code not in {"done", "cancelled"}
        planned = task.planned_end_at.date() if task.planned_end_at else None
        prepared.append({
            "task_name": task.task_name,
            "status": STATUS_LABELS.get(task.status_code, task.status_code),
            "planned_end_on": planned.isoformat() if planned else None,
            "overdue": bool(open_task and planned and planned < today),
            "actual_hours": str(task.actual_hours),
            "last_report_date": last_report[task.id].isoformat() if task.id in last_report else None,
        })
    return prepared, task_ids, reports, report_ids


async def brief(scope, project_id, question: str | None):
    question = (question or "").strip() or DEFAULT_QUESTION
    if len(question) > 200:
        raise AppException("问题请控制在 200 字以内", status_code=422)
    today = local_now().date()
    async with get_session_context() as session:
        project = await tasks.project(session, scope, project_id)
        if project is None:
            raise AppException("项目不存在或不在当前授权数据范围内", status_code=404)
        task_rows, report_rows = await evidence.project_evidence(session, project, since=today - timedelta(days=21))
        prepared, task_ids, reports, report_ids = _prepare(task_rows, report_rows, today)
        project_name, org_id = project.project_name, project.org_id
    if prepared or reports:
        summary = await summarize_project(scope.user, question, project_name, prepared, reports)
    else:
        summary = "该项目当前没有任务，也没有近 21 天已提交的日报。"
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
            "summary_text": summary,
            "generated_at": row.generated_at.isoformat(),
            "task_count": len(task_ids),
            "report_count": len(report_ids),
        }
