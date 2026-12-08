"""当前人员教育身份与有效关联；不接受客户端学生或租户标识。"""
from sqlalchemy import func, or_, select
from sqlmodel import select as select_model

from app.auth.scope_filters import org_column_scope_condition
from app.framework.datetime_local import local_now
from app.modules.masterdata.models import MdPerson

from .models import (
    EduClass, EduClassHeadTeacher, EduClassMember, EduGuardian, EduStudent, EduStudentGuardian, EduTeacher,
)
from .scope import _open, own_student_ids


async def timetable_class(session, user, class_no):
    """按有效学籍、监护或班主任关系定位班级，组织来自班级自身。"""
    from .scope import own_class_ids, head_teacher_class_ids
    return (await session.exec(select(EduClass).where(
        EduClass.class_no == class_no, EduClass.deleted_at.is_(None), EduClass.is_active.is_(True),
        or_(EduClass.id.in_(own_class_ids(user)), EduClass.id.in_(head_teacher_class_ids(user)))
    ))).scalar_one_or_none()


async def self_context(session, user):
    if user.party_id is None:
        return {"students": [], "teacher": None, "homeroom_classes": []}
    students = (await session.exec(
        select(EduStudent, MdPerson.full_name, EduClass.class_no, EduClass.class_name)
        .join(MdPerson, (MdPerson.party_id == EduStudent.party_id) & MdPerson.deleted_at.is_(None))
        .outerjoin(EduClassMember, (EduClassMember.student_id == EduStudent.id) & _open(EduClassMember))
        .outerjoin(EduClass, (EduClass.id == EduClassMember.class_id) & EduClass.deleted_at.is_(None) & EduClass.is_active.is_(True))
        .where(EduStudent.id.in_(own_student_ids(user)), EduStudent.deleted_at.is_(None))
        .order_by(EduStudent.id, EduClassMember.valid_from.desc()).limit(100)
    )).all()
    unique = {}
    for student, full_name, class_no, class_name in students:
        unique.setdefault(student.id, {"student_id": str(student.id), "student_no": student.student_no,
            "full_name": full_name, "class_no": class_no, "class_name": class_name,
            "is_self": student.party_id == user.party_id})
    teacher = (await session.exec(select(EduTeacher).where(
        EduTeacher.party_id == user.party_id, EduTeacher.deleted_at.is_(None), EduTeacher.is_active.is_(True)
    ).order_by(EduTeacher.id).limit(1))).scalar_one_or_none()
    classes = []
    if teacher:
        classes = (await session.exec(select(EduClass).join(EduClassHeadTeacher, EduClassHeadTeacher.class_id == EduClass.id)
            .where(EduClassHeadTeacher.teacher_id == teacher.id, _open(EduClassHeadTeacher),
                EduClass.deleted_at.is_(None), EduClass.is_active.is_(True)).order_by(EduClass.class_no).limit(100))).scalars().all()
    return {"students": list(unique.values()),
        "teacher": {"teacher_id": str(teacher.id), "teacher_no": teacher.teacher_no} if teacher else None,
        "homeroom_classes": [{"class_id": str(c.id), "class_no": c.class_no, "class_name": c.class_name} for c in classes]}


def mobile_student_query(user, permission):
    day = local_now().date()
    homeroom = (
        select_model(EduClassMember.id)
        .join(EduClass, EduClass.id == EduClassMember.class_id)
        .join(EduClassHeadTeacher, EduClassHeadTeacher.class_id == EduClass.id)
        .join(EduTeacher, EduTeacher.id == EduClassHeadTeacher.teacher_id)
        .where(EduClassMember.student_id == EduStudent.id, EduClassMember.org_id == EduStudent.org_id,
               EduClass.org_id == EduStudent.org_id, EduClass.deleted_at.is_(None),
               EduClassHeadTeacher.org_id == EduStudent.org_id, EduTeacher.org_id == EduStudent.org_id,
               EduTeacher.party_id == user.party_id, EduTeacher.is_active.is_(True), EduTeacher.deleted_at.is_(None),
               _open(EduClassMember, day), _open(EduClassHeadTeacher, day))
        .correlate(EduStudent).exists()
    )
    ward = (
        select_model(EduStudentGuardian.id).join(EduGuardian, EduGuardian.id == EduStudentGuardian.guardian_id)
        .where(EduStudentGuardian.student_party_id == EduStudent.party_id,
               EduStudentGuardian.org_id == EduStudent.org_id, EduGuardian.org_id == EduStudent.org_id,
               EduGuardian.party_id == user.party_id, EduGuardian.deleted_at.is_(None),
               _open(EduStudentGuardian, day))
        .correlate(EduStudent).exists()
    )
    stmt = select_model(EduStudent, MdPerson.full_name, homeroom.label("is_homeroom")).join(
        MdPerson, MdPerson.party_id == EduStudent.party_id,
    ).where(EduStudent.deleted_at.is_(None), MdPerson.deleted_at.is_(None))
    if user.party_id is None:
        return stmt.where(False)
    org_scope = org_column_scope_condition(EduStudent.org_id, user, permission)
    if org_scope is not None:
        stmt = stmt.where(org_scope)
    return stmt.where(or_(EduStudent.party_id == user.party_id, ward, homeroom))


async def mobile_students(session, user, permission, keyword, page, page_size):
    stmt = mobile_student_query(user, permission)
    eligible = stmt.subquery()
    can_search = (await session.exec(select_model(select_model(eligible.c.is_homeroom)
        .where(eligible.c.is_homeroom).exists()))).one()
    if keyword and can_search:
        stmt = stmt.where(or_(MdPerson.full_name.icontains(keyword, autoescape=True),
                              EduStudent.student_no.icontains(keyword, autoescape=True)))
    total = (await session.exec(select_model(func.count()).select_from(stmt.subquery()))).one()
    rows = (await session.exec(stmt.order_by(MdPerson.full_name, EduStudent.id)
        .offset((page - 1) * page_size).limit(page_size))).all()
    return rows, total, can_search
