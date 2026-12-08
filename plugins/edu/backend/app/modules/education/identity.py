"""向 L1 认证登记教育身份标志：是否监护人、是否教师（在任）。"""

from uuid import UUID

from sqlalchemy import func, select
from sqlmodel.ext.asyncio.session import AsyncSession

from app.auth.identity_flags import register_identity_flag

from .models import EduGuardian, EduStudent, EduTeacher


async def _is_guardian(session: AsyncSession, party_id: UUID) -> bool:
    count = await session.scalar(select(func.count()).select_from(EduGuardian).where(
        EduGuardian.party_id == party_id, EduGuardian.deleted_at.is_(None),
    ))
    return bool(count)


async def _is_teacher(session: AsyncSession, party_id: UUID) -> bool:
    count = await session.scalar(select(func.count()).select_from(EduTeacher).where(
        EduTeacher.party_id == party_id, EduTeacher.deleted_at.is_(None),
    ))
    return bool(count)


async def _is_student(session: AsyncSession, party_id: UUID) -> bool:
    count = await session.scalar(select(func.count()).select_from(EduStudent).where(
        EduStudent.party_id == party_id,
        EduStudent.is_active.is_(True),
        EduStudent.deleted_at.is_(None),
    ))
    return bool(count)


register_identity_flag("guardian", _is_guardian)
register_identity_flag("teacher", _is_teacher)
register_identity_flag("student", _is_student)
