"""日报持久化与授权查询；仅联查组织名、员工姓名、项目名和任务名。"""
from uuid import UUID

from sqlalchemy import and_, func, or_
from sqlmodel import select

from app.auth.scope_filters import alive_condition, scoped_conditions
from app.framework.db.models import utc_now
from app.modules.masterdata.models import MdPerson
from app.modules.organization.models import SysOrg
from .project_task_repository import leaf_condition, participant_condition
from .models import (
    DailyReport, DailyReportReview, DailyReportTask, ProjectProgressBrief, ProjectProgressSource,
    SampleEmployee, SampleProject, ProjectTask, ProjectTaskParticipant,
)


def conditions(user, employee, view_all, *, org_id=None, project_id=None, start_date=None, end_date=None, keyword=None):
    result = [alive_condition(DailyReport)]
    if view_all:
        result.extend(scoped_conditions(DailyReport, user, "mini:access"))
    else:
        result.extend([DailyReport.user_id == user.user_id, DailyReport.employee_id == employee.id])
    if org_id:
        result.append(DailyReport.org_id == org_id)
    if project_id:
        linked_project = select(DailyReportTask.id).join(ProjectTask, and_(
            ProjectTask.id == DailyReportTask.task_id, ProjectTask.org_id == DailyReportTask.org_id,
            alive_condition(ProjectTask))).where(
            DailyReportTask.report_id == DailyReport.id, DailyReportTask.relation_code == "linked",
            alive_condition(DailyReportTask), ProjectTask.project_id == project_id).exists()
        result.append(or_(DailyReport.project_id == project_id, linked_project))
    if start_date:
        result.append(DailyReport.report_date >= start_date)
    if end_date:
        result.append(DailyReport.report_date <= end_date)
    if keyword:
        escaped = keyword.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        pattern = f"%{escaped}%"
        matching_employee = select(SampleEmployee.id).join(MdPerson, MdPerson.party_id == SampleEmployee.party_id).where(
            SampleEmployee.id == DailyReport.employee_id, alive_condition(SampleEmployee), alive_condition(MdPerson),
            MdPerson.full_name.ilike(pattern, escape="\\")).exists()
        result.append(or_(DailyReport.work_content.ilike(pattern, escape="\\"), matching_employee))
    return result


async def page(session, user, employee, view_all, *, page, page_size, **filters):
    where = conditions(user, employee, view_all, **filters)
    total = (await session.exec(select(func.count()).select_from(DailyReport).where(*where))).one()
    rows = list((await session.exec(select(DailyReport).where(*where).order_by(
        DailyReport.report_date.desc(), DailyReport.created_at.desc(), DailyReport.id.desc()
    ).offset((page - 1) * page_size).limit(page_size))).all())
    return total, rows


async def own_report(session, user_id, employee_id, report_id):
    return (await session.exec(select(DailyReport).where(
        DailyReport.id == report_id, DailyReport.user_id == user_id,
        DailyReport.employee_id == employee_id, alive_condition(DailyReport)).with_for_update())).first()


async def detail(session, user, employee, view_all, report_id):
    return (await session.exec(select(DailyReport).where(
        DailyReport.id == report_id, *conditions(user, employee, view_all)
    ))).first()


async def same_day(session, employee_id, report_date, exclude_id=None):
    query = select(DailyReport.id).where(DailyReport.employee_id == employee_id,
        DailyReport.report_date == report_date, alive_condition(DailyReport))
    if exclude_id:
        query = query.where(DailyReport.id != exclude_id)
    return (await session.exec(query)).first()


def associated_project_ids(employee_id, org_id):
    """日报与 AI 只认本人担任负责人或参与者的项目，项目成员身份本身不算。"""
    return select(ProjectTask.project_id).where(
        ProjectTask.org_id == org_id, alive_condition(ProjectTask),
        or_(ProjectTask.assignee_employee_id == employee_id, participant_condition(employee_id)))


async def employee_projects(session, employee):
    # 只返回本人负责任务或参与任务所在项目的名称，不返回金额、合同、成本。
    return list((await session.exec(select(SampleProject.id, SampleProject.project_name).where(
        SampleProject.org_id == employee.org_id, alive_condition(SampleProject),
        SampleProject.id.in_(associated_project_ids(employee.id, employee.org_id)),
    ).order_by(SampleProject.project_name, SampleProject.id))).all())


async def managed_projects(session, user):
    return list((await session.exec(select(SampleProject.id, SampleProject.project_name).where(
        *scoped_conditions(SampleProject, user, "mini:access")
    ).order_by(SampleProject.project_name, SampleProject.id))).all())


