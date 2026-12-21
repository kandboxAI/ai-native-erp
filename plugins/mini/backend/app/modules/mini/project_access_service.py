"""任务和项目资料共用的项目数据范围校验。"""
from app.core.exceptions import AppException
from . import employee_mcp_repository as employees
from . import project_task_repository as repo


async def require_project(session, scope, project_id, *, lock=False):
    project = await repo.project(session, scope, project_id, lock=lock)
    if project is None:
        raise AppException(message="项目不存在或不在当前授权数据范围内", status_code=404)
    return project


async def can_analyze_project(session, scope, project):
    # 调用方须先校验项目可见范围，成员身份本身不授予分析权限。
    if repo.manages_projects(scope.user):
        return True
    if not project.manager_employee_id or "mini:task:self" not in scope.user.permissions:
        return False
    bindings = await employees.current_binding(session, scope.user_id)
    if len(bindings) != 1 or bindings[0].org_id != project.org_id or bindings[0].employee_id != project.manager_employee_id:
        return False
    employee = await employees.active_employee(session, project.manager_employee_id)
    return bool(employee and employee.org_id == project.org_id and employee.employment_status_code in {"active", "probation"})
