"""画像事实卡片的只读查询契约。

先按画像权限确定教师，再只读该教师同组织的资料、任职和已确认业务记录。
不读取画像评分快照，不修改人事、主数据或教学记录，不向 AI 提供联系方式。
"""

from datetime import date
from uuid import UUID

from sqlalchemy import func, or_
from sqlmodel import select

from app.auth.scope_filters import require_department_id, resolve_effective_data_scope, scoped_conditions
from app.framework.datetime_local import local_now
from app.modules.department.models import SysDepartment
from app.modules.hr.models import HrEmployee, HrPositionAssignment
from app.modules.masterdata.models import MdParty, MdPerson, MdPersonContact

from .duty_repository import dictionaries
from .lesson_evaluation_models import EduLessonEvaluationAssignment, EduLessonEvaluationTask
from .lesson_plan_models import EduLessonPlanCheckTask, EduLessonPlanRequirement
from .models import (
    EduAcademicYear, EduClass, EduClassHeadTeacher, EduCourse,
    EduCourseOffering, EduOfferingTeacher, EduTeacher, EduTerm,
)

VIEW = "education:portrait:view"
SUMMARY = "education:portrait:summary"


def teacher_statement(user, teacher_id: UUID | None = None, *, own: bool = False, permission=SUMMARY):
    stmt = select(EduTeacher).join(MdPerson, MdPerson.party_id == EduTeacher.party_id).join(
        MdParty, MdParty.id == MdPerson.party_id,
    ).where(EduTeacher.deleted_at.is_(None), MdPerson.deleted_at.is_(None), MdParty.deleted_at.is_(None))
    if own:
        stmt = stmt.where(MdPerson.user_id == user.user_id)
    else:
        scope = resolve_effective_data_scope(user, permission)
        stmt = stmt.where(*scoped_conditions(
            EduTeacher, user, permission, data_scope="organization" if scope == "self" else None,
        ))
        if scope == "self":
            stmt = stmt.where(MdPerson.user_id == user.user_id)
        if scope == "department":
            # EduTeacher 没有 department_id，不能沿用通用条件退化成整组织查询。
            today = local_now().date()
            stmt = stmt.where(EduTeacher.employee_id.in_(select(HrPositionAssignment.employee_id).where(
                HrPositionAssignment.department_id == require_department_id(user),
                HrPositionAssignment.is_primary.is_(True), HrPositionAssignment.valid_from <= today,
                HrPositionAssignment.org_id == EduTeacher.org_id,
                or_(HrPositionAssignment.valid_to.is_(None), HrPositionAssignment.valid_to > today),
            )))
    if teacher_id is not None:
        stmt = stmt.where(EduTeacher.id == teacher_id)
    return stmt.order_by(EduTeacher.teacher_no)


async def teacher_for_user(session, user, teacher_id=None, *, own=False, permission=SUMMARY):
    return (await session.exec(teacher_statement(user, teacher_id, own=own, permission=permission))).first()


async def teacher_options(session, user):
    ids = teacher_statement(user).with_only_columns(EduTeacher.id).order_by(None)
    rows = (await session.exec(select(EduTeacher.id, EduTeacher.teacher_no, MdPerson.full_name).join(
        MdPerson, MdPerson.party_id == EduTeacher.party_id,
    ).where(EduTeacher.id.in_(ids)).order_by(EduTeacher.teacher_no))).all()
    return [{"id": str(identity), "teacher_no": number, "full_name": name} for identity, number, name in rows]


async def current_period(session, org_id):
    return (await session.exec(select(EduTerm, EduAcademicYear).join(
        EduAcademicYear, EduAcademicYear.id == EduTerm.academic_year_id,
    ).where(
        EduTerm.org_id == org_id, EduAcademicYear.org_id == org_id,
        EduTerm.is_current.is_(True), EduTerm.is_active.is_(True),
        EduTerm.deleted_at.is_(None), EduAcademicYear.deleted_at.is_(None),
    ).order_by(EduTerm.start_date.desc()))).first()


