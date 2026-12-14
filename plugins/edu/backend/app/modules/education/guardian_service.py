"""Query the current guardian’s linked students."""

from typing import Any

from app.auth.schemas import AuthenticatedUser
from app.framework.db.session import get_session_context

from .guardian_repository import guardian_repository
from .repository import persons_by_party


class GuardianService:
    async def my_wards(self, current_user: AuthenticatedUser) -> dict[str, Any]:
        """家长端：本人监护的学生（按监护关系，不按角色）。"""
        if not current_user.is_guardian:
            return {"list": []}
        async with get_session_context() as session:
            guardian = await guardian_repository.guardian_of_user(session, current_user.user_id)
            if guardian is None:
                return {"list": []}
            rows = await guardian_repository.wards(session, guardian.id)
            persons = await persons_by_party(session, {student.party_id for _, student in rows})
        return {
            "list": [
                {
                    "student_id": str(student.id),
                    "student_no": student.student_no,
                    "full_name": persons[student.party_id].full_name if student.party_id in persons else None,
                    "relation_code": link.relation_code,
                }
                for link, student in rows
            ]
        }


guardian_service = GuardianService()
