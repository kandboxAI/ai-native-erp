"""本人岗位读取契约：按人员绑定、当前组织和有效期，仅返回班级/课程名称。"""
from sqlalchemy import or_, select

from app.modules.masterdata.models import MdPerson
from .models import (EduClass, EduClassHeadTeacher, EduCourse, EduCourseOffering,
                     EduOfferingTeacher, EduTeacher, EduTerm)


def effective(model, today):
    return (model.valid_from <= today, or_(model.valid_to.is_(None), model.valid_to > today))


async def current_assignments(session, user, today):
    # 明确读取契约：本人自查岗位说明，不要求拥有班级/人事列表查询权限。
    teacher_ids = select(EduTeacher.id).join(MdPerson, MdPerson.party_id == EduTeacher.party_id).where(
        MdPerson.user_id == user.user_id, MdPerson.deleted_at.is_(None),
        EduTeacher.org_id == user.org_id, EduTeacher.deleted_at.is_(None), EduTeacher.is_active.is_(True),
    )
    heads = (await session.execute(select(EduClass.class_name).join(
        EduClassHeadTeacher, EduClassHeadTeacher.class_id == EduClass.id,
    ).where(EduClassHeadTeacher.teacher_id.in_(teacher_ids),
            EduClassHeadTeacher.org_id == user.org_id, EduClass.org_id == user.org_id,
            EduClass.deleted_at.is_(None), EduClass.is_active.is_(True), *effective(EduClassHeadTeacher, today))
        .distinct().order_by(EduClass.class_name))).scalars().all()
    teaching = (await session.execute(select(EduClass.class_name, EduCourse.course_name).select_from(
        EduOfferingTeacher,
    ).join(EduCourseOffering, EduCourseOffering.id == EduOfferingTeacher.offering_id)
        .join(EduClass, EduClass.id == EduCourseOffering.class_id)
        .join(EduCourse, EduCourse.id == EduCourseOffering.course_id)
        .join(EduTerm, EduTerm.id == EduCourseOffering.term_id)
        .where(EduOfferingTeacher.teacher_id.in_(teacher_ids),
               EduOfferingTeacher.org_id == user.org_id, EduCourseOffering.org_id == user.org_id,
               EduClass.org_id == user.org_id, EduCourse.org_id == user.org_id, EduTerm.org_id == user.org_id,
               EduClass.deleted_at.is_(None), EduCourse.deleted_at.is_(None), EduTerm.deleted_at.is_(None),
               EduClass.is_active.is_(True), EduCourse.is_active.is_(True), EduTerm.is_active.is_(True),
               EduTerm.start_date <= today, EduTerm.end_date >= today,
               *effective(EduOfferingTeacher, today))
        .distinct().order_by(EduClass.class_name, EduCourse.course_name))).all()
    return list(heads), [f"{row[0]}：{row[1]}" for row in teaching]
