"""Access active guardian identities and their linked students."""

from uuid import UUID

from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

from app.modules.masterdata.models import MdPerson

from .models import EduGuardian, EduStudent, EduStudentGuardian
from .repository import open_condition


class GuardianRepository:
    async def guardian_of_user(self, session: AsyncSession, user_id: UUID) -> EduGuardian | None:
        return (
            await session.exec(
                select(EduGuardian)
                .join(MdPerson, MdPerson.party_id == EduGuardian.party_id)
                .where(MdPerson.user_id == user_id, EduGuardian.deleted_at.is_(None))
            )
        ).first()

    async def wards(self, session: AsyncSession, guardian_id: UUID) -> list[tuple[EduStudentGuardian, EduStudent]]:
        return list(
            (
                await session.exec(
                    select(EduStudentGuardian, EduStudent)
                    .join(EduStudent, EduStudent.party_id == EduStudentGuardian.student_party_id)
                    .where(
                        EduStudentGuardian.guardian_id == guardian_id,
                        open_condition(EduStudentGuardian),
                        EduStudent.deleted_at.is_(None),
                    )
                )
            ).all()
        )


guardian_repository = GuardianRepository()
