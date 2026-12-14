from app.framework.db.session import get_session_context
from . import application_repository as repository


async def call(method, *args, write=False):
    async with get_session_context() as session:
        result = await getattr(repository, method)(session, *args)
        if write:
            await session.commit()
        return result
