from app.core.exceptions import AppException
from app.framework.db.session import get_session_context
from . import repository as repo

class LedgerService:
    async def options(self,user,action,mobile=False):
        async with get_session_context() as session:
            await repo.actor(session,user,mobile)
            return await repo.options(session,user,action)

    async def listing(self,user,params,mobile=False):
        async with get_session_context() as session:
            await repo.actor(session,user,mobile)
            return await repo.listing(session,user,params)

    async def detail(self,user,rid,mobile=False):
        async with get_session_context() as session:
            await repo.actor(session,user,mobile)
            return repo.item(await repo.require_record(session,rid,user,"detail"))

    async def save(self,user,body,rid=None,mobile=False):
        async with get_session_context() as session, session.begin():
            recorder=await repo.actor(session,user,mobile)
            action="update" if rid else "create"
            row=await repo.require_record(session,rid,user,action,lock=True) if rid else None
            if row and row.version!=body.expected_version: raise AppException("记录已修改，请刷新后重试",409)
            if not row and body.expected_version is not None: raise AppException("新增记录不能携带旧记录版本",422)
            if row and row.request_id!=body.request_id: raise AppException("登记标识不匹配，请刷新记录",409)
            cls=await repo.require_class(session,body.class_id,user,action)
            if row and row.class_id == body.class_id and row.date == body.date:
                ids,names=[row.teacher_id],row.teacher
            else:
                ids,names=await repo.teachers(session,cls,body.date)
            row=await repo.persist(session,user,body,cls,ids,names,recorder,"mobile" if mobile else "pc",row)
            return repo.item(row)

    async def delete(self,user,rid,version,mobile=False):
        async with get_session_context() as session, session.begin():
            await repo.actor(session,user,mobile)
            row=await repo.require_record(session,rid,user,"delete",lock=True)
            if row.version!=version: raise AppException("记录已修改，请刷新后重试",409)
            await repo.remove(session,row,user);return {"id":str(rid)}

service=LedgerService()
