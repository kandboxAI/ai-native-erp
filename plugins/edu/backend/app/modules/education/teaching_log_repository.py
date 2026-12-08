from sqlalchemy import func,or_
from sqlmodel import select
from app.auth.scope_filters import resolve_effective_data_scope,org_column_scope_condition,scoped_conditions
from .teaching_log_models import EduTeachingLog as Log,EduTeachingLogRevision as Revision

def filters(user):
    permission='teaching_log:view'
    if resolve_effective_data_scope(user,permission) in {'self','related'}:
        org=org_column_scope_condition(Log.org_id,user,permission)
        return [Log.teacher_user_id==user.user_id,*([org] if org is not None else [])]
    return scoped_conditions(Log,user,permission)

class TeachingLogRepository:
    async def available(self,session):
        from sqlalchemy import inspect
        from app.framework.db.tenant import get_tenant_schema
        def check(sync):
            conn=sync.connection();schema=get_tenant_schema() if conn.dialect.name=='postgresql' else None
            return all(inspect(conn).has_table(name,schema=schema) for name in (Log.__tablename__,Revision.__tablename__))
        return await session.run_sync(check)
    async def list(self,session,user,page,page_size,day=None,keyword=''):
        statement=select(Log,Revision).join(Revision,(Revision.log_id==Log.id)&(Revision.revision_no==Log.version_no)&(Revision.org_id==Log.org_id)).where(*filters(user))
        if day:statement=statement.where(Log.lesson_date==day)
        if keyword:
            pattern='%'+keyword.replace('\\','\\\\').replace('%','\\%').replace('_','\\_')+'%'
            statement=statement.where(or_(*(c.ilike(pattern,escape='\\') for c in (Log.course_name_snapshot,Log.class_name_snapshot,Log.teacher_name_snapshot))))
        total=(await session.exec(select(func.count()).select_from(statement.subquery()))).one()
        rows=(await session.exec(statement.order_by(Log.lesson_date.desc(),Log.created_at.desc()).offset((page-1)*page_size).limit(page_size))).all()
        return rows,total
    async def get(self,session,user,id,lock=False):
        statement=select(Log).where(Log.id==id,*filters(user))
        if lock:statement=statement.with_for_update()
        return (await session.exec(statement)).one_or_none()
    async def revisions(self,session,log):
        rows=(await session.exec(select(Revision).where(Revision.log_id==log.id,Revision.org_id==log.org_id).order_by(Revision.revision_no.desc()).limit(1001))).all()
        if len(rows)>1000:
            from app.core.exceptions import AppException
            raise AppException('课堂日志修订数量超过查看上限，请联系管理员导出核对',409)
        return rows
    async def add(self,session,row):
        session.add(row);await session.flush();return row
    async def find_lesson(self,session,org_id,teacher_id,key):
        return (await session.exec(select(Log).where(Log.org_id==org_id,Log.teacher_id==teacher_id,Log.lesson_key==key))).one_or_none()
repository=TeachingLogRepository()
