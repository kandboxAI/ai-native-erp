"""检查表仅读取授权班级、学年、学期和课表元数据，不读取现场检查记录。"""
from sqlmodel import select
from app.auth.scope_filters import scoped_conditions
from app.modules.organization.models import SysOrg
from .models import EduClass, EduTerm, EduAcademicYear, EduTimeSlot, EduCourse

VIEW = "education:schedule:view"
EXPORT = "education:teaching-check:stats"

async def export_context(session, user, org_id, start, end):
    classes = list((await session.exec(select(EduClass).where(
        EduClass.org_id == org_id, *scoped_conditions(EduClass,user,VIEW),
        *scoped_conditions(EduClass,user,EXPORT),
    ).order_by(EduClass.cohort.desc(),EduClass.class_no))).all())
    terms = list((await session.exec(select(EduTerm,EduAcademicYear).join(
        EduAcademicYear,EduAcademicYear.id==EduTerm.academic_year_id).where(
        EduTerm.org_id==org_id,EduAcademicYear.org_id==org_id,
        EduTerm.deleted_at.is_(None),EduAcademicYear.deleted_at.is_(None),
        EduTerm.start_date<=end,EduTerm.end_date>=start,
    ))).all())
    slots = list((await session.exec(select(EduTimeSlot).where(
        EduTimeSlot.org_id==org_id,EduTimeSlot.deleted_at.is_(None),
        EduTimeSlot.is_active.is_(True),EduTimeSlot.is_shown_in_timetable.is_(True),
    ).order_by(EduTimeSlot.sort_no))).all())
    courses = (await session.exec(select(EduCourse.id,EduCourse.course_type_code).where(
        EduCourse.org_id==org_id,EduCourse.deleted_at.is_(None)))).all()
    school = (await session.exec(select(SysOrg.org_name).where(
        SysOrg.id==org_id,SysOrg.deleted_at.is_(None)))).first()
    return dict(classes=classes,terms=terms,slots=slots,course_types=dict(courses),school=school or "学校")
