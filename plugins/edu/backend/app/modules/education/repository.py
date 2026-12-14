"""教务基础数据仓储：各实体的 CRUD 规格、人员（md_person）组合实体、有效期关系维护与下拉选项。"""

from __future__ import annotations

from app.modules.file.service import DOCUMENT_MAX_BYTES, register_file_access, register_file_scene, service as file_service
from app.core.exceptions import AppException

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from typing import Any
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import Text, cast, func, or_, update
from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

from app.auth.schemas import AuthenticatedUser
from app.auth.scope_filters import scoped_conditions
from app.framework.crud.repository import SqlModelCrudRepository
from app.framework.db.models import utc_now
from app.modules.department.models import SysDepartment
from app.modules.organization.models import SysOrg
from app.modules.admission.models import AdmTeacher
from app.modules.masterdata.identity import ID_CARD
from app.modules.masterdata.models import MdParty, MdPerson, MdPersonContact, MdPersonPii
from app.modules.user_profile.models import SysUser

from .student_models import EduStudentInsurance, EduStudentPhysicalExam
from .student_schemas import InsuranceCreate, InsuranceItem, InsuranceUpdate, PhysicalExamCreate, PhysicalExamItem, PhysicalExamUpdate
from . import scope as _scope  # noqa: F401  导入即登记关系数据范围
from .models import (
    EduAcademicYear,
    EduAccessPoint,
    EduAttendanceRecord,
    EduAttendanceSession,
    EduClass,
    EduClassHeadTeacher,
    EduClassMajor,
    EduClassMember,
    EduCourse,
    EduCourseOffering,
    EduDutyRule,
    EduGuardian,
    EduMajor,
    EduOfferingTeacher,
    EduRegistration,
    EduRoom,
    EduSchedulingRule,
    EduStudent,
    EduStudentGuardian,
    EduTeacher,
    EduTeacherCourse,
    EduTeacherScheduleProfile,
    EduTeacherUnavailable,
    EduTerm,
    EduTimeSlot,
)
from .schemas import (
    AcademicYearCreate,
    AcademicYearItem,
    AcademicYearUpdate,
    AccessPointCreate,
    AccessPointItem,
    AccessPointUpdate,
    AttendanceRecordCreate,
    AttendanceRecordItem,
    AttendanceRecordUpdate,
    AttendanceSessionCreate,
    AttendanceSessionItem,
    AttendanceSessionUpdate,
    ClassCreate,
    ClassHeadTeacherCreate,
    ClassHeadTeacherItem,
    ClassHeadTeacherUpdate,
    ClassItem,
    ClassMajorCreate,
    ClassMajorItem,
    ClassMajorUpdate,
    ClassMemberCreate,
    ClassMemberItem,
    ClassMemberUpdate,
    ClassUpdate,
    CourseCreate,
    CourseItem,
    CourseOfferingCreate,
    CourseOfferingItem,
    CourseOfferingUpdate,
    CourseUpdate,
    DutyRuleCreate,
    DutyRuleItem,
    DutyRuleUpdate,
    GuardianCreate,
    GuardianItem,
    GuardianUpdate,
    MajorCreate,
    MajorItem,
    MajorUpdate,
    OfferingTeacherCreate,
    OfferingTeacherItem,
    OfferingTeacherUpdate,
    RegistrationCreate,
    RegistrationItem,
    RegistrationUpdate,
    RoomCreate,
    RoomItem,
    RoomUpdate,
    SchedulingRuleCreate,
    SchedulingRuleItem,
    SchedulingRuleUpdate,
    StudentCreate,
    StudentGuardianCreate,
    StudentGuardianItem,
    StudentGuardianUpdate,
    StudentItem,
    StudentUpdate,
    TeacherCourseCreate,
    TeacherCourseItem,
    TeacherCourseUpdate,
    TeacherCreate,
    TeacherItem,
    TeacherScheduleProfileCreate,
    TeacherScheduleProfileItem,
    TeacherScheduleProfileUpdate,
    TeacherUnavailableCreate,
    TeacherUnavailableItem,
    TeacherUnavailableUpdate,
    TeacherUpdate,
    TermCreate,
    TermItem,
    TermUpdate,
    TimeSlotCreate,
    TimeSlotItem,
    TimeSlotUpdate,
)

PERSON_FIELDS = ("full_name", "gender_code", "birth_date", "ethnicity_code", "native_place", "user_id")


def is_open(row: Any, today: date | None = None) -> bool:
    today = today or date.today()
    return row.valid_from <= today and (row.valid_to is None or row.valid_to > today)


def open_condition(table, today: date | None = None):
    today = today or date.today()
    return (table.valid_from <= today) & or_(table.valid_to.is_(None), table.valid_to > today)


def not_ended_condition(table, today: date | None = None):
    today = today or date.today()
    return or_(table.valid_to.is_(None), table.valid_to > today)


def open_registration_ids():
    """每个学生当前有效学籍里生效日最晚的一条。学生专业、学习形式以这条学籍为准。"""
    return (
        select(EduRegistration.id)
        .where(EduRegistration.deleted_at.is_(None), open_condition(EduRegistration))
        .distinct(EduRegistration.student_id)
        .order_by(EduRegistration.student_id, EduRegistration.valid_from.desc())
    )


async def apply_student_major(session: AsyncSession, student: EduStudent, payload: dict[str, Any]) -> None:
    """班级已关联专业时，学生专业必须是其中之一；只关联一个且未填写时自动带入。

    班级没有关联专业时不改传入值。混班（两个及以上专业）未选择时拒绝，不猜测主专业。
    """
    if "class_id" not in payload and "major_id" not in payload:
        return
    class_id = payload.get("class_id")
    if "class_id" not in payload:
        member = (
            await session.exec(
                select(EduClassMember)
                .where(EduClassMember.student_id == student.id, open_condition(EduClassMember))
                .order_by(EduClassMember.valid_from.desc())
            )
        ).first()
        class_id = member.class_id if member else None
    if class_id is None:
        return
    allowed = list(
        (
            await session.exec(
                select(EduClassMajor.major_id)
                .where(EduClassMajor.class_id == class_id)
                .order_by(EduClassMajor.is_primary.desc(), EduClassMajor.major_id)
            )
        ).all()
    )
    if not allowed:
        return
    explicit = "major_id" in payload
    chosen = payload.get("major_id") if explicit else None
    if not explicit:
        chosen = (
            await session.exec(
                select(EduRegistration.major_id)
                .where(
                    EduRegistration.student_id == student.id,
                    EduRegistration.deleted_at.is_(None),
                    not_ended_condition(EduRegistration),
                )
                .order_by(EduRegistration.valid_from.desc())
            )
        ).first()
    if chosen not in allowed:
        if len(allowed) == 1 and (not explicit or chosen is None):
            chosen = allowed[0]
        elif chosen is None:
            raise AppException("该班关联了多个专业，请选择学生本人的专业", status_code=422)
        else:
            raise AppException("所选专业不属于该班级", status_code=422)
    payload["major_id"] = chosen


# ───────── 人员（md_party + md_person） ─────────
async def persons_by_party(session: AsyncSession, party_ids) -> dict[UUID, MdPerson]:
    ids = {value for value in party_ids if value}
    if not ids:
        return {}
    rows = (await session.exec(select(MdPerson).where(MdPerson.party_id.in_(ids)))).all()
    return {row.party_id: row for row in rows}


async def ensure_person(
    session: AsyncSession,
    *,
    full_name: str,
    gender_code: str | None = None,
    birth_date: date | None = None,
    ethnicity_code: str | None = None,
    native_place: str | None = None,
    user_id: UUID | None = None,
    actor_id: UUID | None = None,
) -> MdPerson:
    """有账号的人复用其人员；否则新建主体与人员。"""
    if user_id is not None:
        person = (
            await session.exec(select(MdPerson).where(MdPerson.user_id == user_id, MdPerson.deleted_at.is_(None)))
        ).first()
        if person is not None:
            return person
    party = MdParty(party_type_code="person", display_name=full_name, created_by=actor_id, updated_by=actor_id)
    session.add(party)
    await session.flush()
    person = MdPerson(
        party_id=party.id,
        full_name=full_name,
        gender_code=gender_code,
        birth_date=birth_date,
        ethnicity_code=ethnicity_code,
        native_place=native_place,
        user_id=user_id,
        created_by=actor_id,
        updated_by=actor_id,
    )
    session.add(person)
    await session.flush()
    return person


async def update_person(session: AsyncSession, party_id: UUID, values: dict[str, Any], actor_id: UUID | None, *, replace_user_link=False) -> None:
    changes = {key: values[key] for key in PERSON_FIELDS if key in values}
    if "user_id" in changes:
        from app.modules.masterdata.service import bind_person_login_user
        raw_user_id = changes.pop("user_id")
        await bind_person_login_user(session, party_id=party_id,
            user_id=UUID(str(raw_user_id)) if raw_user_id else None, actor_id=actor_id,
            replace_existing=replace_user_link)
    if not changes:
        return
    person = await session.get(MdPerson, party_id)
    if person is None:
        return
    for key, value in changes.items():
        if key == "full_name" and not value:
            continue
        setattr(person, key, value)
    person.updated_by = actor_id
    person.updated_at = utc_now()
    session.add(person)
    if changes.get("full_name"):
        party = await session.get(MdParty, party_id)
        if party is not None:
            party.display_name = changes["full_name"]
            session.add(party)


async def primary_mobiles(session: AsyncSession, party_ids) -> dict[UUID, str]:
    ids = {value for value in party_ids if value}
    if not ids:
        return {}
    rows = (
        await session.exec(
            select(MdPersonContact)
            .where(
                MdPersonContact.party_id.in_(ids),
                MdPersonContact.contact_type_code == "mobile",
                MdPersonContact.deleted_at.is_(None),
            )
            .order_by(MdPersonContact.is_primary.desc(), MdPersonContact.created_at)
        )
    ).all()
    result: dict[UUID, str] = {}
    for row in rows:
        result.setdefault(row.party_id, row.contact_value)
    return result


async def set_mobile(session: AsyncSession, party_id: UUID, mobile: str | None, actor_id: UUID | None) -> None:
    current = (
        await session.exec(
            select(MdPersonContact).where(
                MdPersonContact.party_id == party_id,
                MdPersonContact.contact_type_code == "mobile",
                MdPersonContact.is_primary.is_(True),
                MdPersonContact.deleted_at.is_(None),
            )
        )
    ).first()
    if current is not None and current.contact_value == mobile:
        return
    if current is not None:
        current.deleted_at = utc_now()
        current.deleted_by = actor_id
        session.add(current)
    if mobile:
        session.add(
            MdPersonContact(
                party_id=party_id,
                contact_type_code="mobile",
                contact_value=mobile,
                purpose_code="notify",
                is_primary=True,
                created_by=actor_id,
                updated_by=actor_id,
            )
        )


# ───────── 有效期关系 ─────────
async def sync_validity_link(
    session: AsyncSession,
    table,
    *,
    owner: dict[str, Any],
    value_column: str,
    new_value: UUID | None,
    org_id: UUID,
    actor_id: UUID | None,
    start: date | None = None,
    extra: dict[str, Any] | None = None,
    today: date | None = None,
    current_user=None,
    permission: str | None = None,
    authorized_member=None,
) -> None:
    """把 owner 当前有效的关系改为 new_value：旧关系在 start 关闭（尚未生效的直接删除），再新增一条。"""
    if table in (EduClassMember, EduClassHeadTeacher):
        from .relationship_governance_repository import sync_relationship
        return await sync_relationship(session, table, owner=owner, value_column=value_column,
            new_value=new_value, org_id=org_id, actor_id=actor_id, user=current_user,
            permission=permission, start=start, extra=extra, today=today, authorized_member=authorized_member)

    today = today or date.today()
    start = start or today
    conditions = [getattr(table, key) == value for key, value in owner.items()]
    conditions.append(not_ended_condition(table, today))
    for key, value in (extra or {}).items():
        if key.endswith("_code"):
            conditions.append(getattr(table, key) == value)
    rows = (await session.exec(select(table).where(*conditions))).all()
    keep = False
    for row in rows:
        if new_value is not None and getattr(row, value_column) == new_value and not keep:
            keep = True
            continue
        if row.valid_from >= start:
            await session.delete(row)
        else:
            row.valid_to = start
            row.updated_by = actor_id
            row.updated_at = utc_now()
            session.add(row)
    # 先落库关闭/删除，再新增，避免与有效期排他约束冲突
    await session.flush()
    if new_value is None or keep:
        return
    reopen_conditions = [getattr(table, key) == value for key, value in owner.items()]
    reopen_conditions += [getattr(table, value_column) == new_value, table.valid_to == start]
    for key, value in (extra or {}).items():
        if key.endswith("_code"):
            reopen_conditions.append(getattr(table, key) == value)
    reopen = (await session.exec(select(table).where(*reopen_conditions))).first()
    if reopen is not None:
        reopen.valid_to = None
        reopen.updated_by = actor_id
        reopen.updated_at = utc_now()
        session.add(reopen)
    else:
        session.add(
            table(
                org_id=org_id,
                **owner,
                **{value_column: new_value},
                **(extra or {}),
                valid_from=start,
                created_by=actor_id,
                updated_by=actor_id,
            )
        )
    await session.flush()


