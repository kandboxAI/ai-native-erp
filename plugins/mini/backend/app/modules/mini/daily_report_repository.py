"""日报持久化与授权查询；仅联查组织名、员工姓名、项目名和任务名。"""
from sqlalchemy import and_, func, or_
from sqlmodel import select

from app.auth.scope_filters import alive_condition, scoped_conditions
from app.framework.db.models import utc_now
from app.modules.masterdata.models import MdPerson
from app.modules.organization.models import SysOrg
from .models import DailyReport, SampleEmployee, SampleProject, ProjectTask, ProjectTaskParticipant


def conditions(user, employee, view_all, *, org_id=None, project_id=None, start_date=None, end_date=None, keyword=None):
    result = [alive_condition(DailyReport)]
    if view_all:
        result.extend(scoped_conditions(DailyReport, user, "mini:access"))
    else:
        result.extend([DailyReport.user_id == user.user_id, DailyReport.employee_id == employee.id])
    if org_id:
        result.append(DailyReport.org_id == org_id)
    if project_id:
        result.append(DailyReport.project_id == project_id)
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


async def employee_projects(session, employee):
    # 日报关联只向已绑定员工开放本组织项目的 ID 与名称，不返回金额、合同、成本。
    return list((await session.exec(select(SampleProject.id, SampleProject.project_name).where(
        SampleProject.org_id == employee.org_id, alive_condition(SampleProject)
    ).order_by(SampleProject.project_name, SampleProject.id))).all())


async def managed_projects(session, user):
    return list((await session.exec(select(SampleProject.id, SampleProject.project_name).where(
        *scoped_conditions(SampleProject, user, "mini:access")
    ).order_by(SampleProject.project_name, SampleProject.id))).all())


def participant_condition(employee_id):
    return select(ProjectTaskParticipant.id).where(
        ProjectTaskParticipant.task_id == ProjectTask.id,
        ProjectTaskParticipant.org_id == ProjectTask.org_id,
        ProjectTaskParticipant.employee_id == employee_id,
        alive_condition(ProjectTaskParticipant)).exists()


async def employee_tasks(session, employee):
    return list((await session.exec(select(ProjectTask.id, ProjectTask.project_id, ProjectTask.task_name).join(
        SampleProject, SampleProject.id == ProjectTask.project_id).where(
        ProjectTask.org_id == employee.org_id, SampleProject.org_id == employee.org_id,
        alive_condition(ProjectTask), alive_condition(SampleProject),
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
    row.updated_at, row.updated_by = utc_now(), user_id
    session.add(row)
    await session.flush()
    return row
