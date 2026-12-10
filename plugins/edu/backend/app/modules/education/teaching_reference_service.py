"""按业务日期读取任课引用，不用于批准新的教学引用或回放历史授权。"""

from dataclasses import dataclass
from datetime import date
from uuid import UUID

from sqlalchemy import false

from app.auth.dependencies import require_plugin_enabled
from app.auth.schemas import AuthenticatedUser
from app.auth.scope_filters import ensure_org_access, table_scope_condition, resolve_effective_data_scope
from app.core.exceptions import AppException
from app.framework.db.tenant import get_tenant_schema
from app.modules.hr import personnel_reference_service

from .models import (EduAcademicYear, EduClass, EduClassMajor, EduCourse,
                     EduCourseOffering, EduOfferingTeacher, EduTeacher, EduTeacherCourse, EduTerm)
from .teaching_reference_repository import repository

READ_PERMISSIONS = frozenset({"education:list", "education:schedule:view"})
MAX_OFFERINGS = 200


class TeachingReferenceError(AppException):
    def __init__(self, message: str, status_code: int, reason_key: str):
        super().__init__(message, status_code)
        self.reason_key = reason_key


@dataclass(frozen=True)
class TeachingReference:
    relation_id: UUID
    offering_id: UUID
    teacher_id: UUID
    teacher_role_code: str
    valid_from: date
    valid_to: date | None
    warnings: tuple[str, ...] = ()


@dataclass(frozen=True)
class TeacherCourseReference:
    teacher_id: UUID
    course_id: UUID
    capability_id: UUID | None
    org_id: UUID
    business_date: date
    usage: str
    capability_code: str | None
    personnel_check_status: str = "not_checked"
    can_use_for_new_reference: bool = False


async def validate_teacher_course_at(
    session, *, current_user: AuthenticatedUser, permission_key: str,
    org_id: UUID, teacher_id: UUID, course_id: UUID, business_date: date,
    usage: str = "regular",
) -> TeacherCourseReference:
    """仅校验当前EDU能力前置条件；不证明日期当时能力或有效人事任职。

    成功仍不得用于新增任用，须由后续组合服务校验人事及写入权限。
    无历史读取模式；常规任课和排课保留能力要求，代课仅参考能力标记。
    """
    await require_plugin_enabled("edu")(current_user)
    if (permission_key not in READ_PERMISSIONS or permission_key not in current_user.permissions
            or get_tenant_schema() != current_user.tenant_schema):
        raise _denied()
    if (type(business_date) is not date or usage not in ("regular", "substitution")
            or any(not isinstance(value, UUID) for value in (org_id, teacher_id, course_id))):
        raise TeachingReferenceError("请提供业务日期、教师/课程/组织UUID和有效用途", 422, "invalid_payload")
    try:
        for table in ((EduTeacher, EduCourse) if usage == "substitution" else (EduTeacher, EduCourse, EduTeacherCourse)):
            condition = table_scope_condition(table, current_user, permission_key)
            if condition is not None and condition.compare(false()):
                raise _denied()
    except AppException as exc:
        raise _denied() from exc
    try:
        ensure_org_access(current_user, org_id, permission_key)
    except AppException as exc:
        raise _unavailable('当前账号的组织访问范围不包含课表所属机构，请管理员核对账号的机构授权') from exc
    with session.no_autoflush:
        teachers = await repository.teachers(session, current_user, permission_key, org_id, {teacher_id})
        course = await repository.course(session, current_user, permission_key, org_id, course_id)
        capabilities = await repository.teacher_capabilities(
            session, current_user, permission_key, org_id, teacher_id, course_id)
    unavailable = []
    if teacher_id not in teachers:
        unavailable.append('教师资料')
    if course is None:
        unavailable.append('课程资料')
    if not capabilities and usage != "substitution":
        unavailable.append('教师课程能力')
    if unavailable:
        scope = resolve_effective_data_scope(current_user, permission_key)
        scope_label = {'all': '全部数据', 'organization': '授权机构', 'department': '本部门',
                       'self': '本人', 'related': '业务关联'}.get(scope, scope)
        permission_label = '查看课表' if permission_key == 'education:schedule:view' else '查询教育基础资料'
        raise _unavailable(f'按当前账号的“{permission_label}”范围无法读取本次机构内的{"、".join(unavailable)}'
            f'（当前数据范围：{scope_label}）。请核对资料是否存在、归属机构是否一致，以及该权限的数据范围')
    if not teachers[teacher_id] or not course.is_active:
        raise TeachingReferenceError("教师或课程已停用，不能用于新增教学引用", 409,
                                     "teaching_reference_inactive")
    if usage == "substitution":
        # 代课不强制登记课程能力；后续组合校验仍检查人员和雇佣可用性。
        capability = capabilities[0] if len(capabilities) == 1 else None
        return TeacherCourseReference(teacher_id=teacher_id, course_id=course_id,
            capability_id=capability.id if capability else None, org_id=org_id,
            business_date=business_date, usage=usage,
            capability_code=capability.capability_code if capability else None)
    if len(capabilities) != 1:
        raise TeachingReferenceError("教师课程能力重复，请先核对基础资料", 409, "overlap")
    capability = capabilities[0]
    allowed = {"primary", "qualified"}
    if usage == "substitution":
        allowed.add("substitute")
    if capability.capability_code not in allowed:
        raise TeachingReferenceError("教师课程能力不支持本次用途", 409, "teaching_capability_ineligible")
    return TeacherCourseReference(
        teacher_id=teacher_id, course_id=course_id, capability_id=capability.id,
        org_id=org_id, business_date=business_date, usage=usage,
        capability_code=capability.capability_code,
    )


