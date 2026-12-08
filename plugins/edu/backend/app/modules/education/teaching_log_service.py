from datetime import datetime
from uuid import UUID
from sqlalchemy.exc import IntegrityError
from app.core.exceptions import AppException
from app.auth.dependencies import require_plugin_enabled
from app.auth.scope_filters import resolve_effective_data_scope,ensure_org_access
from app.framework.db.session import get_session_context
from app.framework.db.tenant import get_tenant_schema
from app.framework.db.models import utc_now
from .teaching_log_repository import repository as repo
from .teaching_log_models import EduTeachingLog as Log,EduTeachingLogRevision as Revision
from .teaching_log_schemas import TeachingLogContent
from .teacher_lesson_calendar_service import finished_lesson_options, resolve_teaching_actor, teaching_actor_options, can_select_teacher
FIELDS=tuple(TeachingLogContent.model_fields)

async def authorize(user,write=False):
    await require_plugin_enabled('edu')(user)
    if get_tenant_schema()!=user.tenant_schema or 'teaching_log:view' not in user.permissions or (write and 'teaching_log:write' not in user.permissions):
        raise AppException('无权查看或填写课堂教学日志',403)
    resolve_effective_data_scope(user,'teaching_log:view')
    if write:resolve_effective_data_scope(user,'teaching_log:write')

async def ready(session):
    if not await repo.available(session):
        raise AppException('课堂教学日志尚未完成数据库升级，请联系管理员升级EDU后重试',409)

def item(log,revision):
    return dict(id=str(log.id),lesson_date=str(log.lesson_date),course_name=log.course_name_snapshot,
        counts_source_key='teacher_reported',
        class_name=log.class_name_snapshot,teacher_name=log.teacher_name_snapshot,
        teacher_user_id=str(log.teacher_user_id) if log.teacher_user_id else None,version_no=log.version_no,
        starts_at=log.starts_at_snapshot.isoformat(),ends_at=log.ends_at_snapshot.isoformat(),
        created_at=log.created_at.isoformat(),updated_at=log.updated_at.isoformat(),
        **{name:getattr(revision,name) for name in FIELDS})

class TeachingLogService:
    async def options(self,user):
        await authorize(user,True)
        async with get_session_context() as session:
            await ready(session)
            return await teaching_actor_options(session,user,'teaching_log:write')
    async def lessons(self,user,day,teacher_id=None):
        await authorize(user,True)
        async with get_session_context() as session:
            await ready(session)
            if teacher_id is None and can_select_teacher(user,'teaching_log:write'):
                return {'list':[]}
            return {'list':await finished_lesson_options(session,user=user,day=day,permission='teaching_log:write',**({'teacher_id':teacher_id} if teacher_id is not None else {}))}
    async def list(self,user,page,page_size,day=None,keyword=''):
        await authorize(user)
        async with get_session_context() as session:
            await ready(session);rows,total=await repo.list(session,user,page,page_size,day,keyword)
            return {'list':[item(a,b)|{'can_edit':(a.teacher_user_id==user.user_id or can_select_teacher(user,'teaching_log:write')) and 'teaching_log:write' in user.permissions} for a,b in rows],'total':total,'can_write':'teaching_log:write' in user.permissions}
    async def detail(self,user,id):
        await authorize(user)
        async with get_session_context() as session:
            await ready(session);log=await repo.get(session,user,id)
            if log is None:raise AppException('课堂教学日志不存在或无权查看',404)
            revisions=await repo.revisions(session,log)
            if not revisions:raise AppException('课堂日志缺少对应修订，请联系管理员核对',409)
            return item(log,revisions[0])|{'can_edit':(log.teacher_user_id==user.user_id or can_select_teacher(user,'teaching_log:write')) and 'teaching_log:write' in user.permissions,
                'history':[dict(revision_no=r.revision_no,change_reason=r.change_reason,created_at=r.created_at.isoformat(),created_by=str(r.created_by),**{name:getattr(r,name) for name in FIELDS}) for r in revisions]}
    async def create(self,user,payload):
        await authorize(user,True)
        try:
            async with get_session_context() as session,session.begin():
                await ready(session)
                from .homework_repository import homework_repository
                from .timetable_repository import timetable_repository
                identity=await resolve_teaching_actor(session,user,'teaching_log:write',payload.teacher_id)
                teacher,person=identity
                await timetable_repository.lock_terms_for_dates(session,teacher.org_id,payload.lesson_date,payload.lesson_date)
                lesson=next((r for r in await finished_lesson_options(session,user=user,day=payload.lesson_date,permission='teaching_log:write',**({'teacher_id':payload.teacher_id} if payload.teacher_id is not None else {})) if r['lesson_key']==payload.lesson_key),None)
                if not lesson:raise AppException('所选课次不存在、未结束或已调整，请重新选择本人课次',409)
                if await repo.find_lesson(session,teacher.org_id,teacher.id,payload.lesson_key):raise AppException('该课次已有课堂日志，请打开原记录修改，不能重复新增',409)
                context=await homework_repository.lesson_offering(session,UUID(lesson['offering_id']),teacher.org_id)
                if context is None:raise AppException('课次的课程或班级已不可用，请联系教务核对',409)
                offering,course,klass=context
                log=Log(org_id=teacher.org_id,teacher_id=teacher.id,teacher_user_id=getattr(person,'user_id',None) if payload.teacher_id else user.user_id,
                    entry_id=UUID(lesson['entry_id']),offering_id=offering.id,course_id=course.id,class_id=klass.id,
                    lesson_date=payload.lesson_date,lesson_key=payload.lesson_key,
                    starts_at_snapshot=datetime.fromisoformat(lesson['starts_at']),ends_at_snapshot=datetime.fromisoformat(lesson['ends_at']),
                    course_name_snapshot=course.course_name,class_name_snapshot=klass.class_name,teacher_name_snapshot=person.full_name,
                    created_by=user.user_id,updated_by=user.user_id)
                await repo.add(session,log)
                await repo.add(session,Revision(org_id=log.org_id,log_id=log.id,revision_no=1,created_by=user.user_id,
                    **{name:getattr(payload,name).strip() if isinstance(getattr(payload,name),str) else getattr(payload,name) for name in FIELDS}))
                result=str(log.id)
        except IntegrityError:raise AppException('该课次已被记录，请刷新列表后打开原日志',409) from None
        return await self.detail(user,UUID(result))
    async def update(self,user,id,payload):
        await authorize(user,True)
        try:
            async with get_session_context() as session,session.begin():
                await ready(session);log=await repo.get(session,user,id,lock=True)
                if log is None:raise AppException('课堂日志不存在或无权查看',404)
                ensure_org_access(user,log.org_id,'teaching_log:write')
                if log.teacher_user_id!=user.user_id and not can_select_teacher(user,'teaching_log:write'):raise AppException('只能修改本人填写的课堂日志',403)
                if log.version_no!=payload.expected_version_no:raise AppException('日志已被修改，请刷新后重新填写，避免覆盖其他修改',409)
                log.version_no+=1;log.updated_at=utc_now();log.updated_by=user.user_id
                await repo.add(session,log)
                await repo.add(session,Revision(org_id=log.org_id,log_id=log.id,revision_no=log.version_no,
                    change_reason=payload.change_reason.strip(),created_by=user.user_id,
                    **{name:getattr(payload,name).strip() if isinstance(getattr(payload,name),str) else getattr(payload,name) for name in FIELDS}))
        except IntegrityError:raise AppException('日志已被修改，请刷新后重新填写',409) from None
        return await self.detail(user,id)
service=TeachingLogService()
