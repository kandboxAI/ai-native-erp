"""只读契约：按当前账号的有效雇佣、主岗/兼岗解析岗位，不返回人事档案。"""
from sqlalchemy import exists, or_
from sqlmodel import select

from app.framework.datetime_local import local_now
from app.modules.department.models import SysDepartment
from app.modules.masterdata.models import MdPerson
from app.modules.position.models import SysPosition
from .models import HrEmployee, HrPositionAssignment, LEFT_STATUSES


def position_membership_condition(user, position_id, org_id, *, user_id=None):
    today = local_now().date()
    subject_id = user.user_id if user_id is None else user_id
    return exists(select(HrPositionAssignment.id)
        .join(HrEmployee, HrEmployee.id == HrPositionAssignment.employee_id)
        .join(MdPerson, MdPerson.party_id == HrEmployee.party_id)
        .join(SysDepartment, SysDepartment.id == HrPositionAssignment.department_id)
        .join(SysPosition, SysPosition.id == HrPositionAssignment.position_id)
        .where(MdPerson.user_id == subject_id, MdPerson.deleted_at.is_(None),
            HrEmployee.org_id == org_id, HrEmployee.deleted_at.is_(None),
            HrEmployee.employment_status_code.not_in(LEFT_STATUSES), HrEmployee.hire_date <= today,
            or_(HrEmployee.leave_date.is_(None), HrEmployee.leave_date > today),
            HrPositionAssignment.org_id == org_id, HrPositionAssignment.valid_from <= today,
            or_(HrPositionAssignment.valid_to.is_(None), HrPositionAssignment.valid_to > today),
            SysDepartment.org_id == org_id, SysDepartment.deleted_at.is_(None), SysDepartment.is_active.is_(True),
            SysPosition.id == position_id, SysPosition.org_id == org_id,
            SysPosition.department_id == HrPositionAssignment.department_id,
            SysPosition.deleted_at.is_(None), SysPosition.is_active.is_(True)))