def _denied():
    return TeachingReferenceError("无权读取教学引用", 403, "teaching_permission_denied")


def _unavailable(message="教学引用不存在或无权访问"):
    return TeachingReferenceError(message, 404, "teaching_reference_unavailable")


@dataclass(frozen=True)
class TeacherAppointmentReference:
    capability: TeacherCourseReference
    teacher_type_code: str
    employee_id: UUID | None
    primary_assignment_id: UUID | None
    personnel_check_status: str
    readiness_status: str = "prerequisites_passed"
    can_use_for_new_reference: bool = False


@dataclass(frozen=True)
class TeacherScheduleReference(TeacherAppointmentReference):
    """教学安排校验；资料提示不代表人事资料完整。"""

    warnings: tuple[str, ...] = ()


async def validate_teacher_appointment_at(
    session, *, current_user: AuthenticatedUser, permission_key: str,
    org_id: UUID, teacher_id: UUID, course_id: UUID, business_date: date,
    usage: str = "regular",
) -> TeacherAppointmentReference:
    """组合当前能力和指定日期人事前置；不授予任用、写入或审批权限。

    专任/兼职调用HR所属公开能力，HR拒绝直接传播；外聘/企业导师仅在
    无员工关联时标记不适用。未验证部门岗位启停、外聘凭据或历史资格。
    调用者提供同租户事务；实际写入仍须鉴权并重验，不能缓存此结果放行。
    """
    return await _validate_teacher_appointment_at(
        session, current_user=current_user, permission_key=permission_key,
        org_id=org_id, teacher_id=teacher_id, course_id=course_id,
        business_date=business_date, usage=usage, for_schedule=False)


async def validate_teacher_schedule_at(
    session, *, current_user: AuthenticatedUser, permission_key: str,
    org_id: UUID, teacher_id: UUID, course_id: UUID, business_date: date,
    usage: str = "regular",
) -> TeacherScheduleReference:
    """课表/调代课专用：保留教学能力、人员和雇佣可用性，资料缺项只提示。

    有员工关联时由HR按教务已授权的单个教师关联校验，不要求员工档案读权限；不能吞掉越权、
    离职、未入职、人员不符或员工停用；无员工关联不假定已完成人事校验。
    """
    return await _validate_teacher_appointment_at(
        session, current_user=current_user, permission_key=permission_key,
        org_id=org_id, teacher_id=teacher_id, course_id=course_id,
        business_date=business_date, usage=usage, for_schedule=True)