async def assigned_task(session, employee, task_id):
    """本人当前担任负责人或参与者、且所属项目仍有效的任务。"""
    # 与任务编辑、依赖变动、WBS 调整统一先锁项目，等待后重新校验任务。
    project = select(SampleProject.id).join(ProjectTask, ProjectTask.project_id == SampleProject.id).where(
        SampleProject.org_id == employee.org_id, ProjectTask.org_id == employee.org_id,
        alive_condition(SampleProject), alive_condition(ProjectTask), ProjectTask.id == task_id,
        or_(ProjectTask.assignee_employee_id == employee.id, participant_condition(employee.id)),
    ).with_for_update(of=SampleProject)
    if (await session.exec(project)).first() is None:
        return None
    query = select(ProjectTask).where(
        ProjectTask.id == task_id,
        ProjectTask.org_id == employee.org_id,
        alive_condition(ProjectTask), leaf_condition(),
        select(SampleProject.id).where(
            SampleProject.id == ProjectTask.project_id,
            SampleProject.org_id == employee.org_id,
            alive_condition(SampleProject),
        ).exists(),
        or_(ProjectTask.assignee_employee_id == employee.id, participant_condition(employee.id)),
    ).with_for_update()
    return (await session.exec(query)).first()


async def employee_tasks(session, employee):
    return list((await session.exec(select(ProjectTask.id, ProjectTask.project_id, ProjectTask.task_name).join(
        SampleProject, SampleProject.id == ProjectTask.project_id).where(
        ProjectTask.org_id == employee.org_id, SampleProject.org_id == employee.org_id,
        alive_condition(ProjectTask), alive_condition(SampleProject), leaf_condition(),
        or_(ProjectTask.assignee_employee_id == employee.id, participant_condition(employee.id))
    ).order_by(ProjectTask.task_name, ProjectTask.id))).all())


async def labels(session, rows):
    """ID 均来自已授权当前页；不读取名册薪资等其他字段，已删除对象不展示名称。"""
    if not rows:
        return {}
    query = select(DailyReport.id, MdPerson.full_name, SysOrg.org_name, SampleProject.project_name, ProjectTask.task_name).select_from(DailyReport)
    query = query.outerjoin(SampleEmployee, and_(SampleEmployee.id == DailyReport.employee_id, alive_condition(SampleEmployee)))
    query = query.outerjoin(MdPerson, and_(MdPerson.party_id == SampleEmployee.party_id, alive_condition(MdPerson)))
    query = query.outerjoin(SysOrg, and_(SysOrg.id == DailyReport.org_id, alive_condition(SysOrg)))
    query = query.outerjoin(SampleProject, and_(SampleProject.id == DailyReport.project_id, SampleProject.org_id == DailyReport.org_id, alive_condition(SampleProject)))
    query = query.outerjoin(ProjectTask, and_(ProjectTask.id == DailyReport.task_id, ProjectTask.project_id == DailyReport.project_id,
        ProjectTask.org_id == DailyReport.org_id, alive_condition(ProjectTask)))
    return {identity: {"employee_name": name or "", "org_name": org or "", "project_name": project or "", "task_name": task or ""}
            for identity, name, org, project, task in (await session.exec(query.where(DailyReport.id.in_([row.id for row in rows])))).all()}


async def save(session, row, employee, user_id, values):
    if row is None:
        row = DailyReport(employee_id=employee.id, org_id=employee.org_id, user_id=user_id, created_by=user_id)
    for key, value in values.items():
        setattr(row, key, value)
    row.status_code = "draft"
    row.updated_at, row.updated_by = utc_now(), user_id
    session.add(row)
    await session.flush()
    return row


async def latest_review(session, report_id):
    return (await session.exec(select(DailyReportReview).where(
        DailyReportReview.report_id == report_id, alive_condition(DailyReportReview),
    ).order_by(DailyReportReview.created_at.desc(), DailyReportReview.id.desc()))).first()


async def add_review(session, report, content_hash, review_text, user_id):
    row = DailyReportReview(
        org_id=report.org_id, report_id=report.id, content_hash=content_hash, review_text=review_text,
        created_by=user_id, updated_by=user_id,
    )
    session.add(row)
    await session.flush()
    return row


async def review_context(session, employee):
    related = associated_project_ids(employee.id, employee.org_id)
    projects = list((await session.exec(select(SampleProject.project_name).where(
        SampleProject.org_id == employee.org_id, alive_condition(SampleProject), SampleProject.id.in_(related),
    ).order_by(SampleProject.project_name, SampleProject.id).limit(40))).all())
    rows = list((await session.exec(select(
        ProjectTask.id, SampleProject.project_name, ProjectTask.task_name, ProjectTask.status_code,
        ProjectTask.priority_code, ProjectTask.planned_end_at, ProjectTask.actual_hours,
    ).join(SampleProject, SampleProject.id == ProjectTask.project_id).where(
        ProjectTask.org_id == employee.org_id, SampleProject.org_id == employee.org_id,
        alive_condition(ProjectTask), alive_condition(SampleProject), leaf_condition(), ProjectTask.project_id.in_(related),
        or_(ProjectTask.assignee_employee_id == employee.id, participant_condition(employee.id)),
    ).order_by(ProjectTask.status_code.in_(("done", "cancelled")), ProjectTask.planned_end_at, ProjectTask.id).limit(60))).all())
    return projects, rows


