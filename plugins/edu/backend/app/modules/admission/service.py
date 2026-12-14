from app.framework.crud.service import CrudService
from app.framework.db.session import get_session_context

from .repository import repository


async def has_academic_year_reference(session, year_id):
    """供EDU在已鉴权且已锁定的学年删除事务中检查历史引用；只返回布尔值。"""
    from .repository import has_academic_year_reference as has_reference
    return await has_reference(session, year_id)

class TeacherService(CrudService):
    async def options(self, current_user):
        return await self._call("options", current_user)

    async def account_options(self, current_user, org_id, keyword):
        return await self._call("account_options", current_user, org_id, keyword)

    async def bind_account(self, item_id, body, current_user):
        return await self._call("bind_account", item_id, body, current_user)


service = TeacherService(repository=repository, session_getter=get_session_context)
