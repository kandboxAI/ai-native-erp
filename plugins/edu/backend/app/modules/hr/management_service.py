"""今日生效的岗位分配与结束；主岗变更沿用人事领域服务。"""
from app.auth.scope_filters import ensure_org_access
from app.core.exceptions import AppException
from app.framework.datetime_local import local_now
from app.framework.db.session import get_session_context
from app.framework.harness_context import is_model_request
from . import management_repository as repo, service as domain
from .models import LEFT_STATUSES


def require_human(user):
    if "edu" not in user.enabled_plugin_keys:
        raise AppException("人事功能未开通", status_code=404)
    if is_model_request():
        raise AppException("人事任职配置仅支持人工操作", status_code=403)


async def employees(user, params):
    require_human(user)
    async with get_session_context() as session:
        return await repo.employee_page(session, user, params)


async def people(user, query):
    require_human(user)
    async with get_session_context() as session:
        return await repo.person_options(session, user, query)


async def setup(user):
    require_human(user)
    permission = "hr_employee:list"
    async with get_session_context() as session:
        return {**await repo.setup_options(session, user, permission), "today": local_now().date().isoformat()}


async def hire(user, payload):
    require_human(user)
    ensure_org_access(user, payload.org_id, "hr_employee:create")
    if payload.hire_date > local_now().date() or not payload.employee_no.strip():
        raise AppException("入职日期不能晚于今日，工号不能为空", status_code=422)
    async with get_session_context() as session:
        person = await repo.person_for_hire(session, user, payload.user_id, payload.org_id)
        if person is None:
            raise AppException("账号未绑定有效人员、不属于该组织或超出授权范围", status_code=404)
        if not await repo.employee_type_exists(session, payload.employee_type_code):
            raise AppException("请选择有效员工类型", status_code=422)
        row = await domain.hire(session, org_id=payload.org_id, party_id=person.party_id,
            values={"employee_no": payload.employee_no.strip(), "employee_type_code": payload.employee_type_code,
                    "hire_date": payload.hire_date}, department_id=None, actor_id=user.user_id)
        await session.commit()
        return {"id": str(row.id)}


async def employee_assignments(user, employee_id):
    require_human(user)
    async with get_session_context() as session:
        employee = await repo.employee(session, user, employee_id, "hr_position_assignment:list")
        if employee is None:
            raise AppException("员工不存在或超出授权范围", status_code=404)
        return await repo.assignments(session, user, employee.id)


async def position_options(user, org_id):
    require_human(user)
    async with get_session_context() as session:
        return [{"id": str(row.id), "position_name": row.position_name, "org_id": str(row.org_id)}
                for row in await repo.positions(session, user, org_id)]


async def assign(user, payload):
    require_human(user)
    permission = "hr_position_assignment:create"
    today = local_now().date()
    async with get_session_context() as session:
        employee = await repo.employee(session, user, payload.employee_id, permission, lock=True)
        position = await repo.position(session, user, payload.position_id, permission)
        if employee is None or position is None:
            raise AppException("员工或岗位不存在或超出授权范围", status_code=404)
        if (employee.employment_status_code in LEFT_STATUSES or employee.hire_date > today
                or (employee.leave_date is not None and employee.leave_date <= today)):
            raise AppException("只能给当前在职员工分配岗位", status_code=422)
        if position.org_id != employee.org_id or not position.is_active or not await repo.valid_position_references(session, position):
            raise AppException("请选择员工所属组织内部门有效的岗位", status_code=422)
        if await repo.has_current_position(session, employee.id, position.id, today):
            raise AppException("员工已有该岗位的有效任职，请勿重复分配", status_code=409)
        if payload.is_primary:
            previous = await repo.current_primary(session, employee.id)
            if previous and ("hr_position_assignment:update" not in user.permissions or
                    await repo.assignment(session, user, previous.id, "hr_position_assignment:update") is None):
                raise AppException("替换原主岗需要该任职的结束权限", status_code=403)
            row = await domain.assign_primary(session, employee, position.department_id,
                position_id=position.id, actor_id=user.user_id, effective=today)
        else:
            row = repo.add_assignment(session, employee, position, today, user)
        await session.commit()
        return {"id": str(row.id), **({"department_id": str(position.department_id)} if payload.is_primary else {})}


async def end(user, item_id):
    require_human(user)
    permission = "hr_position_assignment:update"
    today = local_now().date()
    async with get_session_context() as session:
        row = await repo.assignment(session, user, item_id, permission)
        if row is None:
            raise AppException("任职不存在或超出授权范围", status_code=404)
        employee = await repo.employee(session, user, row.employee_id, permission, lock=True)
        if employee is None or row.org_id != employee.org_id:
            raise AppException("员工不存在或超出授权范围", status_code=404)
        if row.valid_from > today or (row.valid_to is not None and row.valid_to <= today):
            raise AppException("该任职尚未生效或已经结束", status_code=409)
        repo.finish_assignment(session, row, today, user)
        if row.is_primary:
            await domain._sync_user_department(session, employee, None, user.user_id)
        await session.commit()
        return {"department_id": None} if row.is_primary else {}


async def user_employees(user, user_id):
    require_human(user)
    async with get_session_context() as session:
        return await repo.user_employees(session, user, user_id)