async def _validate_teacher_appointment_at(
    session, *, current_user, permission_key, org_id, teacher_id, course_id,
    business_date, usage, for_schedule,
):
    warnings = []
    with session.no_autoflush:
        capability = await validate_teacher_course_at(
            session, current_user=current_user, permission_key=permission_key,
            org_id=org_id, teacher_id=teacher_id, course_id=course_id,
            business_date=business_date, usage=usage,
        )
        identity = await repository.teacher_appointment_identity(
            session, current_user, permission_key, org_id, teacher_id)
        if identity is None:
            raise _unavailable()
        if not identity.is_active:
            raise TeachingReferenceError("教师已停任，不能用于新增教学引用", 409,
                                         "teaching_reference_inactive")
        if identity.teacher_type_code not in {"full_time", "part_time", "enterprise", "external"}:
            raise TeachingReferenceError("教师类型不支持本次任用前置检查", 409,
                                         "teaching_teacher_type_ineligible")
        if not isinstance(identity.party_id, UUID):
            raise TeachingReferenceError("教师缺少有效人员关联，请先维护教师资料", 409,
                                         "teaching_personnel_link_invalid")
        internal = identity.teacher_type_code in {"full_time", "part_time"}
        if internal == (identity.employee_id is None):
            message=("专任/兼职教师尚未关联员工；请在教师资料中维护入职日期和所属部门，建立员工及有效主岗任职"
                     if internal else "外聘教师/企业导师已关联员工，与当前教师类型不一致；请核对真实教师类型及人事资料")
            if not for_schedule:
                raise TeachingReferenceError(message, 409,
                                             "teaching_personnel_link_invalid")
            warnings.append(
                "专任/兼职教师尚未关联员工，请补充人事资料；不影响本次教学安排"
                if internal else "教师类型与员工关联需核对；本次按实际员工的雇佣状态校验教学安排")
        personnel = None
        if identity.employee_id is not None and (internal or for_schedule):
            async def authorize_link():
                # 同一事务重新读取来源；仅授权该教师实际关联的员工，不扩展HR档案范围。
                linked = await repository.teacher_appointment_identity(
                    session, current_user, permission_key, org_id, teacher_id)
                return (linked is not None and linked.is_active
                        and linked.employee_id == identity.employee_id and linked.party_id == identity.party_id)

            validator = (personnel_reference_service.validate_linked_employee_available_at if for_schedule
                         else personnel_reference_service.validate_employee_primary_at)
            try:
                personnel = await validator(
                    session, current_user=current_user, org_id=org_id,
                    employee_id=identity.employee_id, party_id=identity.party_id,
                    business_date=business_date,
                    **({"authorize_link": authorize_link} if for_schedule else {}),
                )
            except personnel_reference_service.PersonnelReferenceError as exc:
                if for_schedule and exc.reason_key in {"invalid_date_window", "personnel_status_ineligible"}:
                    message = ("授课日期不在教师的入职至离职期间，请调整任课教师或授课日期"
                               if exc.reason_key == "invalid_date_window"
                               else "教师关联的员工已离职或不在可任教状态，请先核对教师在岗情况")
                    raise TeachingReferenceError(message, exc.status_code, exc.reason_key) from exc
                raise
            if for_schedule:
                warnings.extend(personnel.warnings)
    result_type = TeacherScheduleReference if for_schedule else TeacherAppointmentReference
    return result_type(
        capability=capability, teacher_type_code=identity.teacher_type_code,
        employee_id=identity.employee_id,
        primary_assignment_id=personnel.primary_assignment_id if personnel else None,
        personnel_check_status=(personnel.personnel_check_status if personnel else
                                "not_checked" if internal else "not_applicable"),
        **({"warnings": tuple(warnings)} if for_schedule else {}),
    )


@dataclass(frozen=True)
class TermReference:
    academic_year_id: UUID
    term_id: UUID
    org_id: UUID
    business_date: date
    year_start_date: date
    year_end_date: date
    term_start_date: date
    term_end_date: date
    teaching_weeks: int | None
    purpose: str
    can_use_for_new_reference: bool
    warnings: tuple[str, ...] = ()


