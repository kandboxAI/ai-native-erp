"""按指定日期校验当前授权内的员工主岗前置，不作历史状态回放或任用批准。"""

from dataclasses import dataclass
from datetime import date
from uuid import UUID
from collections.abc import Awaitable, Callable

from sqlalchemy import false

from app.auth.dependencies import require_plugin_enabled
from app.auth.schemas import AuthenticatedUser
from app.auth.scope_filters import ensure_org_access, table_scope_condition
from app.core.exceptions import AppException
from app.framework.db.tenant import get_tenant_schema

from .models import HrEmployee, HrPositionAssignment
from .personnel_reference_repository import repository

READ_PERMISSION = "hr_employee:list"


class PersonnelReferenceError(AppException):
    def __init__(self, message: str, status_code: int, reason_key: str):
        super().__init__(message, status_code)
        self.reason_key = reason_key


@dataclass(frozen=True)
class EmployeePrimaryReference:
    employee_id: UUID
    primary_assignment_id: UUID
    org_id: UUID
    business_date: date
    personnel_check_status: str = "checked_current_status"


@dataclass(frozen=True)
class EmployeeAvailabilityReference:
    """业务可用性结论；主岗资料缺项只提示，不代替完整任用前置。"""

    employee_id: UUID
    primary_assignment_id: UUID | None
    org_id: UUID
    business_date: date
    personnel_check_status: str = "checked_current_status"
    warnings: tuple[str, ...] = ()


async def validate_linked_employee_available_at(
    session, *, current_user: AuthenticatedUser, org_id: UUID,
    employee_id: UUID, party_id: UUID, business_date: date,
    authorize_link: Callable[[], Awaitable[bool]],
) -> EmployeeAvailabilityReference:
    """内部业务校验契约，不授予员工档案查询权限，不注册HTTP入口。

    调用方必须在同一会话以当前业务权限及数据范围重读来源记录，确认
    来源记录的组织、人员和员工关联全部一致；回调拒绝时不读取HR。
    HR只检查该关联员工的雇佣状态/日期，返回最小结论及主岗资料提示。
    独立HR档案和完整任用入口仍要求HR权限；L2不依赖调用方业务模型。
    """
    await require_plugin_enabled("edu")(current_user)
    if get_tenant_schema() != current_user.tenant_schema:
        raise _denied()
    if (type(business_date) is not date
            or any(not isinstance(value, UUID) for value in (org_id, employee_id, party_id))):
        raise PersonnelReferenceError("请提供业务日期和组织、员工、人员UUID", 422, "invalid_payload")
    with session.no_autoflush:
        if await authorize_link() is not True:
            raise _unavailable()
        employee = await repository.linked_employee(session, org_id, employee_id)
        if employee is None:
            raise _unavailable()
        _validate_employment(employee, party_id, business_date)
        assignments = await repository.linked_primary_assignments_at(session, org_id, employee_id, business_date)
    warnings = ()
    if len(assignments) != 1:
        warnings = (("未配置所选日期的可用主岗，请补充人事资料；不影响本次业务操作"
                     if not assignments else "所选日期存在多条主岗任职，请核对人事资料；不影响本次业务操作"),)
    return EmployeeAvailabilityReference(employee_id, assignments[0] if len(assignments) == 1 else None,
                                         org_id, business_date, warnings=warnings)


def _validate_employment(employee, party_id, business_date):
    if employee.party_id != party_id:
        raise PersonnelReferenceError("员工与所选人员不一致", 409, "personnel_reference_mismatch")
    if employee.leave_date is not None and employee.leave_date < employee.hire_date:
        raise PersonnelReferenceError("员工入离职日期不合法，请先维护人事资料", 400, "invalid_interval")
    if (business_date < employee.hire_date
            or (employee.leave_date is not None and business_date >= employee.leave_date)):
        raise PersonnelReferenceError("业务日期不在员工雇佣期间", 400, "invalid_date_window")
    if employee.employment_status_code not in {"active", "probation"}:
        raise PersonnelReferenceError("员工当前状态不支持新增任用引用", 409, "personnel_status_ineligible")


