"""查询已通过业务范围校验的学生所绑定的账号头像。"""

from sqlmodel import select

from app.modules.masterdata.models import MdPerson
from app.modules.user_profile.avatar_service import service as avatars
from app.modules.user_profile.models import SysUser

from .models import EduStudent


async def student_avatar_urls(session, student_ids):
    if not student_ids:
        return {}
    statement = (
        select(EduStudent.id, SysUser.id, SysUser.avatar_url)
        .select_from(EduStudent)
        .join(MdPerson, MdPerson.party_id == EduStudent.party_id)
        .join(SysUser, SysUser.id == MdPerson.user_id)
        .where(
            EduStudent.id.in_(student_ids),
            EduStudent.deleted_at.is_(None),
            MdPerson.deleted_at.is_(None),
            SysUser.deleted_at.is_(None),
        )
    )
    rows = (await session.exec(statement)).all()
    urls = await avatars.urls_for_users(session, {user_id: legacy for _, user_id, legacy in rows})
    return {student_id: urls[user_id] for student_id, user_id, _ in rows}