# ───────── 取号工具（教育模块内部共用：坐班、质量评估、实训室等业务模块） ─────────
async def next_entity_code(
    session: AsyncSession,
    *,
    table: Any,
    field: str,
    prefix: str,
    org_id: UUID,
    width: int = 4,
) -> str:
    """取该表在 `org_id` 范围内 `field` 列上的下一个 `{prefix}{序号}` 编码。

    只做「扫同组织同前缀取最大序号 +1」，前缀须避开纯数字以便解析序号；
    与各表 `(org_id, X_no)` 唯一索引是同一份约束的两面（撞号时由唯一索引抛 409）。
    没有 `deleted_at` 的表（物理删）不叠软删条件，否则条件本身会报错。
    """
    column = getattr(table, field)
    conditions = [column.is_not(None), column.like(f"{prefix}%"), table.org_id == UUID(str(org_id))]
    if hasattr(table, "deleted_at"):
        conditions.append(table.deleted_at.is_(None))
    seq = 0
    for value in (await session.exec(select(column).where(*conditions))).all():
        text = str(value or "").strip()
        if text.startswith(prefix) and text[len(prefix):].isdigit():
            seq = max(seq, int(text[len(prefix):]))
    return f"{prefix}{seq + 1:0{width}d}"


async def next_entity_codes(
    session: AsyncSession,
    *,
    table: Any,
    field: str,
    prefix: str,
    org_id: UUID,
    count: int,
    width: int = 4,
) -> list[str]:
    """一次取 `count` 个连续编码。

    批量建档必须走这个入口：逐条取号时后一条看不到前一条**尚未落库**的编码，
    会全部算出同一个值，落到唯一索引上就是 409。
    """
    if count <= 0:
        return []
    first = await next_entity_code(session, table=table, field=field, prefix=prefix, org_id=org_id, width=width)
    start = int(first[len(prefix):])
    return [f"{prefix}{start + offset:0{width}d}" for offset in range(count)]


