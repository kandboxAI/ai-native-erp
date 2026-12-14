"""本人申领路径的教育身份契约：只返回分类，不发布教师、人员或班级目录。"""
from sqlalchemy import or_
from sqlmodel import select

from app.framework.datetime_local import local_now
from app.modules.masterdata.models import MdPerson
from .models import EduTeacher, EduClassHeadTeacher


async def applicant_type(session, user):
    teachers = list((await session.exec(select(EduTeacher).join(MdPerson, MdPerson.party_id == EduTeacher.party_id).where(
        MdPerson.user_id == user.user_id, MdPerson.deleted_at.is_(None),
        EduTeacher.deleted_at.is_(None), EduTeacher.is_active.is_(True),
    ))).all())
    if not teachers:
        return None
    if any(teacher.is_head_teacher for teacher in teachers):
        return "edu_head_teacher"
    today = local_now().date()
    head = (await session.exec(select(EduClassHeadTeacher.id).where(
        EduClassHeadTeacher.teacher_id.in_([teacher.id for teacher in teachers]),
        EduClassHeadTeacher.valid_from <= today,
        or_(EduClassHeadTeacher.valid_to.is_(None), EduClassHeadTeacher.valid_to > today),
    ).limit(1))).first()
    return "edu_head_teacher" if head else "edu_teacher"