async def validate_term_at(
    session, *, current_user: AuthenticatedUser, permission_key: str,
    org_id: UUID, academic_year_id: UUID, term_id: UUID, business_date: date,
    purpose: str = "new_use",
) -> TermReference:
    """校验显式学年/学期在业务日期的引用有效性，不授予写入或审批权限。

    调用者提供同租户会话/事务及可信读权限。historical_read仍要求当前
    可读范围、日期及所属关系合法；即使学期启用也不能作为新增引用批准。
    不使用is_current，不补教学周数，不改旧CRUD的跨组织共享含义。
    """
    await require_plugin_enabled("edu")(current_user)
    if permission_key not in READ_PERMISSIONS or permission_key not in current_user.permissions:
        raise _denied()
    if get_tenant_schema() != current_user.tenant_schema:
        raise _denied()
    if (type(business_date) is not date
            or any(not isinstance(value, UUID) for value in (org_id, academic_year_id, term_id))
            or purpose not in ("new_use", "historical_read")):
        raise TeachingReferenceError("请提供业务日期、组织/学年/学期UUID和有效用途", 422, "invalid_payload")
    try:
        for table in (EduAcademicYear, EduTerm):
            condition = table_scope_condition(table, current_user, permission_key)
            if condition is not None and condition.compare(false()):
                raise _denied()
    except AppException as exc:
        raise _denied() from exc
    try:
        ensure_org_access(current_user, org_id, permission_key)
    except AppException as exc:
        raise _unavailable() from exc
    with session.no_autoflush:
        year = await repository.academic_year(session, current_user, permission_key, org_id, academic_year_id)
        term = await repository.term(session, current_user, permission_key, org_id, term_id)
    # 先完成两类引用的可见性检查，再报告已授权对象的业务错误。
    if year is None or term is None:
        raise _unavailable()
    if term.academic_year_id != year.id:
        raise TeachingReferenceError("学期不属于所选学年，请核对引用", 409, "teaching_reference_mismatch")
    if (year.start_date > year.end_date or term.start_date > term.end_date
            or term.start_date < year.start_date or term.end_date > year.end_date):
        raise TeachingReferenceError("学年或学期日期区间不合法，请先维护基础资料", 400, "invalid_interval")
    if not (year.start_date <= business_date <= year.end_date
            and term.start_date <= business_date <= term.end_date):
        raise TeachingReferenceError("业务日期不在所选学年和学期范围内", 400, "invalid_date_window")
    if purpose == "new_use" and not term.is_active:
        raise TeachingReferenceError("学期已停用，不能用于新增教学引用", 409, "teaching_reference_inactive")
    return TermReference(
        academic_year_id=year.id, term_id=term.id, org_id=org_id, business_date=business_date,
        year_start_date=year.start_date, year_end_date=year.end_date,
        term_start_date=term.start_date, term_end_date=term.end_date,
        teaching_weeks=term.teaching_weeks, purpose=purpose,
        can_use_for_new_reference=purpose == "new_use" and bool(term.is_active),
        warnings=() if term.is_active else ("term_inactive",),
    )


@dataclass(frozen=True)
class OfferingReference:
    offering_id: UUID
    class_id: UUID
    course_id: UUID
    class_major_id: UUID | None
    calendar: TermReference
    purpose: str
    can_use_for_new_reference: bool
    warnings: tuple[str, ...] = ()


async def validate_offering_at(
    session, *, current_user: AuthenticatedUser, permission_key: str,
    org_id: UUID, academic_year_id: UUID, term_id: UUID, offering_id: UUID,
    class_id: UUID, course_id: UUID, business_date: date,
    class_major_id: UUID | None = None, purpose: str = "new_use",
) -> OfferingReference:
    """校验调用者选定的开课引用；None专业组表示整班，不是跳过比较。

    只读有效性不代表开课已批准、具备教师任用资格或允许写入。
    当前授权与业务日期分离，调用者负责同租户事务和写入时重验。
    """
    await require_plugin_enabled("edu")(current_user)
    if permission_key not in READ_PERMISSIONS or permission_key not in current_user.permissions:
        raise _denied()
    if get_tenant_schema() != current_user.tenant_schema:
        raise _denied()
    ids = (org_id, academic_year_id, term_id, offering_id, class_id, course_id)
    if (type(business_date) is not date or any(not isinstance(value, UUID) for value in ids)
            or (class_major_id is not None and not isinstance(class_major_id, UUID))
            or purpose not in ("new_use", "historical_read")):
        raise TeachingReferenceError("请提供业务日期、教学引用UUID和有效用途", 422, "invalid_payload")
    tables = [EduAcademicYear, EduTerm, EduCourseOffering, EduClass, EduCourse]
    if class_major_id is not None:
        tables.append(EduClassMajor)
    try:
        for table in tables:
            condition = table_scope_condition(table, current_user, permission_key)
            if condition is not None and condition.compare(false()):
                raise _denied()
    except AppException as exc:
        raise _denied() from exc
    try:
        ensure_org_access(current_user, org_id, permission_key)
    except AppException as exc:
        raise _unavailable() from exc
    with session.no_autoflush:
        offering = await repository.offering(session, current_user, permission_key, org_id, offering_id)
        course = await repository.course(session, current_user, permission_key, org_id, course_id)
        school_class = await repository.school_class(session, current_user, permission_key, org_id, class_id)
        group = (await repository.class_major(session, current_user, permission_key, org_id, class_major_id)
                 if class_major_id is not None else None)
        if (offering is None or course is None or school_class is None
                or (class_major_id is not None and group is None)):
            raise _unavailable()
        calendar = await validate_term_at(
            session, current_user=current_user, permission_key=permission_key, org_id=org_id,
            academic_year_id=academic_year_id, term_id=term_id, business_date=business_date,
            purpose=purpose,
        )
    if (offering.term_id != term_id or offering.class_id != class_id
            or offering.course_id != course_id or offering.class_major_id != class_major_id
            or (group is not None and group.class_id != class_id)):
        raise TeachingReferenceError("开课的学期、课程、班级或班级专业不一致，请核对引用", 409,
                                     "teaching_reference_mismatch")
    warnings = list(calendar.warnings)
    if not course.is_active:
        warnings.append("course_inactive")
    if not school_class.is_active:
        warnings.append("class_inactive")
    if purpose == "new_use" and warnings:
        raise TeachingReferenceError("课程或班级已停用，不能用于新增教学引用", 409,
                                     "teaching_reference_inactive")
    return OfferingReference(
        offering_id=offering.id, class_id=class_id, course_id=course_id,
        class_major_id=class_major_id, calendar=calendar, purpose=purpose,
        can_use_for_new_reference=purpose == "new_use", warnings=tuple(warnings),
    )


