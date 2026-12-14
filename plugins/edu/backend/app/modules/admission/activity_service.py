from app.framework.db.session import get_session_context
from . import activity_repository as repository


async def call(method, *args, write=False, **kwargs):
    async with get_session_context() as session:
        result = await getattr(repository, method)(session, *args, **kwargs)
        if write:
            await session.commit()
        return result
