"""教学引用只读查询；所有查询使用调用动作的当前数据范围。"""

from datetime import date
from uuid import UUID

from sqlmodel import select

from app.auth.scope_filters import scoped_conditions

from .models import (EduAcademicYear, EduClass, EduClassMajor, EduCourse,
                     EduCourseOffering, EduOfferingTeacher, EduTeacher, EduTeacherCourse, EduTerm,
                     EduScheduleEntry, EduSchedulePlan)
from .repository import open_condition


class TeachingReferenceRepository:
    async def schedule_entries(self, session, user, permission, org_id, offering_id, limit):
        statement = select(EduScheduleEntry.id, EduScheduleEntry.plan_id).where(
            EduScheduleEntry.offering_id == offering_id, EduScheduleEntry.org_id == org_id,
            *scoped_conditions(EduScheduleEntry, user, permission),
        ).order_by(EduScheduleEntry.id).limit(limit)
        return (await session.exec(statement)).all()

    async def schedule_plans(self, session, user, permission, org_id, ids):
        if not ids:
            return {}
        statement = select(
            EduSchedulePlan.id, EduSchedulePlan.term_id, EduSchedulePlan.status_code,
        ).where(
            EduSchedulePlan.id.in_(ids), EduSchedulePlan.org_id == org_id,
            *scoped_conditions(EduSchedulePlan, user, permission),
        )
        return {row.id: row for row in (await session.exec(statement)).all()}

    async def teacher_appointment_identity(self, session, user, permission, org_id, teacher_id):
        statement = select(
            EduTeacher.teacher_type_code, EduTeacher.party_id, EduTeacher.employee_id,
            EduTeacher.is_active,
        ).where(
            EduTeacher.id == teacher_id, EduTeacher.org_id == org_id,
            *scoped_conditions(EduTeacher, user, permission),
        )
        return (await session.exec(statement)).one_or_none()

    async def teacher_capabilities(self, session, user, permission, org_id, teacher_id, course_id):
        statement = select(EduTeacherCourse.id, EduTeacherCourse.capability_code).where(
            EduTeacherCourse.teacher_id == teacher_id, EduTeacherCourse.course_id == course_id,
            EduTeacherCourse.org_id == org_id,
            *scoped_conditions(EduTeacherCourse, user, permission),
        )
        return (await session.exec(statement)).all()

    async def offering(self, session, user, permission, org_id, offering_id):
        statement = select(
            EduCourseOffering.id, EduCourseOffering.term_id, EduCourseOffering.class_id,
            EduCourseOffering.course_id, EduCourseOffering.class_major_id,
        ).where(
            EduCourseOffering.id == offering_id, EduCourseOffering.org_id == org_id,
            *scoped_conditions(EduCourseOffering, user, permission),
        )
        return (await session.exec(statement)).one_or_none()

    async def course(self, session, user, permission, org_id, course_id):
        statement = select(EduCourse.id, EduCourse.is_active).where(
            EduCourse.id == course_id, EduCourse.org_id == org_id,
            *scoped_conditions(EduCourse, user, permission),
        )
        return (await session.exec(statement)).one_or_none()

    async def school_class(self, session, user, permission, org_id, class_id):
        statement = select(EduClass.id, EduClass.is_active).where(
            EduClass.id == class_id, EduClass.org_id == org_id,
            *scoped_conditions(EduClass, user, permission),
        )
        return (await session.exec(statement)).one_or_none()

    async def class_major(self, session, user, permission, org_id, class_major_id):
        statement = select(EduClassMajor.id, EduClassMajor.class_id).where(
            EduClassMajor.id == class_major_id, EduClassMajor.org_id == org_id,
            *scoped_conditions(EduClassMajor, user, permission),
        )
        return (await session.exec(statement)).one_or_none()

    async def academic_year(self, session, user, permission, org_id, year_id):
        statement = select(
            EduAcademicYear.id, EduAcademicYear.start_date, EduAcademicYear.end_date,
        ).where(
            EduAcademicYear.id == year_id, EduAcademicYear.org_id == org_id,
            *scoped_conditions(EduAcademicYear, user, permission),
        )
        return (await session.exec(statement)).one_or_none()

    async def term(self, session, user, permission, org_id, term_id):
        statement = select(
            EduTerm.id, EduTerm.academic_year_id, EduTerm.start_date, EduTerm.end_date,
            EduTerm.teaching_weeks, EduTerm.is_active,
        ).where(
            EduTerm.id == term_id, EduTerm.org_id == org_id,
            *scoped_conditions(EduTerm, user, permission),
        )
        return (await session.exec(statement)).one_or_none()

    async def offering_ids(self, session, user, permission, org_id, ids):
        statement = select(EduCourseOffering.id).where(
            EduCourseOffering.id.in_(ids), EduCourseOffering.org_id == org_id,
            *scoped_conditions(EduCourseOffering, user, permission),
        )
        return set((await session.exec(statement)).all())

    async def relations(self, session, user, permission, org_id, ids, business_date: date):
        statement = select(
            EduOfferingTeacher.id, EduOfferingTeacher.offering_id,
            EduOfferingTeacher.teacher_id, EduOfferingTeacher.teacher_role_code,
            EduOfferingTeacher.valid_from, EduOfferingTeacher.valid_to,
        ).where(
            EduOfferingTeacher.offering_id.in_(ids), EduOfferingTeacher.org_id == org_id,
            open_condition(EduOfferingTeacher, business_date),
            *scoped_conditions(EduOfferingTeacher, user, permission),
        ).order_by(EduOfferingTeacher.offering_id, EduOfferingTeacher.teacher_role_code,
                   EduOfferingTeacher.teacher_id, EduOfferingTeacher.id)
        return (await session.exec(statement)).all()

    async def teachers(self, session, user, permission, org_id, ids: set[UUID]):
        if not ids:
            return {}
        statement = select(EduTeacher.id, EduTeacher.is_active).where(
            EduTeacher.id.in_(ids), EduTeacher.org_id == org_id,
            *scoped_conditions(EduTeacher, user, permission),
        )
        return dict((await session.exec(statement)).all())


repository = TeachingReferenceRepository()