# ───────── 通用仓储 ─────────
class EduCrudRepository(SqlModelCrudRepository):
    """教务表的通用 CRUD：组织为任意组织；可声明默认排序与列表补充字段。"""

    def __init__(self, *, order_by: list[Any] | None = None, **kwargs: Any) -> None:
        kwargs.setdefault("organization_write_kind", "any")
        super().__init__(**kwargs)
        self.order_columns = order_by or []

    def _list_statement(self, current_user: AuthenticatedUser):
        statement = super()._list_statement(current_user)
        return statement.order_by(*self.order_columns) if self.order_columns else statement

    def scoped(self, current_user: AuthenticatedUser, action: str = "list") -> list[Any]:
        return scoped_conditions(self.table_model, current_user, self._permission_code(action))

    def _filter_conditions(self, params):
        text_fields = {"academic_year_no", "teacher_no"} & set(self.filterable_columns)
        plain = params.model_copy(update={key: None for key in text_fields})
        conditions = super()._filter_conditions(plain)
        for key in text_fields:
            value = getattr(params, key, None)
            if value:
                conditions.append(getattr(self.table_model, key).ilike(f"%{value}%"))
        return conditions

    async def detail(self, session, item_id, current_user):
        if self.table_model is EduRoom and "education:detail" not in current_user.permissions:
            # Service 已校验 education:list；详情必须使用同一查询范围。
            entity = (await session.exec(self._scoped_detail_statement(
                item_id, current_user, action="list",
            ))).one_or_none()
            return self._serialize_detail_entity(entity) if entity else None
        return await super().detail(session, item_id, current_user)

    async def enrich(self, session: AsyncSession, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        if self.table_model is EduRoom and rows:
            from .lab_room_repository import details_for_rooms
            details = await details_for_rooms(session, _uuid_set(rows, "id"))
            for row in rows:
                row["lab_details"] = details.get(UUID(str(row["id"])))
        if self.table_model is EduClassMajor and rows:
            from .base_data_repository import class_major_sizes
            sizes = await class_major_sizes(session, _uuid_set(rows, "class_id"))
            for row in rows:
                row["group_size"] = sizes.get((UUID(str(row["class_id"])), UUID(str(row["major_id"]))), 0)
        return rows


def _uuid_set(rows: list[dict[str, Any]], key: str) -> set[UUID]:
    return {UUID(str(row[key])) for row in rows if row.get(key)}


TEACHER_EMPLOYEE_TYPES = {"full_time": "regular", "part_time": "part_time"}  # 专任、兼职教师是员工；企业导师、外聘不是
TEACHER_EMPLOYMENT_FIELDS = ("department_id", "hire_date", "employment_status_code", "education_level_code", "title_level_code")


def _employee_values(payload: dict[str, Any]) -> dict[str, Any]:
    """教师表单中的人事字段 → hr_employee 字段（职称系列固定为教师）。"""
    values = {
        "hire_date": payload.get("hire_date"),
        "employment_status_code": payload.get("employment_status_code"),
        "highest_education_code": payload.get("education_level_code"),
        "title_level_code": payload.get("title_level_code"),
    }
    if payload.get("title_level_code"):
        values["title_series_code"] = "teacher"
    return {key: value for key, value in values.items() if value is not None}


class TeacherCourseRepository(EduCrudRepository):
    def _search_expressions(self, params):
        if not params.keyword:
            return []
        term = f"%{params.keyword}%"
        teachers = select(EduTeacher.id).join(MdPerson, MdPerson.party_id == EduTeacher.party_id).where(
            MdPerson.full_name.ilike(term), MdPerson.deleted_at.is_(None), EduTeacher.deleted_at.is_(None))
        courses = select(EduCourse.id).where(EduCourse.course_name.ilike(term), EduCourse.deleted_at.is_(None))
        return [EduTeacherCourse.teacher_id.in_(teachers), EduTeacherCourse.course_id.in_(courses)]


class TeacherRepository(EduCrudRepository):
    async def fill_missing_employment(self, session, teacher: EduTeacher, *, department_id: UUID,
                                      hire_date: date, current_user) -> None:
        """维护入口：仅补既有在任专任/兼职教师的缺失雇佣，调用者持有同租户事务。"""
        if (teacher.deleted_at is not None or not teacher.is_active
                or teacher.teacher_type_code not in TEACHER_EMPLOYEE_TYPES):
            raise AppException("仅可补齐在任专任/兼职教师的人事资料", status_code=409)
        if teacher.employee_id is not None:
            raise AppException("教师已有员工关联，不能通过缺项补齐覆盖", status_code=409)
        department = await session.get(SysDepartment, department_id)
        if (department is None or department.deleted_at is not None or not department.is_active
                or department.org_id != teacher.org_id):
            raise AppException("补齐任职必须选择教师所在组织的有效部门", status_code=422)
        if type(hire_date) is not date:
            raise AppException("请明确入职和主岗生效日期", status_code=422)
        await self._sync_employee(session, teacher, {
            "department_id": department_id, "hire_date": hire_date,
            "employment_status_code": "active",
        }, current_user)
        teacher.updated_at = utc_now()
        teacher.updated_by = current_user.user_id
        session.add(teacher)

    """教师（L3）：人事字段存放在员工 hr_employee 与主岗任职 hr_position_assignment，教师表只保留教育专有字段。"""

    def _search_expressions(self, params):
        expressions = super()._search_expressions(params)
        if params.keyword:
            names = select(MdPerson.party_id).where(MdPerson.full_name.ilike(f"%{params.keyword}%"))
            expressions.append(EduTeacher.party_id.in_(names))
        return expressions

    def _filter_conditions(self, params):
        from app.modules.hr.models import HrEmployee, HrPositionAssignment

        conditions = super()._filter_conditions(params)
        extra = params.model_dump(exclude_none=True) if isinstance(params, BaseModel) else {}
        if extra.get("department_id"):
            conditions.append(EduTeacher.employee_id.in_(select(HrPositionAssignment.employee_id).where(
                HrPositionAssignment.department_id == UUID(str(extra["department_id"])),
                HrPositionAssignment.is_primary.is_(True), HrPositionAssignment.valid_to.is_(None),
            )))
        for name, column in (("title_level_code", HrEmployee.title_level_code),
                             ("education_level_code", HrEmployee.highest_education_code)):
            if extra.get(name):
                conditions.append(EduTeacher.employee_id.in_(select(HrEmployee.id).where(
                    column == extra[name], HrEmployee.deleted_at.is_(None))))
        if extra.get("employment_status_code"):
            conditions.append(EduTeacher.employee_id.in_(
                select(HrEmployee.id).where(HrEmployee.employment_status_code == extra["employment_status_code"], HrEmployee.deleted_at.is_(None))
            ))
        return conditions

    async def enrich(self, session, rows):
        from app.modules.hr.models import HrEmployee
        from app.modules.hr.service import primary_assignments

        persons = await persons_by_party(session, _uuid_set(rows, "party_id"))
        employee_ids = _uuid_set(rows, "employee_id")
        employees = {row.id: row for row in (await session.exec(select(HrEmployee).where(HrEmployee.id.in_(employee_ids)))).all()} if employee_ids else {}
        assignments = await primary_assignments(session, employee_ids)
        from app.modules.user_profile.person_login_service import account_briefs
        users = {person.user_id for person in persons.values() if person.user_id}
        accounts = await account_briefs(session, users)
        for row in rows:
            person = persons.get(UUID(str(row["party_id"])))
            if person is not None:
                row.update(
                    full_name=person.full_name,
                    gender_code=person.gender_code,
                    birth_date=person.birth_date.isoformat() if person.birth_date else None,
                    user_id=str(person.user_id) if person.user_id else None,
                )
            row.update(accounts.get(person.user_id, {}) if person and person.user_id else {"account_status": "unlinked", "login_mobile_masked": None})
            employee = employees.get(UUID(str(row["employee_id"]))) if row.get("employee_id") else None
            assignment = assignments.get(employee.id) if employee is not None else None
            row.update(
                department_id=str(assignment.department_id) if assignment is not None else None,
                hire_date=employee.hire_date.isoformat() if employee is not None and employee.hire_date else None,
                employment_status_code=employee.employment_status_code if employee is not None else None,
                education_level_code=employee.highest_education_code if employee is not None else None,
                title_level_code=employee.title_level_code if employee is not None else None,
            )
        return rows

    async def _sync_employee(self, session, teacher: EduTeacher, payload: dict[str, Any], current_user) -> None:
        """专任、兼职教师：建立或更新员工与主岗任职；企业导师、外聘教师不建员工。"""
        from app.modules.hr.models import HrEmployee
        from app.modules.hr.service import current_employee, hire, update_employee

        employee_type = TEACHER_EMPLOYEE_TYPES.get(teacher.teacher_type_code)
        if employee_type is None:
            if teacher.employee_id is not None:
                raise AppException("该教师已关联员工，不能改为企业导师或外聘教师", status_code=409)
            return
        values = _employee_values(payload)
        department = payload["department_id"] if "department_id" in payload else ...
        employee = await session.get(HrEmployee, teacher.employee_id) if teacher.employee_id else None
        if employee is None:
            employee = await current_employee(session, teacher.party_id, teacher.org_id)
        if employee is None:
            employee = await hire(
                session, org_id=teacher.org_id, party_id=teacher.party_id,
                values={**values, "employee_no": teacher.teacher_no, "employee_type_code": employee_type},
                department_id=None if department is ... else department, actor_id=current_user.user_id,
            )
            teacher.employee_id = employee.id
        else:
            teacher.employee_id = employee.id
            await update_employee(session, employee, values, actor_id=current_user.user_id, department_id=department)
        teacher.is_active = employee.employment_status_code not in ("resigned", "retired") and teacher.is_active
        session.add(teacher)

    async def create(self, session, payload, current_user):
        person = await ensure_person(
            session,
            full_name=payload["full_name"],
            gender_code=payload.get("gender_code"),
            birth_date=payload.get("birth_date"),
            user_id=payload.get("user_id"),
            actor_id=current_user.user_id,
        )
        await update_person(session, person.party_id,
            {key: payload[key] for key in ("full_name", "gender_code", "birth_date") if payload.get(key) is not None},
            current_user.user_id)
        created = await super().create(session, {**payload, "party_id": person.party_id}, current_user)
        teacher = await session.get(EduTeacher, UUID(str(created["id"] if isinstance(created, dict) else created.id)))
        if teacher is not None:
            await self._sync_employee(session, teacher, payload, current_user)
            await session.flush()
            return self._parse_entity(teacher)
        return created

    async def update(self, session, item_id, payload, current_user):
        entity = await session.get(EduTeacher, UUID(str(item_id)))
        if entity is not None:
            await update_person(session, entity.party_id, payload, current_user.user_id, replace_user_link=False)
        updated = await super().update(session, item_id, payload, current_user)
        entity = await session.get(EduTeacher, UUID(str(item_id)))
        if entity is not None and any(key in payload for key in (*TEACHER_EMPLOYMENT_FIELDS, "teacher_type_code")):
            await self._sync_employee(session, entity, payload, current_user)
            await session.flush()
            return self._parse_entity(entity)
        return updated


async def deactivate_teacher_on_leave(session, employee) -> None:
    """人事离职处理：对应教师不再在任（hr-employee-design.md §6）。"""
    for teacher in (await session.exec(select(EduTeacher).where(EduTeacher.employee_id == employee.id, EduTeacher.is_active.is_(True)))).all():
        teacher.is_active = False
        session.add(teacher)


class GuardianRepository(EduCrudRepository):
    def _search_expressions(self, params):
        if not params.keyword:
            return []
        names = select(MdPerson.party_id).where(MdPerson.full_name.ilike(f"%{params.keyword}%"))
        return [EduGuardian.party_id.in_(names), cast(EduGuardian.work_unit, Text).ilike(f"%{params.keyword}%")]

    async def enrich(self, session, rows):
        party_ids = _uuid_set(rows, "party_id")
        persons = await persons_by_party(session, party_ids)
        mobiles = await primary_mobiles(session, party_ids)
        for row in rows:
            party_id = UUID(str(row["party_id"]))
            person = persons.get(party_id)
            if person is not None:
                row.update(
                    full_name=person.full_name,
                    gender_code=person.gender_code,
                    user_id=str(person.user_id) if person.user_id else None,
                )
            row["mobile"] = mobiles.get(party_id)
        return rows

    async def associated_students(self, session, guardian_id, current_user):
        guardian = (await session.exec(self._scoped_detail_statement(guardian_id, current_user, action="list"))).one_or_none()
        if guardian is None:
            raise AppException("监护人不存在或无权访问", status_code=404)
        pairs = (await session.exec(
            select(EduStudentGuardian, EduStudent, MdPerson)
            .join(EduStudent, (EduStudent.party_id == EduStudentGuardian.student_party_id)
                  & (EduStudent.org_id == EduStudentGuardian.org_id))
            .join(MdPerson, MdPerson.party_id == EduStudent.party_id)
            .where(EduStudentGuardian.guardian_id == guardian.id,
                   open_condition(EduStudentGuardian), MdPerson.deleted_at.is_(None),
                   *scoped_conditions(EduStudent, current_user, "student_guardian:list"))
            .order_by(MdPerson.full_name, EduStudent.id)
        )).all()
        return [{**link.model_dump(mode="json"), "student_id": str(student.id),
                 "student_name": person.full_name, "student_no": student.student_no}
                for link, student, person in pairs]

    async def enrich_associated_students(self, session, rows, current_user):
        """一批查询当前页监护人的有效学生关联，仅返回用户可见的学生姓名。"""
        if not rows:
            return rows
        ids = _uuid_set(rows, "id")
        statement = (
            select(EduStudentGuardian.guardian_id, EduStudent.id, MdPerson.full_name)
            .join(EduGuardian, EduGuardian.id == EduStudentGuardian.guardian_id)
            .join(EduStudent, (EduStudent.party_id == EduStudentGuardian.student_party_id)
                  & (EduStudent.org_id == EduStudentGuardian.org_id))
            .join(MdPerson, MdPerson.party_id == EduStudent.party_id)
            .where(
                EduStudentGuardian.guardian_id.in_(ids), open_condition(EduStudentGuardian),
                EduGuardian.deleted_at.is_(None),
                MdPerson.deleted_at.is_(None), *scoped_conditions(EduStudent, current_user, "guardian:list"),
            )
            .distinct().order_by(EduStudentGuardian.guardian_id, MdPerson.full_name, EduStudent.id)
        )
        names = defaultdict(list)
        for guardian_id, student_id, full_name in (await session.exec(statement)).all():
            names[guardian_id].append(full_name)
        for row in rows:
            row["associated_student_names"] = names.get(UUID(str(row["id"])), [])
        return rows

    async def _open_account(self, session, person, org_id, payload, current_user, *, required: bool):
        """新建必须开通登录；修改时只要还没有账号且能确定手机号，也补开。"""
        from app.modules.user_profile.provisioning import ensure_login_for_person, guardian_login_mobile

        raw = payload.get("mobile") if required or "mobile" in payload else None
        if not raw and not required and person.user_id is None:
            raw = (await primary_mobiles(session, [person.party_id])).get(person.party_id)
        if not raw:
            if required:
                raise AppException("请填写手机号，用于开通家长登录账号")
            return None
        mobile = guardian_login_mobile(raw)
        if required or "mobile" in payload:
            await set_mobile(session, person.party_id, mobile, current_user.user_id)
        _user, status = await ensure_login_for_person(
            session,
            person,
            tenant_id=current_user.tenant_id,
            org_id=org_id,
            mobile=mobile,
            full_name=payload.get("full_name") or person.full_name,
            role_nos=["parent"],
            created_by=current_user.user_id,
        )
        if status == "created":
            return "已开通家长账号。请由管理员为新账号设置并交付临时密码，使用手机号登录。"
        if status == "linked":
            return "该手机号已有登录账号，已挂到这位监护人，原密码不变。"
        return None

    async def create(self, session, payload, current_user):
        person = await ensure_person(
            session,
            full_name=payload["full_name"],
            gender_code=payload.get("gender_code"),
            user_id=payload.get("user_id"),
            actor_id=current_user.user_id,
        )
        notice = await self._open_account(session, person, payload["org_id"], payload, current_user, required=True)
        created = await super().create(session, {**payload, "party_id": person.party_id}, current_user)
        if notice:
            created = created.model_copy(update={"account_created": True, "account_notice": notice})
        return created

    async def update(self, session, item_id, payload, current_user):
        entity = await session.get(EduGuardian, UUID(str(item_id)))
        notice = None
        if entity is not None:
            await update_person(session, entity.party_id, payload, current_user.user_id)
            person = await session.get(MdPerson, entity.party_id)
            if person is not None:
                notice = await self._open_account(session, person, entity.org_id, payload, current_user, required=False)
        updated = await super().update(session, item_id, payload, current_user)
        if updated is not None and (notice or "mobile" in payload):
            await session.commit()
        if notice and updated is not None:
            updated = updated.model_copy(update={"account_created": True, "account_notice": notice})
        return updated


class StudentRepository(EduCrudRepository):
    """学生 = 人员 + 在校身份；保存时同时维护当前学籍与当前班级。"""

    @staticmethod
    async def _save_identity(session, student, identity_no, user):
        if identity_no is None:
            return
        from app.modules.masterdata.identity import save_id_card
        from .student_permissions import can_manage_student_identity

        if not can_manage_student_identity(user, student.org_id):
            raise AppException("没有该学校或校区的身份证维护权限", 403)
        await save_id_card(session, student.party_id, identity_no, user.user_id)

    def _search_expressions(self, params):
        expressions = super()._search_expressions(params)
        if params.keyword:
            names = select(MdPerson.party_id).where(MdPerson.full_name.ilike(f"%{params.keyword}%"))
            expressions.append(EduStudent.party_id.in_(names))
        return expressions

    def _filter_conditions(self, params):
        conditions = super()._filter_conditions(params)
        extra = params.model_dump(exclude_none=True) if isinstance(params, BaseModel) else {}
        if extra.get("has_current_class"):
            conditions.append(EduStudent.id.in_(select(EduClassMember.student_id).where(open_condition(EduClassMember))))
        if extra.get("class_id"):
            conditions.append(
                EduStudent.id.in_(
                    select(EduClassMember.student_id).where(
                        EduClassMember.class_id == UUID(str(extra["class_id"])), open_condition(EduClassMember)
                    )
                )
            )
        if extra.get("major_id"):
            conditions.append(EduStudent.id.in_(select(EduRegistration.student_id).where(
                EduRegistration.major_id == UUID(str(extra["major_id"])), EduRegistration.deleted_at.is_(None),
                open_condition(EduRegistration))))
        if extra.get("registration_status_code"):
            conditions.append(EduStudent.id.in_(select(EduRegistration.student_id).where(
                EduRegistration.status_code == extra["registration_status_code"], EduRegistration.deleted_at.is_(None),
                *([] if extra["registration_status_code"] in {"graduated", "withdrawn", "transferred_out"} else [not_ended_condition(EduRegistration)]),
            )))
        return conditions

    async def enrich(self, session, rows):
        from .student_repository import enrich_student_foundation
        await enrich_student_foundation(session, rows)
        persons = await persons_by_party(session, _uuid_set(rows, "party_id"))
        student_ids = _uuid_set(rows, "id")
        members: dict[UUID, tuple[EduClassMember, EduClass]] = {}
        registrations: dict[UUID, EduRegistration] = {}
        majors: dict[UUID, str] = {}
        head_names: dict[UUID, str] = {}
        if student_ids:
            for member, klass in (
                await session.exec(
                    select(EduClassMember, EduClass)
                    .join(EduClass, EduClass.id == EduClassMember.class_id)
                    .where(EduClassMember.student_id.in_(student_ids), open_condition(EduClassMember))
                    .order_by(EduClassMember.valid_from)
                )
            ).all():
                members[member.student_id] = (member, klass)
            class_ids = {klass.id for _, klass in members.values()}
            if class_ids:
                heads = (
                    await session.exec(
                        select(EduClassHeadTeacher, EduTeacher)
                        .join(EduTeacher, EduTeacher.id == EduClassHeadTeacher.teacher_id)
                        .where(
                            EduClassHeadTeacher.class_id.in_(class_ids),
                            open_condition(EduClassHeadTeacher),
                            EduTeacher.deleted_at.is_(None),
                        )
                    )
                ).all()
                head_persons = await persons_by_party(session, {teacher.party_id for _, teacher in heads})
                for link, teacher in heads:
                    person = head_persons.get(teacher.party_id)
                    if person is not None:
                        head_names[link.class_id] = person.full_name
            for registration in (
                await session.exec(
                    select(EduRegistration)
                    .where(
                        EduRegistration.student_id.in_(student_ids),
                        open_condition(EduRegistration),
                        EduRegistration.deleted_at.is_(None),
                    )
                    .order_by(EduRegistration.valid_from, EduRegistration.created_at, EduRegistration.id)
                )
            ).all():
                registrations[registration.student_id] = registration
            major_ids = {row.major_id for row in registrations.values() if row.major_id}
            if major_ids:
                majors = {
                    row.id: row.major_name
                    for row in (await session.exec(select(EduMajor).where(EduMajor.id.in_(major_ids)))).all()
                }
        for row in rows:
            person = persons.get(UUID(str(row["party_id"])))
            if person is not None:
                row.update(
                    full_name=person.full_name,
                    gender_code=person.gender_code,
                    birth_date=person.birth_date.isoformat() if person.birth_date else None,
                    ethnicity_code=person.ethnicity_code,
                    native_place=person.native_place,
                    user_id=str(person.user_id) if person.user_id else None,
                )
            student_id = UUID(str(row["id"]))
            if student_id in members:
                member, klass = members[student_id]
                row.update(
                    class_id=str(klass.id),
                    class_name=klass.class_name,
                    grade_level=klass.grade_level,
                    head_teacher_name=head_names.get(klass.id),
                )
            registration = registrations.get(student_id)
            if registration is not None:
                row.update(
                    registration_id=str(registration.id),
                    registration_no=registration.registration_no,
                    cohort=registration.cohort,
                    major_id=str(registration.major_id) if registration.major_id else None,
                    major_name=majors.get(registration.major_id),
                    study_years=registration.study_years,
                    registration_status_code=registration.status_code,
                )
        return rows

    async def _sync_links(self, session, student: EduStudent, payload: dict[str, Any], current_user, *, is_create: bool):
        from .student_repository import has_current_class, sync_student_foundation
        await sync_student_foundation(session, student, payload, current_user)
        actor = current_user.user_id
        today = date.today()
        if "class_id" in payload and (is_create or not await has_current_class(
            session, student, payload.get("class_id"), today,
        )):
            await sync_validity_link(
                session,
                EduClassMember,
                owner={"student_id": student.id},
                value_column="class_id",
                new_value=payload.get("class_id"),
                org_id=student.org_id,
                actor_id=actor,
                start=student.admission_date if is_create and student.admission_date and student.admission_date <= today else today,
                extra={"member_role_code": "student"},
                current_user=current_user, permission="student:create" if is_create else "student:update",
                authorized_member=student,
            )
        await apply_student_major(session, student, payload)
        registration_keys = {"registration_no", "cohort", "major_id", "study_years", "registration_status_code"}
        if not registration_keys.intersection(payload) and not is_create:
            return
        current = (
            await session.exec(
                select(EduRegistration)
                .where(
                    EduRegistration.student_id == student.id,
                    EduRegistration.deleted_at.is_(None),
                    not_ended_condition(EduRegistration),
                )
                .order_by(EduRegistration.valid_from.desc())
            )
        ).first()
        values = {
            "registration_no": payload.get("registration_no"),
            "cohort": payload.get("cohort"),
            "major_id": payload.get("major_id"),
            "study_years": payload.get("study_years"),
            "status_code": payload.get("registration_status_code"),
        }
        values = {key: value for key, value in values.items() if value is not None or key in payload}
        if current is None:
            cohort = values.get("cohort") or (student.admission_date.year if student.admission_date else today.year)
            session.add(
                EduRegistration(
                    org_id=student.org_id,
                    student_id=student.id,
                    registration_no=values.get("registration_no"),
                    cohort=cohort,
                    major_id=values.get("major_id"),
                    study_years=values.get("study_years"),
                    status_code=values.get("status_code") or "enrolled",
                    valid_from=student.admission_date or today,
                    created_by=actor,
                    updated_by=actor,
                )
            )
        else:
            for key, value in values.items():
                if key in {"cohort", "status_code"} and value is None:
                    continue
                setattr(current, key, value)
            current.updated_by = actor
            current.updated_at = utc_now()
            session.add(current)
        await session.flush()

    async def create(self, session, payload, current_user):
        from .relationship_governance_repository import lock_relationships
        await lock_relationships(session)
        person = await ensure_person(
            session,
            full_name=payload["full_name"],
            gender_code=payload.get("gender_code"),
            birth_date=payload.get("birth_date"),
            ethnicity_code=payload.get("ethnicity_code"),
            native_place=payload.get("native_place"),
            user_id=payload.get("user_id"),
            actor_id=current_user.user_id,
        )
        data = await self._normalize_payload_for_scope(
            session, {**payload, "party_id": person.party_id}, current_user, is_create=True
        )
        self._stamp_create(data, current_user)
        student = EduStudent(**data)
        session.add(student)
        await session.flush()
        await self._save_identity(session, student, payload.pop("identity_no", None), current_user)
        await self._sync_links(session, student, payload, current_user, is_create=True)
        registration_status = payload.get("registration_status_code") or student.status_code
        if (registration_status not in {"graduated", "left"}
                and payload.get("is_account_creation_enabled", True) and payload.get("mobile")):
            from .student_account import provision_student_account
            await provision_student_account(
                session, person=person, mobile=payload.get("mobile"), display_name=payload["full_name"],
                org_id=student.org_id, current_user=current_user,
            )
        await session.commit()
        await session.refresh(student)
        return self._parse_entity(student)

    async def update(self, session, item_id, payload, current_user):
        from .relationship_governance_repository import lock_relationships
        await lock_relationships(session)
        entity = (
            await session.exec(self._scoped_detail_statement(item_id, current_user, for_update=True, action="update"))
        ).one_or_none()
        if entity is None:
            return None
        await self._save_identity(session, entity, payload.pop("identity_no", None), current_user)
        if entity.status_code == "left":
            if payload.get("status_code", entity.status_code) != entity.status_code or payload.get("is_active", False):
                raise AppException("已离校学生不能通过基础资料恢复在籍", status_code=409)
            payload = {key: value for key, value in payload.items() if key not in {"class_id", "registration_no", "cohort", "major_id", "study_years", "registration_status_code"}}
        await update_person(session, entity.party_id, payload, current_user.user_id)
        data = await self._normalize_payload_for_scope(session, payload, current_user, is_create=False, entity=entity)
        self._stamp_update(data, current_user)
        for key, value in data.items():
            setattr(entity, key, value)
        session.add(entity)
        await session.flush()
        await self._sync_links(session, entity, payload, current_user, is_create=False)
        await session.commit()
        await session.refresh(entity)
        return self._parse_entity(entity)


    async def delete(self, session, item_id, current_user):
        from .relationship_governance_repository import lock_relationships, close_relationships
        await lock_relationships(session)
        row = (await session.exec(self._scoped_detail_statement(str(item_id), current_user,
            action="delete", for_update=True))).one_or_none()
        if row is None:
            return False
        await close_relationships(session, EduClassMember, {"student_id": row.id}, current_user.user_id)
        row.deleted_at, row.deleted_by = utc_now(), current_user.user_id
        row.updated_at, row.updated_by = utc_now(), current_user.user_id
        session.add(row)
        await session.commit()
        return True


class ClassRepository(EduCrudRepository):
    async def enrich(self, session, rows):
        class_ids = _uuid_set(rows, "id")
        if not class_ids:
            return rows
        from .base_data_repository import class_major_names
        majors_by_class = await class_major_names(session, class_ids)
        heads = (
            await session.exec(
                select(EduClassHeadTeacher, EduTeacher)
                .join(EduTeacher, EduTeacher.id == EduClassHeadTeacher.teacher_id)
                .where(EduClassHeadTeacher.class_id.in_(class_ids), open_condition(EduClassHeadTeacher))
            )
        ).all()
        persons = await persons_by_party(session, {teacher.party_id for _, teacher in heads})
        head_by_class = {
            link.class_id: (teacher.id, persons.get(teacher.party_id).full_name if persons.get(teacher.party_id) else None, link.category_code)
            for link, teacher in heads
        }
        counts = dict(
            (
                await session.exec(
                    select(EduClassMember.class_id, func.count())
                    .where(EduClassMember.class_id.in_(class_ids), open_condition(EduClassMember))
                    .group_by(EduClassMember.class_id)
                )
            ).all()
        )
        org_ids = {UUID(str(row["org_id"])) for row in rows if row.get("org_id")}
        orgs = list((await session.exec(select(SysOrg).where(SysOrg.id.in_(org_ids)))).all()) if org_ids else []
        parent_ids = {org.parent_id for org in orgs if org.parent_id and org.org_type_code == "campus"}
        parents = {
            org.id: org
            for org in (await session.exec(select(SysOrg).where(SysOrg.id.in_(parent_ids)))).all()
        } if parent_ids else {}
        org_labels: dict[UUID, str] = {}
        for org in orgs:
            parent = parents.get(org.parent_id) if org.parent_id else None
            org_labels[org.id] = f"{parent.org_name} / {org.org_name}" if parent is not None else org.org_name
        for row in rows:
            class_id = UUID(str(row["id"]))
            head = head_by_class.get(class_id)
            row["head_teacher_id"] = str(head[0]) if head else None
            row["head_teacher_name"] = head[1] if head else None
            row["head_teacher_category_code"] = head[2] if head else "unassigned"
            row["major_names"] = majors_by_class.get(class_id, "")
            row["student_count"] = int(counts.get(class_id, 0))
            row["org_name"] = org_labels.get(UUID(str(row["org_id"]))) if row.get("org_id") else None
        return rows

    async def _sync_head(self, session, class_id: UUID, org_id: UUID, payload, current_user) -> None:
        if "head_teacher_id" in payload or "head_teacher_category_code" in payload:
            teacher_id = payload.get("head_teacher_id")
            if "head_teacher_id" not in payload:
                heads = (await session.exec(select(EduClassHeadTeacher).where(
                    EduClassHeadTeacher.class_id == class_id, open_condition(EduClassHeadTeacher)))).all()
                if len(heads) > 1:
                    raise AppException("当前有多位班主任，请在任职明细中分别设置类别", status_code=409)
                teacher_id = heads[0].teacher_id if heads else None
            category = payload.get("head_teacher_category_code")
            if category is None and "head_teacher_category_code" in payload:
                raise AppException("请选择有效的班主任类别", status_code=422)
            if not teacher_id and category not in (None, "unassigned"):
                raise AppException("请先选择班主任，再设置班主任类别", status_code=422)
            await sync_validity_link(
                session,
                EduClassHeadTeacher,
                owner={"class_id": class_id},
                value_column="teacher_id",
                new_value=teacher_id,
                extra={"category_code": category} if category is not None else None,
                org_id=org_id,
                actor_id=current_user.user_id,
                current_user=current_user, permission="education:create" if payload.get("_new_class") else "education:update",
            )

    async def create(self, session, payload, current_user):
        from .relationship_governance_repository import lock_relationships, create_pending
        await lock_relationships(session)
        row = await create_pending(self, session, payload, current_user)
        await self._sync_head(session, row.id, row.org_id, {**payload, "_new_class": True}, current_user)
        if payload.get("create_knowledge_base") and row.is_active:
            if "knowledge" not in current_user.enabled_plugin_keys:
                raise AppException("当前租户未启用知识库，请取消勾选“启用知识库”", status_code=409)
            from app.modules.knowledge.service import ensure_default_owner_base_in_session
            await ensure_default_owner_base_in_session(session, "education.class", row.id, row.org_id,
                f"班级·{row.class_name}"[:128], current_user,
                is_review_exempt=payload.get("is_knowledge_review_exempt", True), reuse_by_name=True)
        await session.commit()
        await session.refresh(row)
        return self._parse_entity(row)

    async def update(self, session, item_id, payload, current_user):
        from .relationship_governance_repository import (
            lock_relationships, update_pending, class_has_members, class_has_heads)
        await lock_relationships(session)
        old = (await session.exec(self._scoped_detail_statement(str(item_id), current_user,
            action="update", for_update=True))).one_or_none()
        if old is None:
            return None
        if payload.get("org_id", old.org_id) != old.org_id and "knowledge" in current_user.enabled_plugin_keys:
            from app.modules.knowledge.service import require_owner_org_in_session
            await require_owner_org_in_session(session, "education.class", old.id, payload["org_id"])
        identity_change = (payload.get("org_id", old.org_id) != old.org_id or
                           payload.get("class_type_code", old.class_type_code) != old.class_type_code)
        if identity_change and (
            await class_has_members(session, old.id, include_history=True) or await class_has_heads(session, old.id)):
            raise AppException("班级已有成员或任职历史，不能直接迁移组织或改变班级类型", status_code=409)
        row = await update_pending(self, session, item_id, payload, current_user)
        await self._sync_head(session, row.id, row.org_id, payload, current_user)
        if payload.get("create_knowledge_base"):
            if "knowledge" not in current_user.enabled_plugin_keys:
                raise AppException("当前租户未启用知识库，请取消勾选创建班级知识库", status_code=409)
            from app.modules.knowledge.service import ensure_default_owner_base_in_session
            # 优先沿用当前绑定，解绑后仍可按班级库名称重新关联。
            await ensure_default_owner_base_in_session(session, "education.class", row.id, row.org_id,
                f"班级·{row.class_name}"[:128], current_user,
                is_review_exempt=payload.get("is_knowledge_review_exempt", True), reuse_by_name=True)
        elif "knowledge_base_id" in payload:
            if "knowledge" not in current_user.enabled_plugin_keys:
                raise AppException("当前租户未启用知识库", status_code=409)
            from app.modules.knowledge.service import set_owner_base_in_session
            await set_owner_base_in_session(session, "education.class", row.id, row.org_id,
                payload["knowledge_base_id"], current_user,
                is_review_exempt=payload.get("is_knowledge_review_exempt"))
        await session.commit()
        await session.refresh(row)
        return self._parse_entity(row)

    async def delete(self, session, item_id, current_user):
        from .relationship_governance_repository import lock_relationships, class_has_members, close_relationships
        await lock_relationships(session)
        row = (await session.exec(self._scoped_detail_statement(str(item_id), current_user,
            action="delete", for_update=True))).one_or_none()
        if row is None:
            return False
        if await class_has_members(session, row.id):
            raise AppException("班级仍有当前或未来成员，请先办理转班或结束关系", status_code=409)
        await close_relationships(session, EduClassHeadTeacher, {"class_id": row.id}, current_user.user_id)
        if "knowledge" in current_user.enabled_plugin_keys:
            from app.modules.knowledge.service import release_owner_base_in_session
            await release_owner_base_in_session(session, "education.class", row.id, current_user)
        row.deleted_at, row.deleted_by = utc_now(), current_user.user_id
        row.updated_at, row.updated_by = utc_now(), current_user.user_id
        session.add(row)
        await session.commit()
        return True


class GovernedClassRelationshipRepository(EduCrudRepository):
    """独立成员/班主任明细与日常表单共用保护。"""

    async def create(self, session, payload, current_user):
        from .relationship_governance_repository import (
            lock_relationships, validate_references, require_no_overlap, protect_history, create_pending)
        await lock_relationships(session)
        data = dict(payload)
        await validate_references(session, self.table_model, data, current_user, self._permission_code("create"))
        protect_history(self.table_model, data)
        await require_no_overlap(session, self.table_model, data)
        row = await create_pending(self, session, data, current_user)
        await session.commit()
        await session.refresh(row)
        return self._parse_entity(row)

    async def update(self, session, item_id, payload, current_user):
        from .relationship_governance_repository import (
            lock_relationships, validate_references, require_no_overlap, protect_history, update_pending)
        await lock_relationships(session)
        old = (await session.exec(self._scoped_detail_statement(str(item_id), current_user,
            action="update", for_update=True))).one_or_none()
        if old is None:
            return None
        data = {**old.model_dump(), **payload}
        identity = ["class_id", "valid_from"] + (
            ["student_id", "member_role_code"] if self.table_model is EduClassMember else ["teacher_id"])
        closing = (all(data[key] == getattr(old, key) for key in identity) and
                   data.get("valid_to") is not None and
                   (old.valid_to is None or data["valid_to"] <= old.valid_to))
        await validate_references(session, self.table_model, data, current_user,
                                  self._permission_code("update"), allow_inactive=closing)
        protect_history(self.table_model, data, old)
        if closing and self.table_model is EduClassMember:
            # 缩短旧记录只会减少已有冲突，允许逐条结束遗留的重叠记录。
            if data["valid_to"] <= data["valid_from"]:
                raise AppException("结束日期必须晚于开始日期（有效期左闭右开）", status_code=422)
        else:
            await require_no_overlap(session, self.table_model, data, old.id)
        row = await update_pending(self, session, item_id, {**payload, "org_id": data["org_id"]}, current_user)
        await session.commit()
        await session.refresh(row)
        return self._parse_entity(row)

    async def delete(self, session, item_id, current_user):
        from .relationship_governance_repository import lock_relationships, protect_history
        await lock_relationships(session)
        row = (await session.exec(self._scoped_detail_statement(str(item_id), current_user,
            action="delete", for_update=True))).one_or_none()
        if row is None:
            return False
        protect_history(self.table_model, row.model_dump(), row, deleting=True)
        await session.delete(row)
        await session.commit()
        return True


async def offering_teachers(session: AsyncSession, offering_ids, today: date | None = None) -> dict[UUID, dict[str, UUID]]:
    """开课计划当前（未结束）的主讲、协助教师。"""
    ids = {value for value in offering_ids if value}
    if not ids:
        return {}
    rows = (
        await session.exec(
            select(EduOfferingTeacher)
            .where(EduOfferingTeacher.offering_id.in_(ids), not_ended_condition(EduOfferingTeacher, today))
            .order_by(EduOfferingTeacher.valid_from)
        )
    ).all()
    result: dict[UUID, dict[str, UUID]] = defaultdict(dict)
    for row in rows:
        result[row.offering_id][row.teacher_role_code] = row.teacher_id
    return dict(result)


def _matching_teachers(keyword: str, org_column):
    """仅匹配当前记录所属组织内未删除教师的编号、人员姓名。"""
    return select(EduTeacher.id).outerjoin(MdPerson, MdPerson.party_id == EduTeacher.party_id).where(
        EduTeacher.org_id == org_column,
        EduTeacher.deleted_at.is_(None),
        or_(EduTeacher.teacher_no.ilike(keyword),
            (MdPerson.deleted_at.is_(None) & MdPerson.full_name.ilike(keyword))),
    )


class TeacherScheduleProfileRepository(EduCrudRepository):
    def _search_expressions(self, params):
        keyword = (params.keyword or "").strip()
        if not keyword:
            return []
        return [EduTeacherScheduleProfile.teacher_id.in_(
            _matching_teachers(f"%{keyword}%", EduTeacherScheduleProfile.org_id))]


class CourseOfferingRepository(EduCrudRepository):
    def _filter_conditions(self, params):
        # 主讲教师保存在任课关系表；其余条件仍走通用范围和分页查询。
        conditions = super()._filter_conditions(params.model_copy(update={"lead_teacher_id": None}))
        teacher_id = getattr(params, "lead_teacher_id", None)
        if teacher_id is not None:
            appointments = select(EduOfferingTeacher.offering_id).where(
                EduOfferingTeacher.org_id == EduCourseOffering.org_id,
                EduOfferingTeacher.teacher_id == teacher_id,
                EduOfferingTeacher.teacher_role_code == "lead",
                not_ended_condition(EduOfferingTeacher),
            )
            conditions.append(EduCourseOffering.id.in_(appointments))
        return conditions

    def _search_expressions(self, params):
        keyword = (params.keyword or "").strip()
        if not keyword:
            return []
        expressions = super()._search_expressions(params.model_copy(update={"keyword": keyword}))
        word = f"%{keyword}%"
        classes = select(EduClass.id).where(
            EduClass.org_id == EduCourseOffering.org_id, EduClass.deleted_at.is_(None),
            or_(EduClass.class_no.ilike(word), EduClass.class_name.ilike(word)))
        courses = select(EduCourse.id).where(
            EduCourse.org_id == EduCourseOffering.org_id, EduCourse.deleted_at.is_(None),
            or_(EduCourse.course_no.ilike(word), EduCourse.course_name.ilike(word)))
        teachers = select(EduOfferingTeacher.offering_id).where(
            EduOfferingTeacher.org_id == EduCourseOffering.org_id,
            not_ended_condition(EduOfferingTeacher),
            EduOfferingTeacher.teacher_id.in_(_matching_teachers(word, EduOfferingTeacher.org_id)))
        return [*expressions, EduCourseOffering.class_id.in_(classes),
                EduCourseOffering.course_id.in_(courses), EduCourseOffering.id.in_(teachers)]

    async def enrich(self, session, rows):
        teachers = await offering_teachers(session, _uuid_set(rows, "id"))
        for row in rows:
            current = teachers.get(UUID(str(row["id"])), {})
            row["lead_teacher_id"] = str(current["lead"]) if current.get("lead") else None
            row["assistant_teacher_id"] = str(current["assistant"]) if current.get("assistant") else None
        return rows

    async def _sync_teachers(self, session, item, payload, current_user) -> None:
        term = await session.get(EduTerm, item.term_id)
        today = date.today()
        start = term.start_date if term is not None and term.start_date > today else today
        changed = False
        for role, key in (("lead", "lead_teacher_id"), ("assistant", "assistant_teacher_id")):
            if key not in payload:
                continue
            changed = True
            await sync_validity_link(
                session,
                EduOfferingTeacher,
                owner={"offering_id": item.id},
                value_column="teacher_id",
                new_value=payload.get(key),
                org_id=item.org_id,
                actor_id=current_user.user_id,
                start=start,
                extra={"teacher_role_code": role},
            )
        if changed:
            await session.commit()

    async def create(self, session, payload, current_user):
        item = await super().create(session, payload, current_user)
        await self._sync_teachers(session, item, payload, current_user)
        return item

    async def update(self, session, item_id, payload, current_user):
        from .relationship_governance_repository import update_pending
        item = await update_pending(self, session, item_id, payload, current_user)
        if item is not None:
            # 任课关系是本开课计划的子记录，机构纠错时与主记录同事务保持一致。
            await session.exec(update(EduOfferingTeacher).where(
                EduOfferingTeacher.offering_id == item.id,
                EduOfferingTeacher.org_id != item.org_id,
            ).values(org_id=item.org_id, updated_by=current_user.user_id, updated_at=utc_now()))
            await self._sync_teachers(session, item, payload, current_user)
            await session.commit()
            await session.refresh(item)
            return self._parse_entity(item)
        return None


class TermRepository(EduCrudRepository):
    async def enrich(self, session, rows):
        year_ids = _uuid_set(rows, "academic_year_id")
        if year_ids:
            years = {
                row.id: row.academic_year_no
                for row in (await session.exec(select(EduAcademicYear).where(EduAcademicYear.id.in_(year_ids)))).all()
            }
            for row in rows:
                row["academic_year_no"] = years.get(UUID(str(row["academic_year_id"])))
        return rows


class StudentGuardianRepository(EduCrudRepository):
    async def delete(self, session, item_id, current_user):
        entity = (await session.exec(self._scoped_detail_statement(item_id, current_user, for_update=True, action="delete"))).one_or_none()
        if entity is None:
            return False
        entity.valid_to = date.today()
        entity.updated_at, entity.updated_by = utc_now(), current_user.user_id
        session.add(entity)
        await session.commit()
        return True


# 体检附件统一使用文件模块（file-attachment-design.md）：图片或文档，单个 20 MB，最多 3 个
PHYSICAL_EXAM_BUSINESS = "edu_stu_physical_exam"
SCENE_EXAM_ATTACHMENT = "physical_exam_attachment"
register_file_scene(SCENE_EXAM_ATTACHMENT, kinds={"image", "document"}, max_bytes=DOCUMENT_MAX_BYTES, max_count=3)


class StudentInsuranceRepository(EduCrudRepository):
    async def before_commit(self, session, entity, current_user, action):
        if action == "delete":
            from .insurance_policy_repository import has_enrollment
            if await has_enrollment(session, entity.id):
                raise AppException("该保险登记已关联保单，请保留参保历史", status_code=409)


class PhysicalExamRepository(EduCrudRepository):
    """体检记录；附件统一使用文件模块（file_attachment）。"""

    async def _attach(self, session, item, payload, current_user):
        if item is None or "attachment_ids" not in payload:
            return item
        exam_id = UUID(str(item["id"] if isinstance(item, dict) else item.id))
        exam = await session.get(EduStudentPhysicalExam, exam_id)
        await file_service.replace(session, payload["attachment_ids"] or [], user=current_user, org_id=exam.org_id,
                                   scene_code=SCENE_EXAM_ATTACHMENT, business_type_code=PHYSICAL_EXAM_BUSINESS, business_id=exam_id)
        await session.commit()
        return item

    async def enrich(self, session, rows):
        grouped = await file_service.items_for_business(session, PHYSICAL_EXAM_BUSINESS, [UUID(str(row["id"])) for row in rows])
        for row in rows:
            row["attachments"] = grouped.get(UUID(str(row["id"])), [])
        return rows

    @staticmethod
    def with_bmi(payload):
        data = dict(payload)
        height, weight = data.get("height_cm"), data.get("weight_kg")
        data["bmi"] = round(weight / (height / 100) ** 2, 2) if height and weight else None
        return data

    async def create(self, session, payload, current_user):
        item = await super().create(session, self.with_bmi(payload), current_user)
        return await self._attach(session, item, payload, current_user)

    async def update(self, session, item_id, payload, current_user):
        existing = (await session.exec(self._scoped_detail_statement(item_id, current_user, for_update=True, action="update"))).one_or_none()
        if existing is None:
            return None
        values = self.with_bmi({**existing.model_dump(), **payload})
        item = await super().update(session, item_id, {**payload, "bmi": values["bmi"]}, current_user)
        return await self._attach(session, item, payload, current_user)


# ───────── 培养方案 / 学期教学计划 / 教学任务（需求 93 / P1-2 · T-1） ─────────
class DutyRuleRepository(EduCrudRepository):
    """坐班规则：回填适用部门及审计动作人名称，仅返回已可见规则引用的用户显示名。"""

    async def enrich(self, session, rows):
        department_ids = _uuid_set(rows, "department_id")
        if department_ids:
            names = {
                row.id: row.department_name
                for row in (await session.exec(select(SysDepartment).where(SysDepartment.id.in_(department_ids)))).all()
            }
            for row in rows:
                row["department_name"] = names.get(UUID(str(row["department_id"])))
        # 审计引用展示契约：只读取这些规则引用的用户 ID、显示名；不开放用户目录或其他资料。
        updater_ids = _uuid_set(rows, "updated_by")
        updater_names = dict((await session.exec(select(SysUser.id, SysUser.display_name).where(
            SysUser.id.in_(updater_ids), SysUser.deleted_at.is_(None)
        ))).all()) if updater_ids else {}
        from app.framework.datetime_local import format_display_datetime, parse_datetime_input
        for row in rows:
            updater = row.get("updated_by")
            row["updated_by_name"] = (
                updater_names.get(UUID(str(updater))) or "用户已删除或未命名"
            ) if updater else "暂无更新人"
            row["updated_at_display"] = format_display_datetime(parse_datetime_input(row.get("updated_at")))
        return rows


# ───────── 实体规格 ─────────
@dataclass(frozen=True)
class EducationEntitySpec:
    key: str
    repository: EduCrudRepository
    create_model: type[BaseModel]
    update_model: type[BaseModel]
    label_column: str
    permission_prefix: str = "education"
    references: dict[str, Any] = field(default_factory=dict)
    identity_fields: tuple[str, ...] = ()

    @property
    def table(self):
        return self.repository.table_model


def _repo(cls=EduCrudRepository, *, table, item, writable, searchable=(), filterable=(), scope="education", order_by=None):
    return cls(
        table_model=table,
        item_model=item,
        writable_columns=["org_id", *writable, *(["can_use_in_portrait"] if hasattr(table, "can_use_in_portrait") else [])],
        searchable_columns=list(searchable),
        filterable_columns=["org_id", *filterable],
        scope_resource=scope,
        order_by=order_by,
    )


def _spec(key, repository, create_model, update_model, label, *, prefix="education", refs=None, identity=()):
    return EducationEntitySpec(
        key=key,
        repository=repository,
        create_model=create_model,
        update_model=update_model,
        label_column=label,
        permission_prefix=prefix,
        references=refs or {},
        identity_fields=tuple(identity),
    )


ENTITY_SPECS: dict[str, EducationEntitySpec] = {
    "academicYear": _spec(
        "academicYear",
        _repo(table=EduAcademicYear, item=AcademicYearItem, writable=["academic_year_no", "start_date", "end_date"],
              searchable=["academic_year_no"], filterable=["academic_year_no"], order_by=[EduAcademicYear.start_date.desc()]),
        AcademicYearCreate, AcademicYearUpdate, "academic_year_no", identity=["academic_year_no"],
    ),
    "term": _spec(
        "term",
        _repo(TermRepository, table=EduTerm, item=TermItem,
              writable=["academic_year_id", "term_name", "term_no", "start_date", "end_date", "teaching_weeks", "is_current", "is_active"],
              searchable=["term_name"], filterable=["academic_year_id", "is_active", "is_current"],
              order_by=[EduTerm.start_date.desc()]),
        TermCreate, TermUpdate, "term_name", refs={"academic_year_id": EduAcademicYear},
        identity=["academic_year_id", "term_no"],
    ),
    "timeSlot": _spec(
        "timeSlot",
        _repo(table=EduTimeSlot, item=TimeSlotItem,
              writable=["slot_name", "sort_no", "start_time", "end_time", "slot_type_code", "is_schedulable", "is_teaching",
                        "is_shown_in_timetable", "is_active"],
              searchable=["slot_name"], filterable=["is_active", "slot_type_code"],
              order_by=[EduTimeSlot.start_time.asc(), EduTimeSlot.sort_no.asc()]),
        TimeSlotCreate, TimeSlotUpdate, "slot_name", identity=["slot_name"],
    ),
    "room": _spec(
        "room",
        _repo(table=EduRoom, item=RoomItem, writable=["room_no", "room_name", "room_type_code", "capacity", "is_active"],
              searchable=["room_no", "room_name"], filterable=["room_type_code", "is_active"], order_by=[EduRoom.room_no]),
        RoomCreate, RoomUpdate, "room_name", identity=["room_no"],
    ),
    "major": _spec(
        "major",
        _repo(table=EduMajor, item=MajorItem, writable=["major_no", "major_name", "department_id", "is_active"],
              searchable=["major_no", "major_name"], filterable=["department_id", "is_active"], order_by=[EduMajor.major_no]),
        MajorCreate, MajorUpdate, "major_name", refs={"department_id": SysDepartment}, identity=["major_no"],
    ),
    "course": _spec(
        "course",
        _repo(table=EduCourse, item=CourseItem,
              writable=["course_no", "course_name", "major_id", "course_type_code", "required_room_type_code", "is_lab_required", "default_consecutive_periods", "is_active"],
              searchable=["course_no", "course_name"], filterable=["major_id", "course_type_code", "is_lab_required", "is_active"],
              order_by=[EduCourse.course_no]),
        CourseCreate, CourseUpdate, "course_name", refs={"major_id": EduMajor}, identity=["course_no"],
    ),
    "teacher": _spec(
        "teacher",
        _repo(TeacherRepository, table=EduTeacher, item=TeacherItem,
              writable=["party_id", "teacher_no", "teacher_type_code", "is_active", "is_head_teacher", "is_labor_dispatch"],
              searchable=["teacher_no"], filterable=["teacher_no", "teacher_type_code", "is_active", "is_head_teacher", "is_labor_dispatch"],
              order_by=[EduTeacher.teacher_no]),
        TeacherCreate, TeacherUpdate, "teacher_no", refs={"department_id": SysDepartment, "user_id": SysUser},
        identity=["teacher_no"],
    ),
    "teacherCourse": _spec(
        "teacherCourse",
        _repo(TeacherCourseRepository, table=EduTeacherCourse, item=TeacherCourseItem, writable=["teacher_id", "course_id", "capability_code", "is_preferred"],
              filterable=["teacher_id", "course_id", "capability_code"]),
        TeacherCourseCreate, TeacherCourseUpdate, "id", refs={"teacher_id": EduTeacher, "course_id": EduCourse},
        identity=["teacher_id", "course_id"],
    ),
    "teacherScheduleProfile": _spec(
        "teacherScheduleProfile",
        _repo(TeacherScheduleProfileRepository, table=EduTeacherScheduleProfile, item=TeacherScheduleProfileItem,
              writable=["teacher_id", "can_teach_offline", "can_teach_online", "max_online_classes", "max_weekly_periods", "is_active"],
              filterable=["teacher_id", "is_active"]),
        TeacherScheduleProfileCreate, TeacherScheduleProfileUpdate, "id", refs={"teacher_id": EduTeacher},
        identity=["teacher_id"],
    ),
    "teacherUnavailable": _spec(
        "teacherUnavailable",
        _repo(table=EduTeacherUnavailable, item=TeacherUnavailableItem,
              writable=["term_id", "teacher_id", "weekday", "time_slot_id", "reason"],
              searchable=["reason"], filterable=["term_id", "teacher_id", "weekday"]),
        TeacherUnavailableCreate, TeacherUnavailableUpdate, "id",
        refs={"term_id": EduTerm, "teacher_id": EduTeacher, "time_slot_id": EduTimeSlot},
        identity=["term_id", "teacher_id", "weekday", "time_slot_id"],
    ),
    "class": _spec(
        "class",
        _repo(ClassRepository, table=EduClass, item=ClassItem,
              writable=["class_no", "class_name", "cohort", "grade_level", "class_type_code", "default_room_id", "is_active"],
              searchable=["class_no", "class_name"], filterable=["cohort", "grade_level", "class_type_code", "is_active"],
              order_by=[EduClass.class_no]),
        ClassCreate, ClassUpdate, "class_name", refs={"default_room_id": EduRoom, "head_teacher_id": EduTeacher},
        identity=["class_no"],
    ),
    "classMajor": _spec(
        "classMajor",
        _repo(table=EduClassMajor, item=ClassMajorItem,
              writable=["class_id", "major_id", "is_primary", "group_name"],
              searchable=["group_name"], filterable=["class_id", "major_id"]),
        ClassMajorCreate, ClassMajorUpdate, "id", refs={"class_id": EduClass, "major_id": EduMajor},
        identity=["class_id", "major_id"],
    ),
    "classHeadTeacher": _spec(
        "classHeadTeacher",
        _repo(GovernedClassRelationshipRepository, table=EduClassHeadTeacher, item=ClassHeadTeacherItem, writable=["class_id", "teacher_id", "category_code", "valid_from", "valid_to"],
              filterable=["class_id", "teacher_id"], order_by=[EduClassHeadTeacher.valid_from.desc()]),
        ClassHeadTeacherCreate, ClassHeadTeacherUpdate, "id", refs={"class_id": EduClass, "teacher_id": EduTeacher},
    ),
    "classMember": _spec(
        "classMember",
        _repo(GovernedClassRelationshipRepository, table=EduClassMember, item=ClassMemberItem,
              writable=["class_id", "student_id", "member_role_code", "valid_from", "valid_to"],
              filterable=["class_id", "student_id", "member_role_code"], scope="student",
              order_by=[EduClassMember.valid_from.desc()]),
        ClassMemberCreate, ClassMemberUpdate, "id", prefix="student", refs={"class_id": EduClass, "student_id": EduStudent},
    ),
    "courseOffering": _spec(
        "courseOffering",
        _repo(CourseOfferingRepository, table=EduCourseOffering, item=CourseOfferingItem,
              writable=["offering_no", "term_id", "class_id", "course_id", "class_major_id", "target_scope_code", "weekly_periods", "expected_student_count",
                        "total_periods", "delivery_mode_code", "joint_group_no", "is_lab_required", "consecutive_periods",
                        "fixed_room_id", "priority", "status_code"],
              searchable=["offering_no", "joint_group_no"],
              filterable=["term_id", "class_id", "course_id", "fixed_room_id", "lead_teacher_id", "delivery_mode_code", "status_code"],
              order_by=[EduCourseOffering.offering_no]),
        CourseOfferingCreate, CourseOfferingUpdate, "offering_no",
        refs={"term_id": EduTerm, "class_id": EduClass, "class_major_id": EduClassMajor, "course_id": EduCourse,
              "fixed_room_id": EduRoom, "lead_teacher_id": EduTeacher, "assistant_teacher_id": EduTeacher},
        identity=["offering_no"],
    ),
    "offeringTeacher": _spec(
        "offeringTeacher",
        _repo(table=EduOfferingTeacher, item=OfferingTeacherItem,
              writable=["offering_id", "teacher_id", "teacher_role_code", "valid_from", "valid_to"],
              filterable=["offering_id", "teacher_id", "teacher_role_code"], order_by=[EduOfferingTeacher.valid_from.desc()]),
        OfferingTeacherCreate, OfferingTeacherUpdate, "id", refs={"offering_id": EduCourseOffering, "teacher_id": EduTeacher},
    ),
    "schedulingRule": _spec(
        "schedulingRule",
        _repo(table=EduSchedulingRule, item=SchedulingRuleItem,
              writable=["term_id", "rule_no", "rule_name", "rule_type_code", "weight", "description", "is_active"],
              searchable=["rule_no", "rule_name", "description"], filterable=["term_id", "rule_type_code", "is_active"],
              order_by=[EduSchedulingRule.rule_no]),
        SchedulingRuleCreate, SchedulingRuleUpdate, "rule_name", refs={"term_id": EduTerm}, identity=["term_id", "rule_no"],
    ),
    # 教师坐班主数据（需求 10 / P1-3）：坐班规则与门禁点位走通用 CRUD；
    # 打卡事件 / 日汇总 / 离岗预警是事务性与计算型数据，只走 duty_api 的专用接口。
    "dutyRule": _spec(
        "dutyRule",
        _repo(DutyRuleRepository, table=EduDutyRule, item=DutyRuleItem,
              writable=["rule_no", "rule_name", "department_id", "start_time", "end_time", "late_after_time",
                        "absent_after_time", "early_leave_before_time", "allowed_leave_minutes", "enable_late",
                        "enable_absent", "enable_temporary_leave", "enable_early_leave", "effective_from",
                        "effective_to", "is_active", "remark"],
              searchable=["rule_no", "rule_name"], filterable=["department_id", "is_active"],
              order_by=[EduDutyRule.effective_from.desc(), EduDutyRule.rule_no]),
        DutyRuleCreate, DutyRuleUpdate, "rule_name", prefix="education:duty",
        refs={"department_id": SysDepartment}, identity=["rule_no"],
    ),
    "accessPoint": _spec(
        "accessPoint",
        _repo(table=EduAccessPoint, item=AccessPointItem,
              writable=["point_no", "point_name", "point_type_code", "device_code", "area_name", "is_active", "remark"],
              searchable=["point_no", "point_name", "device_code"], filterable=["point_type_code", "is_active"],
              order_by=[EduAccessPoint.point_no]),
        AccessPointCreate, AccessPointUpdate, "point_name", prefix="education:duty",
        identity=["point_no"],
    ),
    "student": _spec(
        "student",
        _repo(StudentRepository, table=EduStudent, item=StudentItem,
              writable=["party_id", "student_no", "admission_date", "status_code", "political_status", "league_join_date", "admissions_teacher_id", "is_work_study", "is_active"],
              searchable=["student_no"], filterable=["status_code", "political_status", "admissions_teacher_id", "is_work_study", "is_active"], scope="student", order_by=[EduStudent.student_no]),
        StudentCreate, StudentUpdate, "student_no", prefix="student",
        refs={"class_id": EduClass, "major_id": EduMajor, "admissions_teacher_id": AdmTeacher}, identity=["student_no"],
    ),
    "registration": _spec(
        "registration",
        _repo(table=EduRegistration, item=RegistrationItem,
              writable=["student_id", "registration_no", "cohort", "major_id", "study_years", "status_code",
                        "valid_from", "valid_to"],
              searchable=["registration_no"], filterable=["student_id", "cohort", "major_id", "status_code"], scope="student",
              order_by=[EduRegistration.valid_from.desc()]),
        RegistrationCreate, RegistrationUpdate, "registration_no", prefix="student",
        refs={"student_id": EduStudent, "major_id": EduMajor},
    ),
    "guardian": _spec(
        "guardian",
        _repo(GuardianRepository, table=EduGuardian, item=GuardianItem, writable=["party_id", "occupation", "work_unit"],
              scope="guardian"),
        GuardianCreate, GuardianUpdate, "id", prefix="guardian", refs={"user_id": SysUser},
    ),
    "studentGuardian": _spec(
        "studentGuardian",
        _repo(StudentGuardianRepository, table=EduStudentGuardian, item=StudentGuardianItem,
              writable=["student_party_id", "guardian_id", "relation_code", "is_primary", "can_pickup", "valid_from", "valid_to"],
              filterable=["student_party_id", "guardian_id", "relation_code"], scope="student_guardian"),
        StudentGuardianCreate, StudentGuardianUpdate, "id", prefix="student_guardian", refs={"guardian_id": EduGuardian},
    ),
    "attendanceSession": _spec(
        "attendanceSession",
        _repo(table=EduAttendanceSession, item=AttendanceSessionItem,
              writable=["session_type_code", "session_date", "schedule_entry_id", "class_id", "time_slot_id", "taken_by", "taken_at"],
              filterable=["session_type_code", "session_date", "class_id"], scope="attendance",
              order_by=[EduAttendanceSession.session_date.desc()]),
        AttendanceSessionCreate, AttendanceSessionUpdate, "id", prefix="attendance",
        refs={"class_id": EduClass, "time_slot_id": EduTimeSlot},
    ),
    "attendanceRecord": _spec(
        "attendanceRecord",
        _repo(table=EduAttendanceRecord, item=AttendanceRecordItem,
              writable=["session_id", "student_id", "attendance_status_code", "leave_request_id", "remark"],
              filterable=["session_id", "student_id", "attendance_status_code"], scope="attendance"),
        AttendanceRecordCreate, AttendanceRecordUpdate, "id", prefix="attendance",
        refs={"session_id": EduAttendanceSession, "student_id": EduStudent},
    ),
    "physicalExam": _spec(
        "physicalExam",
        _repo(PhysicalExamRepository, table=EduStudentPhysicalExam, item=PhysicalExamItem,
              writable=[*(name for name in PhysicalExamCreate.model_fields if name != "attachment_ids"), "bmi"], searchable=["exam_no", "hospital_name"],
              filterable=["student_id"], scope="student", order_by=[EduStudentPhysicalExam.exam_date.desc()]),
        PhysicalExamCreate, PhysicalExamUpdate, "exam_no", prefix="student", refs={"student_id": EduStudent},
    ),
    "studentInsurance": _spec(
        "studentInsurance",
        _repo(StudentInsuranceRepository, table=EduStudentInsurance, item=InsuranceItem, writable=list(InsuranceCreate.model_fields),
              filterable=["student_id", "insurance_year"], scope="student", order_by=[EduStudentInsurance.insurance_year.desc()]),
        InsuranceCreate, InsuranceUpdate, "id", prefix="student", refs={"student_id": EduStudent},
    ),

}


from dataclasses import replace as _replace_spec
ENTITY_SPECS["studentMajor"] = _replace_spec(ENTITY_SPECS["student"], key="studentMajor")


class EducationRepository:
    """跨实体的校验、单例维护与下拉选项。"""

    @staticmethod
    async def find_import_student(session, payload, org_id, user):
        return (await session.exec(select(EduStudent.id).where(
            EduStudent.org_id == org_id, EduStudent.student_no == payload["student_no"],
            *scoped_conditions(EduStudent, user, "student:import"),
        ))).first()

    @staticmethod
    async def find_import_guardian(session, payload, org_id, user, permission: str, *, same_org: bool = True):
        """有手机号按手机号匹配；否则按姓名匹配，重名取最早创建的一条。"""
        mobile = str(payload.get("mobile") or "").strip()
        statement = select(EduGuardian.id).join(MdPerson, MdPerson.party_id == EduGuardian.party_id)
        conditions = [
            MdPerson.deleted_at.is_(None),
            *scoped_conditions(EduGuardian, user, permission),
        ]
        if same_org:
            conditions.append(EduGuardian.org_id == org_id)
        if mobile:
            statement = statement.join(
                MdPersonContact,
                (MdPersonContact.party_id == EduGuardian.party_id)
                & (MdPersonContact.contact_type_code == "mobile")
                & (MdPersonContact.deleted_at.is_(None)),
            )
            conditions.append(MdPersonContact.contact_value == mobile)
        else:
            conditions.append(MdPerson.full_name == str(payload.get("full_name") or "").strip())
        return (await session.exec(
            statement.where(*conditions).order_by(EduGuardian.created_at, EduGuardian.id).limit(1)
        )).first()

    @staticmethod
    async def find_import_student_for_guardian(session, student_no: str, org_id, user, permission: str):
        return (await session.exec(select(EduStudent).where(
            EduStudent.org_id == org_id,
            EduStudent.student_no == student_no,
            *scoped_conditions(EduStudent, user, permission),
        ).order_by(EduStudent.created_at, EduStudent.id))).first()

    @staticmethod
    async def find_scoped_students_by_no(session, student_no: str, user, permission: str):
        """按学号在当前账号可维护的学生中查找，不限定登录账号的主组织。"""
        return (await session.exec(select(EduStudent).where(
            EduStudent.student_no == student_no,
            *scoped_conditions(EduStudent, user, permission),
        ).order_by(EduStudent.created_at, EduStudent.id).limit(2))).all()

    @staticmethod
    async def find_import_students_by_identity(session, identity_no: str, org_id, user, permission: str):
        statement = select(EduStudent).join(MdPersonPii, MdPersonPii.party_id == EduStudent.party_id).where(
            MdPersonPii.identity_type_code == ID_CARD,
            MdPersonPii.identity_no == identity_no,
            MdPersonPii.deleted_at.is_(None),
            *scoped_conditions(EduStudent, user, permission),
        )
        if org_id is not None:
            statement = statement.where(EduStudent.org_id == org_id)
        return (await session.exec(statement.limit(2))).all()

    @staticmethod
    async def find_import_archive(session, entity: str, payload: dict[str, Any]):
        """按档案业务键匹配未删除记录。体检有报告编号时按编号，否则按体检日期取最早一条。"""
        student_id = payload["student_id"]
        if entity == "studentInsurance":
            statement = select(EduStudentInsurance.id).where(
                EduStudentInsurance.student_id == student_id,
                EduStudentInsurance.insurance_year == payload["insurance_year"],
                EduStudentInsurance.deleted_at.is_(None),
            )
        elif entity == "physicalExam":
            statement = select(EduStudentPhysicalExam.id).where(
                EduStudentPhysicalExam.student_id == student_id,
                EduStudentPhysicalExam.deleted_at.is_(None),
            )
            exam_no = str(payload.get("exam_no") or "").strip()
            if exam_no:
                statement = statement.where(EduStudentPhysicalExam.exam_no == exam_no)
            else:
                statement = statement.where(EduStudentPhysicalExam.exam_date == payload["exam_date"])
            statement = statement.order_by(EduStudentPhysicalExam.created_at, EduStudentPhysicalExam.id).limit(1)
        elif entity == "studentEmployment":
            from .student_archive_models import EduStudentEmployment
            statement = select(EduStudentEmployment.id).where(
                EduStudentEmployment.student_id == student_id,
                EduStudentEmployment.type == payload["type"],
                EduStudentEmployment.company == payload["company"],
                EduStudentEmployment.start_date == payload["start_date"],
                EduStudentEmployment.deleted_at.is_(None),
            ).order_by(EduStudentEmployment.created_at, EduStudentEmployment.id).limit(1)
        else:
            return None
        return (await session.exec(statement)).first()

    @staticmethod
    async def league_member_accounts(session, user, permission: str):
        """在籍团员及其登录账号。政治面貌为共青团员或中共党员；没有账号时 user_id 为空。"""
        rows = (await session.exec(
            select(MdPerson.full_name, MdPerson.user_id)
            .join(EduStudent, EduStudent.party_id == MdPerson.party_id)
            .where(
                EduStudent.political_status.in_(("共青团员", "中共党员")),
                EduStudent.status_code == "enrolled",
                MdPerson.deleted_at.is_(None),
                *scoped_conditions(EduStudent, user, permission),
            )
            .order_by(EduStudent.student_no, EduStudent.id)
        )).all()
        return [(name, user_id) for name, user_id in rows]

    @staticmethod
    async def find_open_guardian_link(session, guardian_id, student_party_id):
        return (await session.exec(select(EduStudentGuardian.id).where(
            EduStudentGuardian.guardian_id == guardian_id,
            EduStudentGuardian.student_party_id == student_party_id,
            open_condition(EduStudentGuardian),
        ))).first()

    @staticmethod
    async def teacher_account_used(session, user_id, exclude_teacher_id=None):
        statement = select(EduTeacher.id).join(MdPerson, MdPerson.party_id == EduTeacher.party_id).where(
            MdPerson.user_id == user_id, MdPerson.deleted_at.is_(None), EduTeacher.deleted_at.is_(None))
        if exclude_teacher_id:
            statement = statement.where(EduTeacher.id != exclude_teacher_id)
        return (await session.exec(statement.limit(1))).first() is not None

    @staticmethod
    async def editable_record(session, spec, item_id, user):
        if spec.key in {"student", "class", "classMember", "classHeadTeacher"}:
            from .relationship_governance_repository import lock_relationships
            await lock_relationships(session)
        statement = spec.repository._scoped_detail_statement(str(item_id), user, action="update", for_update=True)
        return (await session.exec(statement)).one_or_none()

    @staticmethod
    def spec(entity: str) -> EducationEntitySpec | None:
        return ENTITY_SPECS.get(entity)

    async def validate_references(
        self, session: AsyncSession, spec: EducationEntitySpec, payload: dict[str, Any], org_id: UUID
    ) -> list[str]:
        """关联数据须存在且未删除；同一租户（学校）内允许跨校区引用（如总校教师任分校区班主任）。"""
        missing: list[str] = []
        for field_name, table in spec.references.items():
            value = payload.get(field_name)
            if value in (None, ""):
                continue
            statement = select(table.id).where(table.id == value)
            if spec.key in {'teacherCourse', 'courseOffering'} and hasattr(table, 'org_id'):
                statement = statement.where(table.org_id == org_id)
            if field_name == "admissions_teacher_id":
                from app.modules.education.organization_rules import school_family_ids
                statement = statement.where(table.org_id.in_(await school_family_ids(session, org_id)))
            if hasattr(table, "deleted_at"):
                statement = statement.where(table.deleted_at.is_(None))
            if (await session.exec(statement)).first() is None:
                missing.append(field_name)
        return missing

    async def prepare_singletons(
        self, session: AsyncSession, entity: str, payload: dict[str, Any], org_id: UUID, item_id: UUID | None
    ) -> None:
        if entity == "term" and payload.get("is_current") is True:
            statement = update(EduTerm).where(EduTerm.org_id == org_id)
            if item_id is not None:
                statement = statement.where(EduTerm.id != item_id)
            await session.exec(statement.values(is_current=False))
        if entity == "classMajor" and payload.get("is_primary") is True and payload.get("class_id"):
            statement = update(EduClassMajor).where(EduClassMajor.class_id == payload["class_id"])
            if item_id is not None:
                statement = statement.where(EduClassMajor.id != item_id)
            await session.exec(statement.values(is_primary=False))

    async def class_major_of(self, session: AsyncSession, class_major_id: UUID) -> EduClassMajor | None:
        return await session.get(EduClassMajor, class_major_id)

    async def self_study_course(self, session: AsyncSession, course_id: UUID, org_id: UUID) -> bool:
        """开课维护内部校验：只读取本组织未删除课程的分类，不扩大数据范围。"""
        from .self_study_rule import is_self_study
        course = (await session.exec(select(EduCourse).where(EduCourse.id==course_id,
            EduCourse.org_id==org_id,EduCourse.deleted_at.is_(None)))).first()
        return is_self_study(course)

    async def default_offering_room(self, session: AsyncSession, payload: dict[str, Any], org_id: UUID) -> UUID | None:
        """只读取已鉴权归属机构内的有效班级、课程，供开课默认教室规则使用。"""
        from types import SimpleNamespace
        from .course_room_rules import default_public_room
        klass=(await session.exec(select(EduClass).where(EduClass.id==payload.get('class_id'),EduClass.org_id==org_id,EduClass.deleted_at.is_(None),EduClass.is_active.is_(True)))).first()
        course=(await session.exec(select(EduCourse).where(EduCourse.id==payload.get('course_id'),EduCourse.org_id==org_id,EduCourse.deleted_at.is_(None),EduCourse.is_active.is_(True)))).first()
        return default_public_room(klass,course,SimpleNamespace(is_lab_required=payload.get('is_lab_required')))

    async def find_existing(self, session: AsyncSession, spec: EducationEntitySpec, payload: dict[str, Any], org_id: UUID) -> UUID | None:
        if not spec.identity_fields:
            return None
        table = spec.table
        statement = select(table.id)
        if hasattr(table, "org_id"):
            statement = statement.where(table.org_id == org_id)
        if hasattr(table, "deleted_at"):
            statement = statement.where(table.deleted_at.is_(None))
        for name in spec.identity_fields:
            statement = statement.where(getattr(table, name) == payload.get(name))
        return (await session.exec(statement)).first()

    async def lookup_id(self, session: AsyncSession, table, column: str, value: Any, org_id: UUID | None) -> UUID | None:
        statement = select(table.id).where(getattr(table, column) == value)
        if org_id is not None and hasattr(table, "org_id"):
            statement = statement.where(table.org_id == org_id)
        if hasattr(table, "deleted_at"):
            statement = statement.where(table.deleted_at.is_(None))
        return (await session.exec(statement)).first()

    async def teacher_id_by_name_or_no(self, session: AsyncSession, value: str, org_id: UUID) -> UUID | None:
        found = await self.lookup_id(session, EduTeacher, "teacher_no", value, org_id)
        return found

    async def class_head_teacher_id_by_no(self, session, teacher_no, org_id):
        """导入班主任仅按工号在同一学校及其校区匹配，不检查身份标记。"""
        from .organization_rules import school_family_ids
        return (await session.exec(select(EduTeacher.id).where(
            EduTeacher.teacher_no == teacher_no, EduTeacher.deleted_at.is_(None),
            EduTeacher.org_id.in_(await school_family_ids(session, org_id))))).first()

    async def term_id(self, session: AsyncSession, academic_year_no: Any, term_name: Any, org_id: UUID) -> UUID | None:
        return (
            await session.exec(
                select(EduTerm.id)
                .join(EduAcademicYear, EduAcademicYear.id == EduTerm.academic_year_id)
                .where(
                    EduTerm.org_id == org_id,
                    EduTerm.deleted_at.is_(None),
                    EduAcademicYear.academic_year_no == academic_year_no,
                    EduTerm.term_name == term_name,
                )
            )
        ).first()

    async def class_major_id(self, session: AsyncSession, class_id: UUID, major_id: UUID) -> UUID | None:
        return (
            await session.exec(
                select(EduClassMajor.id).where(EduClassMajor.class_id == class_id, EduClassMajor.major_id == major_id)
            )
        ).first()

    async def options(
        self, session: AsyncSession, current_user: AuthenticatedUser, allowed: set[str]
    ) -> dict[str, list[dict[str, Any]]]:
        data: dict[str, list[dict[str, Any]]] = {}
        for key, spec in ENTITY_SPECS.items():
            if key not in allowed or (spec.label_column == "id" and key != "guardian"):
                continue
            table = spec.table
            statement = spec.repository._list_statement(current_user)
            if hasattr(table, "is_active"):
                statement = statement.where(table.is_active.is_(True))
            if key == "room":
                from .lab_room_repository import selectable_condition
                statement = statement.where(selectable_condition())
            rows = (await session.exec(statement.limit(2000))).all()
            data[key] = [
                {"label": str(getattr(row, spec.label_column) or ""), "value": str(row.id)} for row in rows
            ]
            if key == 'term':
                data[key] = [dict(label=row.term_name, value=str(row.id), org_id=str(row.org_id)) for row in rows]
            if key == "room":
                data[key] = [dict(label=row.room_name, value=str(row.id), code=row.room_no,
                                  room_type_code=row.room_type_code, capacity=row.capacity,
                                  org_id=str(row.org_id)) for row in rows]
            if key == "class":
                data[key] = [
                    {"label": row.class_name, "value": str(row.id), "org_id": str(row.org_id)} for row in rows
                ]
            if key in {"teacher", "student"}:
                persons = await persons_by_party(session, {row.party_id for row in rows})
                code_column = "teacher_no" if key == "teacher" else "student_no"
                data[key] = [
                    {
                        "label": persons[row.party_id].full_name if row.party_id in persons else getattr(row, code_column),
                        "value": str(row.id),
                        "code": getattr(row, code_column),
                        "party_id": str(row.party_id),
                        "org_id": str(row.org_id),
                        **({"is_head_teacher": row.is_head_teacher} if key == "teacher" else {}),
                    }
                    for row in rows
                    if key != "teacher" or row.is_active
                ]
                data[key].sort(key=lambda item: item["code"])
            if key == "guardian":
                persons = await persons_by_party(session, {row.party_id for row in rows})
                data[key] = [
                    {"label": persons[row.party_id].full_name if row.party_id in persons else str(row.id), "value": str(row.id)}
                    for row in rows
                ]
        if "student" in allowed and "class" not in data:
            classes = (await session.exec(select(EduClass).where(*scoped_conditions(EduClass, current_user, "student:list"), EduClass.is_active.is_(True)).order_by(EduClass.class_name))).all()
            data["class"] = [{"label": row.class_name, "value": str(row.id), "org_id": str(row.org_id)} for row in classes]
        if "student" in allowed:
            # 学生维护权限下的有限引用字段契约：招生身份编号、姓名、组织。
            # 只投影引用所需字段，不加载负责区域等无关招生资料。
            recruiters = (
                await session.exec(
                    select(AdmTeacher.id, AdmTeacher.party_id, AdmTeacher.org_id)
                    .where(
                        *scoped_conditions(AdmTeacher, current_user, "student:list"),
                        AdmTeacher.is_active.is_(True),
                    )
                    .order_by(AdmTeacher.teacher_no)
                )
            ).all()
            persons = await persons_by_party(session, {row.party_id for row in recruiters})
            data["admissionsTeacher"] = [{"label": persons[row.party_id].full_name, "value": str(row.id), "org_id": str(row.org_id)}
                                          for row in recruiters if row.party_id in persons]
        if "student" in allowed and "teacher" not in data:
            teachers = (await session.exec(select(EduTeacher).where(*scoped_conditions(EduTeacher, current_user, "student:list")))).all()
            persons = await persons_by_party(session, {row.party_id for row in teachers})
            data["teacher"] = [{"label": persons[row.party_id].full_name, "value": str(row.id), "org_id": str(row.org_id), "is_head_teacher": row.is_head_teacher} for row in teachers if row.party_id in persons and row.is_active]
        if "classMajor" in allowed or "studentMajor" in allowed:
            rows = (
                await session.exec(
                    select(EduClassMajor, EduClass, EduMajor)
                    .join(EduClass, EduClass.id == EduClassMajor.class_id)
                    .join(EduMajor, EduMajor.id == EduClassMajor.major_id)
                    .where(*(ENTITY_SPECS["classMajor"].repository.scoped(current_user) if "classMajor" in allowed else scoped_conditions(EduClassMajor, current_user, "student:list")))
                    .order_by(EduClass.class_name, EduMajor.major_name)
                )
            ).all()
            data["classMajor"] = [
                {
                    "label": f"{klass.class_name} / {major.major_name}" + (f"（{link.group_name}）" if link.group_name else ""),
                    "value": str(link.id),
                    "class_id": str(klass.id),
                    "major_id": str(major.id),
                    "major_label": major.major_name,
                }
                for link, klass, major in rows
            ]
        if data.get("teacher"):
            from .organization_rules import school_family_ids
            families = {}
            for item in data["teacher"]:
                org_id = item.get("org_id")
                if org_id and org_id not in families:
                    families[org_id] = sorted(str(value) for value in await school_family_ids(session, UUID(org_id)))
                item["school_org_ids"] = families.get(org_id, [])
        org_ids = [value for value in [current_user.org_id, *current_user.org_ids] if value]
        dept_statement = select(SysDepartment).where(SysDepartment.deleted_at.is_(None), SysDepartment.is_active.is_(True))
        user_statement = select(SysUser).where(SysUser.deleted_at.is_(None), SysUser.is_active.is_(True))
        if org_ids and current_user.org_access_mode_code != "all":
            dept_statement = dept_statement.where(SysDepartment.org_id.in_(org_ids))
            user_statement = user_statement.where(SysUser.org_id.in_(org_ids))
        departments = (await session.exec(dept_statement.order_by(SysDepartment.department_name))).all()
        users = (await session.exec(user_statement.order_by(SysUser.display_name).limit(2000))).all()
        # 部门编号只在组织（校区）内唯一，多校区学校的同名部门（如两个「教务处」）在
        # 下拉里无法区分，因此标签统一带上所属组织名，例如「教务处（东校区）」。
        department_ids = {row.org_id for row in departments if row.org_id}
        org_names = {
            row.id: row.org_name
            for row in (
                await session.exec(select(SysOrg).where(SysOrg.id.in_(department_ids)))
            ).all()
        } if department_ids else {}
        data["department"] = [
            {
                "label": f"{row.department_name}（{org_names[row.org_id]}）" if org_names.get(row.org_id) else row.department_name,
                "value": str(row.id),
                "org_id": str(row.org_id) if row.org_id else None,
            }
            for row in departments
        ]
        data["user"] = [{"label": row.display_name, "value": str(row.id)} for row in users]
        if "class" in data:
            permission = "education:list" if "class" in allowed else "student:list"
            data["organization"] = await self._organization_options(session, current_user, permission)
            labels = {node["value"]: node["label"] for node in data["organization"]}
            for item in data["class"]:
                org_label = labels.get(item.get("org_id") or "")
                if org_label:
                    item["label"] = f"{item['label']}（{org_label}）"
        if data.get("class"):
            await self._attach_class_majors(session, data["class"])
        if "student" in allowed and "major" not in data:
            majors = (
                await session.exec(
                    select(EduMajor)
                    .where(
                        *scoped_conditions(EduMajor, current_user, "student:list"),
                        EduMajor.deleted_at.is_(None),
                        EduMajor.is_active.is_(True),
                    )
                    .order_by(EduMajor.major_no)
                )
            ).all()
            data["major"] = [{"label": row.major_name, "value": str(row.id)} for row in majors]
        if allowed.intersection({'room', 'class', 'teacher', 'course', 'teacherCourse', 'courseOffering'}):
            from app.auth.scope_filters import org_column_scope_condition
            from .organization_rules import SCHOOL_LEVEL_TYPES, ORG_TYPE_CAMPUS
            condition = org_column_scope_condition(SysOrg.id, current_user, 'education:list')
            organizations = (await session.exec(select(SysOrg).where(
                SysOrg.deleted_at.is_(None), SysOrg.is_active.is_(True),
                SysOrg.org_type_code.in_([*SCHOOL_LEVEL_TYPES, ORG_TYPE_CAMPUS]),
                *([condition] if condition is not None else []),
            ).order_by(SysOrg.sort_no, SysOrg.org_name))).all()
            data['ownershipOrganization'] = [{'label': row.org_name, 'value': str(row.id)} for row in organizations]
        return data

    async def _attach_class_majors(self, session: AsyncSession, classes: list[dict[str, Any]]) -> None:
        """给班级选项挂上已关联专业（主专业在前），供学生表单选班后带入。"""
        rows = (
            await session.exec(
                select(EduClassMajor.class_id, EduMajor.id, EduMajor.major_name)
                .join(EduMajor, EduMajor.id == EduClassMajor.major_id)
                .where(EduMajor.deleted_at.is_(None))
                .order_by(EduClassMajor.is_primary.desc(), EduMajor.major_no)
            )
        ).all()
        grouped: dict[str, list[dict[str, str]]] = {}
        for class_id, major_id, major_name in rows:
            grouped.setdefault(str(class_id), []).append({"value": str(major_id), "label": major_name})
        for item in classes:
            item["majors"] = grouped.get(str(item.get("value") or ""), [])

    async def _organization_options(self, session, current_user, permission: str) -> list[dict[str, Any]]:
        """单级学校列表；不再返回校区级联 children。"""
        from app.auth.scope_filters import org_column_scope_condition
        from app.modules.education.organization_rules import SCHOOL_LEVEL_TYPES

        statement = select(SysOrg).where(
            SysOrg.deleted_at.is_(None),
            SysOrg.is_active.is_(True),
            SysOrg.org_type_code.in_(tuple(SCHOOL_LEVEL_TYPES)),
        )
        condition = org_column_scope_condition(SysOrg.id, current_user, permission)
        if condition is not None:
            statement = statement.where(condition)
        rows = (await session.exec(statement.order_by(SysOrg.sort_no.nulls_last(), SysOrg.org_name))).all()
        return [{"label": row.org_name, "value": str(row.id)} for row in rows]


repository = EducationRepository()


__all__ = [
    "ENTITY_SPECS",
    "EducationEntitySpec",
    "ensure_person",
    "is_open",
    "offering_teachers",
    "open_condition",
    "open_registration_ids",
    "persons_by_party",
    "repository",
    "sync_validity_link",
]


from . import student_archive_models as archive_models, student_archive_schemas as archive_schemas
for archive_key, archive_kind in [("studentCertificate", "Certificate"), ("studentHonor", "Honor"), ("studentPost", "Post"), ("studentSkill", "Skill"), ("studentEmployment", "Employment"), ("studentEmploymentFollowup", "EmploymentFollowup"), ("studentFollowup", "ExitFollowup")]:
    archive_table = getattr(archive_models, "EduStudent" + archive_kind)
    archive_create = getattr(archive_schemas, archive_kind + "Create")
    archive_fields = [key for key in archive_create.model_fields if key != "org_id"]
    ENTITY_SPECS[archive_key] = _spec(archive_key, _repo(table=archive_table, item=getattr(archive_schemas, archive_kind + "Item"), writable=archive_fields, filterable=["student_id"], scope="student", order_by=[archive_table.created_at.desc()]), archive_create, getattr(archive_schemas, archive_kind + "Update"), "id", prefix="student", refs={"student_id": EduStudent})


from app.modules.hr.service import register_employee_left_handler  # noqa: E402

register_employee_left_handler(deactivate_teacher_on_leave)


async def _can_read_exam_files(session, user, exam_id) -> bool:
    """体检附件：能在学生档案中查看该体检记录的人（跟随学生数据范围）。"""
    repository = ENTITY_SPECS["physicalExam"].repository
    try:
        statement = repository._scoped_detail_statement(str(exam_id), user, action="detail")
    except AppException:
        return False
    return (await session.exec(statement)).one_or_none() is not None


register_file_access(PHYSICAL_EXAM_BUSINESS, _can_read_exam_files)
