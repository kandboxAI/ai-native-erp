"""人事配置专用读取契约：授权范围内的账号、员工、岗位及任职。"""
from sqlalchemy import func
from sqlmodel import select
from app.auth.scope_filters import scoped_conditions
from app.framework.db.models import utc_now
from app.modules.department.models import SysDepartment
from app.modules.masterdata.models import MdPerson
from app.modules.organization.models import SysOrg
from app.modules.position.models import SysPosition
from app.modules.user_profile.models import SysUser
from app.modules.user_profile.service import scope_condition as user_scope_condition
from .models import HrEmployee, HrPositionAssignment


async def employee_page(session, user, params):
    filters = [*scoped_conditions(HrEmployee, user, "hr_employee:list"), MdPerson.deleted_at.is_(None)]
    if params.keyword:
        filters.append((MdPerson.full_name.icontains(params.keyword, autoescape=True)) |
                       (HrEmployee.employee_no.icontains(params.keyword, autoescape=True)))
    statement = select(HrEmployee, MdPerson.full_name).join(MdPerson, MdPerson.party_id == HrEmployee.party_id).where(*filters)
    total = (await session.exec(select(func.count()).select_from(statement.subquery()))).one()
    rows = (await session.exec(statement.order_by(HrEmployee.employee_no, HrEmployee.id)
        .offset((params.page - 1) * params.page_size).limit(params.page_size))).all()
    return {"items": [{"id": str(row.id), "org_id": str(row.org_id), "employee_no": row.employee_no,
                       "employee_name": name, "employment_status_code": row.employment_status_code} for row, name in rows],
            "total": total, "page": params.page, "page_size": params.page_size}


async def employee(session, user, employee_id, permission, *, lock=False):
    statement = select(HrEmployee).where(HrEmployee.id == employee_id, *scoped_conditions(HrEmployee, user, permission))
    return (await session.exec(statement.with_for_update() if lock else statement)).first()


async def person_options(session, user, query):
    statement = select(SysUser.id, SysUser.display_name, SysUser.org_id).join(MdPerson, MdPerson.user_id == SysUser.id).where(
        SysUser.is_active.is_(True), SysUser.deleted_at.is_(None), MdPerson.deleted_at.is_(None),
        SysUser.display_name.icontains(query, autoescape=True))
    condition = user_scope_condition(user, "hr_employee:create")
    if condition is not None:
        statement = statement.where(condition)
    rows = (await session.exec(statement.order_by(SysUser.id).limit(50))).all()
    return [{"id": str(identifier), "name": name, "org_id": str(org_id) if org_id else None}
            for identifier, name, org_id in rows]


async def person_for_hire(session, user, user_id, org_id):
    statement = select(MdPerson).join(SysUser, SysUser.id == MdPerson.user_id).where(
        SysUser.id == user_id, SysUser.org_id == org_id, SysUser.deleted_at.is_(None), SysUser.is_active.is_(True),
        MdPerson.deleted_at.is_(None))
    condition = user_scope_condition(user, "hr_employee:create")
    if condition is not None:
        statement = statement.where(condition)
    return (await session.exec(statement)).first()


async def positions(session, user, org_id):
    return (await session.exec(select(SysPosition).where(SysPosition.org_id == org_id,
        SysPosition.is_active.is_(True),
        *scoped_conditions(SysPosition, user, "hr_position_assignment:create"))
        .order_by(SysPosition.position_name, SysPosition.id))).all()


async def position(session, user, position_id, permission):
    return (await session.exec(select(SysPosition).where(SysPosition.id == position_id,
        *scoped_conditions(SysPosition, user, permission)))).first()


async def assignments(session, user, employee_id):
    rows = (await session.exec(select(HrPositionAssignment, SysPosition.position_name)
        .outerjoin(SysPosition, SysPosition.id == HrPositionAssignment.position_id)
        .where(HrPositionAssignment.employee_id == employee_id,
            *scoped_conditions(HrPositionAssignment, user, "hr_position_assignment:list"))
        .order_by(HrPositionAssignment.valid_from.desc(), HrPositionAssignment.id.desc()))).all()
    return [{**row.model_dump(mode="json"), "position_name": name or "历史部门任职"} for row, name in rows]


