"""任务和项目资料共用的项目数据范围校验。"""
from app.core.exceptions import AppException
from . import employee_self_repository as employees
from . import project_task_repository as repo


async def require_project(session, scope, project_id, *, lock=False, manage=False):
    project = await repo.project(session, scope, project_id, lock=lock)
    if project is None:
        raise AppException(message="项目不存在或不在当前授权数据范围内", status_code=404)
    if manage and not await can_manage_project(session, scope, project):
        raise AppException("仅项目负责人或授权管理人员可管理该项目", status_code=403)
    return project


async def current_employee(session, scope):
    if "mini:task:self" not in scope.user.permissions:
        return None
    bindings = await employees.current_binding(session, scope.user_id)
    if len(bindings) != 1:
        return None
    employee = await employees.active_employee(session, bindings[0].employee_id)
    if (not employee or employee.org_id != bindings[0].org_id
            or employee.employment_status_code not in {"active", "probation"}):
        return None
    return employee


def leads(project, employee):
    return bool(employee and employee.org_id == project.org_id and employee.id == project.manager_employee_id)


async def can_manage_project(session, scope, project):
    # 项目须先经当前用户的项目范围过滤。管理关系只在本项目有效。
    if repo.manages_projects(scope.user):
        return True
    if not getattr(project, "manager_employee_id", None):
        return False
    return leads(project, await current_employee(session, scope))
