from app.framework.db.session import get_session_context
from . import repository as repo

class PayrollService:
    async def options(self,user,action):
        async with get_session_context() as session:
            await repo.actor(session,user)
            return await repo.options(session,user,action)

    async def rules(self,user,org_id,action,category_code="full_time_first"):
        async with get_session_context() as session:
            await repo.actor(session,user)
            return await repo.read_rule(session,user,org_id,action,category_code)

    async def save_rules(self,user,body):
        async with get_session_context() as session, session.begin():
            await repo.actor(session,user)
            result=await repo.save_rule(session,user,body)
            return result

    async def generate(self,user,body):
        async with get_session_context() as session, session.begin():
            await repo.actor(session,user)
            result=await repo.generate(session,user,body)
            return result

    async def listing(self,user,params):
        async with get_session_context() as session, session.begin():
            await repo.snapshot(session)
            await repo.actor(session,user)
            return await repo.listing(session,user,params)

    async def detail(self,user,rid):
        async with get_session_context() as session:
            await repo.snapshot(session)
            await repo.actor(session,user)
            return await repo.detail(session,await repo.require_record(session,user,rid,"detail"))

    async def write(self,user,rid,body,action):
        async with get_session_context() as session, session.begin():
            await repo.actor(session,user)
            row=await repo.require_record(session,user,rid,action,lock=True)
            result=await (repo.update(session,row,user,body) if action=="update" else repo.recalculate(session,row,user,body))
            return result

service=PayrollService()