async def read_offering_teachers_at(
    session, *, current_user: AuthenticatedUser, permission_key: str,
    org_id: UUID, business_date: date, offering_ids: list[UUID],
) -> list[TeachingReference]:
    """调用者须提供同租户会话/事务；只读，不提交、不flush、不建立会话。

    权限键由可信调用动作固定，不能从HTTP请求透传。返回当前授权范围内的
    当日关系；无任课时为空。停用教师仍保留历史引用并提示，不认可其新任用。
    """
    await require_plugin_enabled("edu")(current_user)
    if permission_key not in READ_PERMISSIONS or permission_key not in current_user.permissions:
        raise _denied()
    if get_tenant_schema() != current_user.tenant_schema:
        raise _denied()
    if type(business_date) is not date or not isinstance(org_id, UUID):
        raise TeachingReferenceError("请提供业务日期和组织UUID", 422, "invalid_payload")
    if len(offering_ids) > MAX_OFFERINGS or any(not isinstance(value, UUID) for value in offering_ids):
        raise TeachingReferenceError("每次最多查询200个开课UUID", 422, "invalid_payload")
    try:
        for table in (EduCourseOffering, EduOfferingTeacher, EduTeacher):
            condition = table_scope_condition(table, current_user, permission_key)
            if condition is not None and condition.compare(false()):
                raise _denied()
    except TeachingReferenceError:
        raise
    except AppException as exc:
        raise _denied() from exc
    try:
        ensure_org_access(current_user, org_id, permission_key)
    except AppException as exc:
        raise _unavailable() from exc
    ids = set(offering_ids)
    if not ids:
        return []
    # 不让只读引用查询意外flush调用者尚未保存的对象。
    with session.no_autoflush:
        if await repository.offering_ids(session, current_user, permission_key, org_id, ids) != ids:
            raise _unavailable()
        rows = await repository.relations(session, current_user, permission_key, org_id, ids, business_date)
        teacher_ids = {row.teacher_id for row in rows}
        teachers = await repository.teachers(session, current_user, permission_key, org_id, teacher_ids)
    if set(teachers) != teacher_ids:
        raise _unavailable()
    seen = set()
    result = []
    for row in rows:
        key = (row.offering_id, row.teacher_id, row.teacher_role_code)
        if key in seen:
            raise TeachingReferenceError("同一教师的任课角色有效期重叠，请先核对关系", 409, "overlap")
        seen.add(key)
        result.append(TeachingReference(
            relation_id=row.id, offering_id=row.offering_id, teacher_id=row.teacher_id,
            teacher_role_code=row.teacher_role_code, valid_from=row.valid_from, valid_to=row.valid_to,
            warnings=() if teachers[row.teacher_id] else ("teacher_inactive",),
        ))
    return result