def _link_item(task_id, task_name, status, project_name):
    return {"id": str(task_id), "task_name": task_name or "", "project_name": project_name or "", "status_code": status or ""}


async def links_for_reports(session, report_ids):
    result = {report_id: {"linked_tasks": [], "unreported_tasks": []} for report_id in report_ids}
    if not report_ids:
        return result
    rows = (await session.exec(select(
        DailyReportTask.report_id, DailyReportTask.relation_code, DailyReportTask.task_id,
        ProjectTask.task_name, ProjectTask.status_code, SampleProject.project_name,
    ).join(ProjectTask, and_(ProjectTask.id == DailyReportTask.task_id, ProjectTask.org_id == DailyReportTask.org_id, alive_condition(ProjectTask))
    ).join(SampleProject, and_(SampleProject.id == ProjectTask.project_id, SampleProject.org_id == ProjectTask.org_id, alive_condition(SampleProject))
    ).where(DailyReportTask.report_id.in_(report_ids), alive_condition(DailyReportTask)
    ).order_by(SampleProject.project_name, ProjectTask.task_name, DailyReportTask.id))).all()
    for report_id, code, task_id, task_name, status, project_name in rows:
        bucket = {"linked": "linked_tasks", "unreported": "unreported_tasks"}.get(code)
        if bucket:
            result[report_id][bucket].append(_link_item(task_id, task_name, status, project_name))
    return result


async def clear_task_links(session, report_id, user_id):
    rows = (await session.exec(select(DailyReportTask).where(
        DailyReportTask.report_id == report_id, alive_condition(DailyReportTask)))).all()
    now = utc_now()
    for row in rows:
        row.deleted_at, row.deleted_by = now, user_id
        row.updated_at, row.updated_by = now, user_id
        session.add(row)


async def replace_task_links(session, report, linked, unreported, user_id):
    await clear_task_links(session, report.id, user_id)
    seen = set()
    for code, items in (("linked", linked), ("unreported", unreported)):
        for item in items:
            task_id = item["id"] if isinstance(item["id"], UUID) else UUID(str(item["id"]))
            if task_id in seen:
                continue
            seen.add(task_id)
            session.add(DailyReportTask(
                org_id=report.org_id, report_id=report.id, task_id=task_id, relation_code=code,
                created_by=user_id, updated_by=user_id,
            ))
    await session.flush()


async def project_evidence(session, project, *, since):
    tasks = list((await session.exec(select(ProjectTask).where(
        ProjectTask.project_id == project.id, ProjectTask.org_id == project.org_id, alive_condition(ProjectTask),
        leaf_condition(),
    ).order_by(ProjectTask.status_code.in_(("done", "cancelled")), ProjectTask.planned_end_at, ProjectTask.id).limit(80))).all())
    task_ids = [row.id for row in tasks]
    reports = []
    if task_ids:
        linked_task = select(DailyReportTask.id).where(
            DailyReportTask.report_id == DailyReport.id, DailyReportTask.task_id == ProjectTask.id,
            DailyReportTask.relation_code == "linked", DailyReportTask.org_id == DailyReport.org_id,
            alive_condition(DailyReportTask)).exists()
        reports = list((await session.exec(select(DailyReport, MdPerson.full_name, ProjectTask.task_name).select_from(DailyReport).join(
            ProjectTask, and_(ProjectTask.id.in_(task_ids), ProjectTask.org_id == project.org_id,
                               or_(DailyReport.task_id == ProjectTask.id, linked_task))).outerjoin(
            SampleEmployee, and_(SampleEmployee.id == DailyReport.employee_id, alive_condition(SampleEmployee))).outerjoin(
            MdPerson, and_(MdPerson.party_id == SampleEmployee.party_id, alive_condition(MdPerson))).where(
            DailyReport.org_id == project.org_id,
            DailyReport.status_code == "submitted", DailyReport.report_date >= since,
            alive_condition(DailyReport), alive_condition(ProjectTask),
            or_(
                ProjectTask.assignee_employee_id == DailyReport.employee_id,
                select(ProjectTaskParticipant.id).where(
                    ProjectTaskParticipant.task_id == ProjectTask.id, ProjectTaskParticipant.org_id == ProjectTask.org_id,
                    ProjectTaskParticipant.employee_id == DailyReport.employee_id,
                    alive_condition(ProjectTaskParticipant)).exists(),
            ),
        ).order_by(DailyReport.report_date.desc(), DailyReport.id.desc()).limit(40))).all())
    return tasks, reports