async def profile(session, teacher, user, today: date, term):
    person = await session.get(MdPerson, teacher.party_id)
    employee = (await session.exec(select(HrEmployee).where(
        HrEmployee.id == teacher.employee_id, HrEmployee.party_id == teacher.party_id,
        HrEmployee.org_id == teacher.org_id, HrEmployee.deleted_at.is_(None),
    ))).first() if teacher.employee_id else None
    department = None
    if employee:
        department = (await session.exec(select(SysDepartment.department_name).join(
            HrPositionAssignment, HrPositionAssignment.department_id == SysDepartment.id,
        ).where(
            HrPositionAssignment.employee_id == employee.id, HrPositionAssignment.org_id == teacher.org_id,
            HrPositionAssignment.is_primary.is_(True), HrPositionAssignment.valid_from <= today,
            or_(HrPositionAssignment.valid_to.is_(None), HrPositionAssignment.valid_to > today),
            SysDepartment.org_id == teacher.org_id, SysDepartment.deleted_at.is_(None),
        ).order_by(HrPositionAssignment.valid_from.desc()))).first()
    classes = (await session.exec(select(EduClass.class_name).join(
        EduClassHeadTeacher, EduClassHeadTeacher.class_id == EduClass.id,
    ).where(
        EduClassHeadTeacher.teacher_id == teacher.id, EduClassHeadTeacher.org_id == teacher.org_id,
        EduClassHeadTeacher.valid_from <= today,
        or_(EduClassHeadTeacher.valid_to.is_(None), EduClassHeadTeacher.valid_to > today),
        EduClass.org_id == teacher.org_id, EduClass.deleted_at.is_(None), EduClass.is_active.is_(True),
    ).distinct().order_by(EduClass.class_name))).all()
    courses = []
    if term:
        courses = (await session.exec(select(EduCourse.course_name).join(
            EduCourseOffering, EduCourseOffering.course_id == EduCourse.id,
        ).join(EduOfferingTeacher, EduOfferingTeacher.offering_id == EduCourseOffering.id).where(
            EduOfferingTeacher.teacher_id == teacher.id, EduOfferingTeacher.org_id == teacher.org_id,
            EduOfferingTeacher.valid_from <= today,
            or_(EduOfferingTeacher.valid_to.is_(None), EduOfferingTeacher.valid_to > today),
            EduCourseOffering.org_id == teacher.org_id, EduCourseOffering.term_id == term.id,
            # 开课计划无软删除字段，沿用正式排课的停用状态过滤；课程本体仍过滤软删除。
            EduCourseOffering.status_code != "disabled", EduCourse.org_id == teacher.org_id,
            EduCourse.deleted_at.is_(None),
        ).distinct().order_by(EduCourse.course_name))).all()
    # 画像授权不等于联系方式授权：本人可查看；教务查看他人还须有该教师的基础资料查询范围。
    contact_allowed = person.user_id == user.user_id
    if not contact_allowed and "education:list" in user.permissions:
        contact_allowed = (await session.exec(teacher_statement(
            user, teacher.id, permission="education:list",
        ))).first() is not None
    contact = None
    if contact_allowed:
        contact = (await session.exec(select(MdPersonContact.contact_value).where(
            MdPersonContact.party_id == teacher.party_id, MdPersonContact.contact_type_code == "mobile",
            MdPersonContact.is_primary.is_(True), MdPersonContact.deleted_at.is_(None),
        ).order_by(MdPersonContact.updated_at.desc(), MdPersonContact.id))).first()
    labels = {}
    for code in ("hr_employment_status", "hr_title_level", "hr_education_level", "edu_teacher_type"):
        labels[code] = {item["value"]: item["label"] for item in await dictionaries(session, code)}
    return {
        "id": str(teacher.id), "teacher_no": teacher.teacher_no, "full_name": person.full_name,
        "department_name": department, "hire_date": employee.hire_date if employee else None,
        "employment_status_name": labels["hr_employment_status"].get(employee.employment_status_code) if employee else None,
        "is_active": teacher.is_active,
        "title_name": labels["hr_title_level"].get(employee.title_level_code) if employee else None,
        "education_name": labels["hr_education_level"].get(employee.highest_education_code) if employee else None,
        "teacher_type_name": labels["edu_teacher_type"].get(teacher.teacher_type_code),
        "head_teacher_classes": list(classes), "courses": list(courses),
        "mobile": contact, "contact_status": "ready" if contact else "missing" if contact_allowed else "restricted",
    }


async def classroom_statistics(session, teacher, term):
    return await classroom_statistics_between(session, teacher, term.start_date, term.end_date)


async def classroom_statistics_between(session, teacher, start, end):
    # 与 metrics._classroom 相同的确认关口；数量为评课记录数，均分采用原始总分。
    return (await session.exec(select(
        func.avg(EduLessonEvaluationAssignment.total_score), func.count(EduLessonEvaluationAssignment.id),
    ).join(EduLessonEvaluationTask, EduLessonEvaluationTask.id == EduLessonEvaluationAssignment.task_id).where(
        EduLessonEvaluationTask.teacher_id == teacher.id, EduLessonEvaluationTask.org_id == teacher.org_id,
        EduLessonEvaluationAssignment.org_id == teacher.org_id,
        EduLessonEvaluationTask.status_code == "approved", EduLessonEvaluationAssignment.status_code == "approved",
        EduLessonEvaluationAssignment.total_score.is_not(None),
        EduLessonEvaluationTask.scheduled_date >= start,
        EduLessonEvaluationTask.scheduled_date <= end,
    ))).one()


async def lesson_plan_statistics(session, teacher, term):
    return await lesson_plan_statistics_between(session, teacher, term.start_date, term.end_date)


async def lesson_plan_statistics_between(session, teacher, start, end, *, due_at=None):
    # 与 metrics._lesson_plan 一致：已发布/已截止任务中的已提交 / 应交；不统计草稿或软删除任务。
    statement = select(EduLessonPlanRequirement.status_code, func.count()).join(
        EduLessonPlanCheckTask, EduLessonPlanCheckTask.id == EduLessonPlanRequirement.task_id,
    ).where(
        EduLessonPlanRequirement.teacher_id == teacher.id, EduLessonPlanRequirement.org_id == teacher.org_id,
        EduLessonPlanCheckTask.org_id == teacher.org_id, EduLessonPlanCheckTask.deleted_at.is_(None),
        EduLessonPlanCheckTask.status_code.in_(["published", "closed"]),
        EduLessonPlanRequirement.lesson_date >= start,
        EduLessonPlanRequirement.lesson_date <= end,
    ).group_by(EduLessonPlanRequirement.status_code)
    if due_at is not None:
        statement = statement.where(or_(
            EduLessonPlanCheckTask.status_code == "closed", EduLessonPlanCheckTask.deadline_at <= due_at,
        ))
    rows = (await session.exec(statement)).all()
    return {status: count for status, count in rows}
