"""本人有效任职读取契约：只返回当前主组织岗位标识和名称。"""
from sqlalchemy import or_, select

from app.modules.masterdata.models import MdPerson
from app.modules.position.models import SysPosition
from .models import HrEmployee, HrPositionAssignment, LEFT_STATUSES


async def current_positions(session, user, today):
    return (await session.execute(select(SysPosition.id, SysPosition.position_name)
        .join(HrPositionAssignment, HrPositionAssignment.position_id == SysPosition.id)
        .join(HrEmployee, HrEmployee.id == HrPositionAssignment.employee_id)
        .join(MdPerson, MdPerson.party_id == HrEmployee.party_id)
        .where(MdPerson.user_id == user.user_id, MdPerson.deleted_at.is_(None),
               HrEmployee.org_id == user.org_id, HrEmployee.deleted_at.is_(None),
               HrEmployee.employment_status_code.not_in(LEFT_STATUSES), HrEmployee.hire_date <= today,
               or_(HrEmployee.leave_date.is_(None), HrEmployee.leave_date > today),
               HrPositionAssignment.org_id == user.org_id, HrPositionAssignment.valid_from <= today,
               or_(HrPositionAssignment.valid_to.is_(None), HrPositionAssignment.valid_to > today),
               SysPosition.org_id == user.org_id, SysPosition.deleted_at.is_(None), SysPosition.is_active.is_(True))
        .distinct().order_by(SysPosition.position_name, SysPosition.id))).all()
