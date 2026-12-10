"""各业务独立授权的最小学生选择器，避免依赖学生档案查询权限。"""
from sqlalchemy import or_
from sqlmodel import select
from app.auth.scope_filters import scoped_conditions
from app.modules.masterdata.models import MdPerson
from .models import EduStudent


async def student_options(session, user, permission, keyword="", org_id=None):
    stmt = select(EduStudent, MdPerson.full_name).join(MdPerson, MdPerson.party_id == EduStudent.party_id).where(
        *scoped_conditions(EduStudent, user, permission), MdPerson.deleted_at.is_(None))
    if keyword:
        stmt = stmt.where(or_(EduStudent.student_no.ilike(f"%{keyword}%"), MdPerson.full_name.ilike(f"%{keyword}%")))
    if org_id:
        stmt = stmt.where(EduStudent.org_id == org_id)
    rows = (await session.exec(stmt.order_by(EduStudent.student_no, EduStudent.id).limit(50))).all()
    return [{"id": str(s.id), "party_id": str(s.party_id), "org_id": str(s.org_id),
             "student_no": s.student_no, "full_name": name} for s, name in rows]
