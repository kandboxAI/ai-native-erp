"""人事（L2）领域服务：入职、员工信息维护、调岗、离职，以及向 L1 注册汇报线提供器。

只在调用方的事务内修改，不提交。上层（如 L3 教育的教师）通过这里建立员工与主岗任职，不直接写 hr_ 表。
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import date
from typing import Any
from uuid import UUID

from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

from app.core.exceptions import AppException
from app.framework.datetime_local import local_now
from app.modules.department.models import SysDepartment
from app.modules.masterdata.models import MdPerson
from app.modules.message_bus.service import enqueue_event
from app.modules.position.models import SysPosition
from app.modules.position.reporting import DepartmentHeadProvider, register_reporting_line_provider
from app.modules.system_setting.repository import repository as setting_repository
from app.modules.user_profile.models import SysUser

from .models import LEFT_STATUSES, HrEmployee, HrPositionAssignment

DISABLE_ACCOUNT_ON_LEAVE = "hr_disable_account_on_leave"
EMPLOYEE_FIELDS = (
    "employee_no", "employee_type_code", "employment_status_code", "hire_date", "regular_date",
    "highest_education_code", "title_series_code", "title_level_code", "title_appointed_on",
)

EmployeeLeftHandler = Callable[[AsyncSession, HrEmployee], Awaitable[None]]
_left_handlers: list[EmployeeLeftHandler] = []


def register_employee_left_handler(handler: EmployeeLeftHandler) -> None:
    """上层模块登记“员工离职”时要做的事（例如教育把教师置为不在任）；在离职的同一事务中执行。"""
    if handler not in _left_handlers:
        _left_handlers.append(handler)


def _today() -> date:
    return local_now().date()


async def current_employee(session: AsyncSession, party_id: UUID, org_id: UUID) -> HrEmployee | None:
    """人员在组织内未离职的员工记录。"""
    return (await session.exec(select(HrEmployee).where(
        HrEmployee.party_id == party_id, HrEmployee.org_id == org_id, HrEmployee.deleted_at.is_(None),
        HrEmployee.employment_status_code.not_in(LEFT_STATUSES),
    ))).first()


async def employee_identity_by_no(session, *, org_id: UUID, employee_no: str):
    """建档关联内部契约。调用方先验证业务写入组织与编号来源，仅返回身份和在职状态。"""
    from .personnel_reference_repository import repository
    return await repository.employee_identity_by_no(session, org_id, employee_no)


async def primary_assignment(session: AsyncSession, employee_id: UUID) -> HrPositionAssignment | None:
    return (await session.exec(select(HrPositionAssignment).where(
        HrPositionAssignment.employee_id == employee_id, HrPositionAssignment.is_primary.is_(True),
        HrPositionAssignment.valid_to.is_(None),
    ))).first()


async def primary_assignments(session: AsyncSession, employee_ids: set[UUID]) -> dict[UUID, HrPositionAssignment]:
    if not employee_ids:
        return {}
    rows = (await session.exec(select(HrPositionAssignment).where(
        HrPositionAssignment.employee_id.in_(employee_ids), HrPositionAssignment.is_primary.is_(True),
        HrPositionAssignment.valid_to.is_(None),
    ))).all()
    return {row.employee_id: row for row in rows}


async def _sync_user_department(session: AsyncSession, employee: HrEmployee, department_id: UUID | None, actor_id: UUID | None) -> None:
    """sys_user.department_id 是主岗部门的冗余字段，由任职维护。"""
    user = (await session.exec(
        select(SysUser).join(MdPerson, MdPerson.user_id == SysUser.id).where(MdPerson.party_id == employee.party_id)
    )).first()
    if user is not None and user.department_id != department_id:
        user.department_id = department_id
        user.updated_by = actor_id
        session.add(user)


async def assign_primary(
    session: AsyncSession, employee: HrEmployee, department_id: UUID | None, *, actor_id: UUID | None,
    position_id: UUID | None = None, reason: str = "transfer", effective: date | None = None,
) -> HrPositionAssignment | None:
    """设置主岗：部门或岗位变化时结束原主岗、建立新主岗；department_id 为空表示结束主岗。"""
    effective = effective or _today()
    if position_id is not None:
        position = await session.get(SysPosition, position_id)
        if position is None or position.deleted_at is not None:
            raise AppException("岗位不存在", status_code=422)
        if department_id is not None and department_id != position.department_id:
            raise AppException("任职部门必须与岗位所属部门一致", status_code=422)
        department_id = position.department_id
    if department_id is not None and await session.get(SysDepartment, department_id) is None:
        raise AppException("部门不存在", status_code=422)
    current = await primary_assignment(session, employee.id)
    if current is not None and current.department_id == department_id and current.position_id == position_id:
        return current
    if current is not None:
        current.valid_to = max(effective, current.valid_from)
        current.updated_by = actor_id
        session.add(current)
        await session.flush()
    created = None
    if department_id is not None:
        created = HrPositionAssignment(
            org_id=employee.org_id, employee_id=employee.id, department_id=department_id, position_id=position_id,
            is_primary=True, valid_from=effective, change_reason_code="hire" if current is None else reason,
            created_by=actor_id, updated_by=actor_id,
        )
        session.add(created)
    await _sync_user_department(session, employee, department_id, actor_id)
    return created


async def hire(
    session: AsyncSession, *, org_id: UUID, party_id: UUID, values: dict[str, Any], department_id: UUID | None, actor_id: UUID | None,
) -> HrEmployee:
    """入职：建员工和主岗任职。values 取 EMPLOYEE_FIELDS 中的键。"""
    if await current_employee(session, party_id, org_id) is not None:
        raise AppException("此人在本组织已有未离职的员工记录", status_code=409)
    data = {key: values[key] for key in EMPLOYEE_FIELDS if values.get(key) is not None}
    data.setdefault("employment_status_code", "active")
    data.setdefault("hire_date", _today())
    employee = HrEmployee(org_id=org_id, party_id=party_id, created_by=actor_id, updated_by=actor_id, **data)
    session.add(employee)
    await session.flush()
    if employee.employment_status_code in LEFT_STATUSES:
        await leave(session, employee, actor_id=actor_id, leave_date=data.get("leave_date"))
        return employee
    await assign_primary(session, employee, department_id, actor_id=actor_id, reason="hire", effective=employee.hire_date)
    enqueue_event(
        session, producer_module_code="hr", event_type_code="hr_employee_hired", routing_key="hr.employee.hired",
        payload={"employee_id": str(employee.id), "party_id": str(party_id), "org_id": str(org_id)}, created_by=actor_id,
    )
    return employee


async def update_employee(
    session: AsyncSession, employee: HrEmployee, values: dict[str, Any], *, actor_id: UUID | None, department_id: Any = ...,
) -> HrEmployee:
    """修改员工信息；department_id 传入时同时调整主岗部门；在职状态改为离职或退休时按离职处理。"""
    status_before = employee.employment_status_code
    for key in EMPLOYEE_FIELDS:
        if key in values and values[key] is not None:
            setattr(employee, key, values[key])
    employee.updated_by = actor_id
    session.add(employee)
    if employee.employment_status_code in LEFT_STATUSES and status_before not in LEFT_STATUSES:
        await leave(session, employee, actor_id=actor_id)
    elif department_id is not ... and employee.employment_status_code not in LEFT_STATUSES:
        before = await primary_assignment(session, employee.id)
        await assign_primary(session, employee, department_id, actor_id=actor_id)
        if before is not None and before.department_id != department_id:
            enqueue_event(
                session, producer_module_code="hr", event_type_code="hr_employee_transferred", routing_key="hr.employee.transferred",
                payload={"employee_id": str(employee.id), "department_id": str(department_id) if department_id else None}, created_by=actor_id,
            )
    return employee


async def leave(
    session: AsyncSession, employee: HrEmployee, *, actor_id: UUID | None, leave_date: date | None = None, reason_code: str | None = None,
) -> None:
    """离职：改状态、结束全部在职任职、执行上层登记的处理、写事件；按系统参数决定是否停用账号。"""
    when = leave_date or _today()
    if employee.employment_status_code not in LEFT_STATUSES:
        employee.employment_status_code = "resigned"
    employee.leave_date = employee.leave_date or when
    employee.leave_reason_code = reason_code or employee.leave_reason_code
    employee.updated_by = actor_id
    session.add(employee)
    for assignment in (await session.exec(select(HrPositionAssignment).where(
        HrPositionAssignment.employee_id == employee.id, HrPositionAssignment.valid_to.is_(None),
    ))).all():
        assignment.valid_to = max(when, assignment.valid_from)
        assignment.updated_by = actor_id
        session.add(assignment)
    await _sync_user_department(session, employee, None, actor_id)
    for handler in _left_handlers:
        await handler(session, employee)
    setting = await setting_repository.get_by_key(session, DISABLE_ACCOUNT_ON_LEAVE)
    if setting is not None and setting.is_active and str(setting.setting_value or "").strip().lower() in {"1", "true", "yes", "on"}:
        user = (await session.exec(
            select(SysUser).join(MdPerson, MdPerson.user_id == SysUser.id).where(MdPerson.party_id == employee.party_id)
        )).first()
        if user is not None and user.is_active:
            user.is_active = False
            user.updated_by = actor_id
            session.add(user)
    enqueue_event(
        session, producer_module_code="hr", event_type_code="hr_employee_left", routing_key="hr.employee.left",
        payload={"employee_id": str(employee.id), "party_id": str(employee.party_id), "leave_date": employee.leave_date.isoformat()},
        created_by=actor_id,
    )


class EmployeeReportingLine(DepartmentHeadProvider):
    """汇报线提供器的人事实现：主岗任职 → 指定上级 / 上级岗位的在任者；查不到时退回默认实现（部门负责人）。"""

    async def _primary(self, session: AsyncSession, party_id: UUID) -> HrPositionAssignment | None:
        return (await session.exec(
            select(HrPositionAssignment).join(HrEmployee, HrEmployee.id == HrPositionAssignment.employee_id)
            .where(HrEmployee.party_id == party_id, HrEmployee.deleted_at.is_(None), HrEmployee.employment_status_code.not_in(LEFT_STATUSES),
                   HrPositionAssignment.is_primary.is_(True), HrPositionAssignment.valid_to.is_(None))
        )).first()

    async def _holder(self, session: AsyncSession, position_id: UUID) -> UUID | None:
        return (await session.exec(
            select(HrEmployee.party_id).join(HrPositionAssignment, HrPositionAssignment.employee_id == HrEmployee.id)
            .where(HrPositionAssignment.position_id == position_id, HrPositionAssignment.valid_to.is_(None),
                   HrEmployee.employment_status_code.not_in(LEFT_STATUSES))
        )).first()

    async def primary_department_id(self, session: AsyncSession, party_id: UUID) -> UUID | None:
        assignment = await self._primary(session, party_id)
        return assignment.department_id if assignment is not None else await super().primary_department_id(session, party_id)

    async def direct_manager_party_id(self, session: AsyncSession, party_id: UUID) -> UUID | None:
        assignment = await self._primary(session, party_id)
        if assignment is None:
            return await super().direct_manager_party_id(session, party_id)
        if assignment.manager_employee_id is not None:
            manager = await session.get(HrEmployee, assignment.manager_employee_id)
            if manager is not None and manager.employment_status_code not in LEFT_STATUSES:
                return manager.party_id
        if assignment.position_id is not None:
            position = await session.get(SysPosition, assignment.position_id)
            parent_id = position.parent_position_id if position is not None else None
            while parent_id is not None:
                holder = await self._holder(session, parent_id)
                if holder is not None and holder != party_id:
                    return holder
                parent = await session.get(SysPosition, parent_id)
                parent_id = parent.parent_position_id if parent is not None else None
        head = (await session.exec(select(SysPosition.id).where(
            SysPosition.department_id == assignment.department_id, SysPosition.is_department_head.is_(True), SysPosition.deleted_at.is_(None),
        ))).first()
        if head is not None:
            holder = await self._holder(session, head)
            if holder is not None and holder != party_id:
                return holder
        return await super().direct_manager_party_id(session, party_id)


register_reporting_line_provider(EmployeeReportingLine())