async def validate_employee_available_at(
    session, *, current_user: AuthenticatedUser, org_id: UUID,
    employee_id: UUID, party_id: UUID, business_date: date,
) -> EmployeeAvailabilityReference:
    """复用HR权限/范围、人员归属、雇佣状态和日期校验，只降级主岗资料问题。

    不吞权限拒绝、隐藏/删除的员工、人员不符、离职或未入职等错误，
    不读取或向调用者返回人事敏感字段；不修改数据。
    """
    try:
        result = await validate_employee_primary_at(
            session, current_user=current_user, org_id=org_id,
            employee_id=employee_id, party_id=party_id, business_date=business_date,
        )
    except PersonnelReferenceError as exc:
        # 这两项只会在员工身份、权限及雇佣可用性已通过后产生。
        if exc.reason_key not in {"personnel_assignment_unavailable", "overlap"}:
            raise
        warning = ("未配置所选日期的可用主岗，请补充人事资料；不影响本次业务操作"
                   if exc.reason_key == "personnel_assignment_unavailable"
                   else "所选日期存在多条主岗任职，请核对人事资料；不影响本次业务操作")
        return EmployeeAvailabilityReference(
            employee_id, None, org_id, business_date, warnings=(warning,))
    return EmployeeAvailabilityReference(
        result.employee_id, result.primary_assignment_id, result.org_id,
        result.business_date, result.personnel_check_status)


async def validate_employee_primary_at(
    session, *, current_user: AuthenticatedUser, org_id: UUID,
    employee_id: UUID, party_id: UUID, business_date: date,
) -> EmployeePrimaryReference:
    """同租户调用者提供会话/事务；无写入、flush、commit或会话创建。

    固定要求HR读权限，并对两表应用当前范围。日期用于入离职和主岗有效期，
    active/probation为当前状态，不能证明历史当时状态。成功仅代表人事前置；
    不验证部门/岗位启停、教师能力，不授予新增教学引用或写入权限。
    """
    await require_plugin_enabled("edu")(current_user)
    if (READ_PERMISSION not in current_user.permissions
            or get_tenant_schema() != current_user.tenant_schema):
        raise _denied()
    if (type(business_date) is not date
            or any(not isinstance(value, UUID) for value in (org_id, employee_id, party_id))):
        raise PersonnelReferenceError("请提供业务日期和组织、员工、人员UUID", 422, "invalid_payload")
    try:
        for table in (HrEmployee, HrPositionAssignment):
            condition = table_scope_condition(table, current_user, READ_PERMISSION)
            if condition is not None and condition.compare(false()):
                raise _denied()
    except AppException as exc:
        raise _denied() from exc
    try:
        ensure_org_access(current_user, org_id, READ_PERMISSION)
    except AppException as exc:
        raise _unavailable() from exc
    with session.no_autoflush:
        employee = await repository.employee(session, current_user, org_id, employee_id)
        if employee is None:
            raise _unavailable()
        _validate_employment(employee, party_id, business_date)
        assignments = await repository.primary_assignments_at(
            session, current_user, org_id, employee_id, business_date)
    if not assignments:
        # 不区分不存在与被范围过滤，不泄漏隐藏任职。
        raise PersonnelReferenceError("所选日期无可用主岗任职", 409, "personnel_assignment_unavailable")
    if len(assignments) != 1:
        raise PersonnelReferenceError("所选日期主岗任职重叠，请先核对人事资料", 409, "overlap")
    return EmployeePrimaryReference(
        employee_id=employee_id, primary_assignment_id=assignments[0],
        org_id=org_id, business_date=business_date,
    )


def _denied():
    return PersonnelReferenceError("无权读取人事引用", 403, "personnel_permission_denied")


def _unavailable():
    return PersonnelReferenceError("人事引用不存在或无权访问", 404, "personnel_reference_unavailable")
