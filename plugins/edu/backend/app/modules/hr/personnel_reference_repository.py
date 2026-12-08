"""人事最小投影：档案引用使用HR范围；业务关联检查由公开服务先验证来源授权。"""

from sqlalchemy import or_
from sqlmodel import select

from app.auth.scope_filters import scoped_conditions

from .models import HrEmployee, HrPositionAssignment


class PersonnelReferenceRepository:
    async def employee_identity_by_no(self, session, org_id, employee_no):
        statement = select(HrEmployee.id, HrEmployee.party_id, HrEmployee.employment_status_code).where(
            HrEmployee.org_id == org_id, HrEmployee.employee_no == employee_no,
            HrEmployee.deleted_at.is_(None),
        ).with_for_update()
        return (await session.exec(statement)).one_or_none()

    async def linked_employee(self, session, org_id, employee_id):
        """供已验证业务关联的内部校验使用，仅投影该组织该人员的单个员工。"""
        statement = select(
            HrEmployee.id, HrEmployee.party_id, HrEmployee.hire_date,
            HrEmployee.leave_date, HrEmployee.employment_status_code,
        ).where(
            HrEmployee.id == employee_id, HrEmployee.org_id == org_id,
            HrEmployee.deleted_at.is_(None),
        )
        return (await session.exec(statement)).one_or_none()

    async def linked_primary_assignments_at(self, session, org_id, employee_id, business_date):
        statement = select(HrPositionAssignment.id).where(
            HrPositionAssignment.employee_id == employee_id,
            HrPositionAssignment.org_id == org_id,
            HrPositionAssignment.is_primary.is_(True),
            HrPositionAssignment.valid_from <= business_date,
            or_(HrPositionAssignment.valid_to.is_(None), HrPositionAssignment.valid_to > business_date),
        ).limit(2)
        return (await session.exec(statement)).all()

    async def employee(self, session, user, org_id, employee_id):
        statement = select(
            HrEmployee.id, HrEmployee.party_id, HrEmployee.hire_date,
            HrEmployee.leave_date, HrEmployee.employment_status_code,
        ).where(
            HrEmployee.id == employee_id, HrEmployee.org_id == org_id,
            *scoped_conditions(HrEmployee, user, "hr_employee:list"),
        )
        return (await session.exec(statement)).one_or_none()

    async def primary_assignments_at(self, session, user, org_id, employee_id, business_date):
        statement = select(HrPositionAssignment.id).where(
            HrPositionAssignment.employee_id == employee_id,
            HrPositionAssignment.org_id == org_id,
            HrPositionAssignment.is_primary.is_(True),
            HrPositionAssignment.valid_from <= business_date,
            or_(HrPositionAssignment.valid_to.is_(None),
                HrPositionAssignment.valid_to > business_date),
            *scoped_conditions(HrPositionAssignment, user, "hr_employee:list"),
        ).limit(2)
        return (await session.exec(statement)).all()


repository = PersonnelReferenceRepository()