async def assignment(session, user, item_id, permission):
    return (await session.exec(select(HrPositionAssignment).where(HrPositionAssignment.id == item_id,
        *scoped_conditions(HrPositionAssignment, user, permission)).with_for_update())).first()


async def has_current_position(session, employee_id, position_id, today):
    return (await session.exec(select(HrPositionAssignment.id).where(HrPositionAssignment.employee_id == employee_id,
        HrPositionAssignment.position_id == position_id, HrPositionAssignment.valid_from <= today,
        (HrPositionAssignment.valid_to.is_(None)) | (HrPositionAssignment.valid_to > today)))).first() is not None


def finish_assignment(session, assignment, today, user):
    assignment.valid_to = today
    assignment.updated_by = user.user_id
    assignment.updated_at = utc_now()
    session.add(assignment)


def add_assignment(session, employee, position, today, user):
    assignment = HrPositionAssignment(org_id=employee.org_id, employee_id=employee.id,
        department_id=position.department_id, position_id=position.id,
        is_primary=False, valid_from=today, change_reason_code="concurrent", created_by=user.user_id, updated_by=user.user_id)
    session.add(assignment)
    return assignment


async def valid_position_references(session, position):
    department = await session.get(SysDepartment, position.department_id)
    return bool(department is not None and department.org_id == position.org_id
                and department.deleted_at is None and department.is_active)


async def employee_type_exists(session, code):
    from app.modules.dictionary.models import SysDict
    from app.modules.dictionary_item.models import SysDictItem
    return (await session.exec(select(SysDictItem.id).join(SysDict, SysDict.id == SysDictItem.dict_id).where(
        SysDict.dict_code == "hr_employee_type", SysDict.is_active.is_(True), SysDict.deleted_at.is_(None),
        SysDictItem.item_code == code, SysDictItem.is_active.is_(True), SysDictItem.deleted_at.is_(None)))).first() is not None


async def setup_options(session, user, permission):
    from app.modules.dictionary.models import SysDict
    from app.modules.dictionary_item.models import SysDictItem
    organizations = (await session.exec(select(SysOrg).where(SysOrg.is_active.is_(True),
        *scoped_conditions(SysOrg, user, permission)).order_by(SysOrg.org_name))).all()
    types = (await session.exec(select(SysDict.dict_code, SysDictItem.item_code, SysDictItem.item_name).join(SysDict,
        SysDict.id == SysDictItem.dict_id).where(SysDict.dict_code.in_(["hr_employee_type", "hr_employment_status"]), SysDict.deleted_at.is_(None),
        SysDict.is_active.is_(True), SysDictItem.is_active.is_(True), SysDictItem.deleted_at.is_(None)))).all()
    return {"organizations": [{"id": str(row.id), "name": row.org_name} for row in organizations],
            "employee_types": [{"code": code, "name": name} for kind, code, name in types if kind == "hr_employee_type"],
            "employment_statuses": [{"code": code, "name": name} for kind, code, name in types if kind == "hr_employment_status"]}


async def current_primary(session, employee_id):
    return (await session.exec(select(HrPositionAssignment).where(HrPositionAssignment.employee_id == employee_id,
        HrPositionAssignment.is_primary.is_(True), HrPositionAssignment.valid_to.is_(None)))).first()


async def user_employees(session, user, user_id):
    """按账号精确读取授权范围内的雇佣记录，不按姓名匹配人员。"""
    statement = select(HrEmployee, MdPerson.full_name).join(MdPerson, MdPerson.party_id == HrEmployee.party_id).join(
        SysUser, SysUser.id == MdPerson.user_id).where(SysUser.id == user_id,
        SysUser.deleted_at.is_(None), MdPerson.deleted_at.is_(None),
        *scoped_conditions(HrEmployee, user, "hr_employee:list"))
    condition = user_scope_condition(user, "hr_employee:list")
    if condition is not None:
        statement = statement.where(condition)
    rows = (await session.exec(statement.order_by(HrEmployee.hire_date.desc(), HrEmployee.id))).all()
    return [{"id": str(row.id), "org_id": str(row.org_id), "employee_no": row.employee_no,
             "employee_name": name, "employment_status_code": row.employment_status_code} for row, name in rows]
