"""日报编排；独立自助权限，复用员工账号绑定，不依赖报销权限。"""
from sqlalchemy.exc import IntegrityError

from app.auth.scope_filters import ensure_org_access, resolve_effective_data_scope
from app.core.exceptions import AppException
from app.framework.datetime_local import local_now
from app.framework.db.session import get_session_context
from . import daily_report_repository as repo, employee_mcp_repository as employees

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


def dump(row, labels, user, employee):
    fields = {"id", "org_id", "employee_id", "report_date", "project_id", "task_id", "work_content", "next_plan", "blockers", "created_at", "updated_at"}
    return {**row.model_dump(mode="json", include=fields), **labels,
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
        return {"items": [dump(row, labels.get(row.id, {}), user, employee) for row in rows],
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
        return dump(row, labels.get(row.id, {}), user, employee)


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
            if body.project_id is not None and not any(identity == body.project_id for identity, _ in await repo.employee_projects(session, employee)):
                raise AppException("关联项目不存在或不属于本人组织", status_code=422)
            if body.task_id is not None and not any(identity == body.task_id and project_id == body.project_id
                    for identity, project_id, _ in await repo.employee_tasks(session, employee)):
                raise AppException("只能关联所选项目中本人负责或参与的有效任务", status_code=422)
            row = await repo.save(session, row, employee, user.user_id, body.model_dump())
            labels = await repo.labels(session, [row])
            result = dump(row, labels.get(row.id, {}), user, employee)
            await session.commit()
            return result
    except IntegrityError as error:
        if "uk_mini_daily_report_employee_id_report_date" in str(error.orig):
            raise AppException("该日期已有日报，请刷新后修改已有记录", status_code=409) from error
        raise
