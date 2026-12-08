from app.framework.db.session import get_session_context
from . import repository


class ReportService:
    async def call(self, method, user, *args, write=False, **kwargs):
        async with get_session_context() as session:
            result = await getattr(repository, method)(session, *args, user=user, **kwargs)
            if write:
                await session.commit()
            return result


service = ReportService()
