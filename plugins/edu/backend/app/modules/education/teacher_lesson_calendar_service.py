"""本人课次读取能力：真实身份不变，内部只读投影，出口仅本人课程。"""
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import date
from uuid import UUID
from app.core.exceptions import AppException
from app.framework.db.tenant import get_tenant_schema
from app.auth.scope_filters import ensure_org_access, resolve_effective_data_scope

@dataclass(frozen=True)
class _Read:
    user: object
    schema: str
    org_id: UUID
    teacher_id: UUID
    resource_view: str = 'teacher'
    resource_id: UUID | None = None
    include_adjustments: bool = False

_read = ContextVar('education_owned_lesson_read',default=None)


def bind_calendar_cache(cache, user, org_id, session):
    """所有课表消费者共用的请求缓存边界，避免上下层标识格式不一致。"""
    owner = (id(user), user.tenant_schema, org_id, id(session))
    if get_tenant_schema() != user.tenant_schema or cache.get('_owner', owner) != owner:
        raise AppException('课表缓存不属于本次授权范围', 403)
    cache['_owner'] = owner

def owns_calendar_read(user,org_id,permissions):
    grant=_read.get()
    return bool(grant and grant.user is user and grant.schema==get_tenant_schema()==user.tenant_schema
        and grant.org_id==org_id and permissions and set(permissions)=={'education:schedule:view'})

def school_calendar_read(user, org_id, permissions):
    """已授权课表查询开放同校只读；不扩大发布、审批或其他业务权限。"""
    if not permissions or set(permissions) != {'education:schedule:view'}:
        return False
    if get_tenant_schema() != user.tenant_schema or 'education:schedule:view' not in user.permissions:
        return False
    ensure_org_access(user, org_id, 'education:schedule:view')
    return True


def calendar_read_conditions(model,user,permission,org_id):
    """只供排课拥有者的读取仓储使用；组织条件仍由仓储强制追加。"""
    table=model.__tablename__
    if (owns_calendar_read(user,org_id,(permission,)) or school_calendar_read(user, org_id, (permission,))) and (table.startswith('edu_sched_') or table in {
        'edu_term','edu_academic_year','edu_class','edu_class_major','edu_major','edu_course','edu_teacher','edu_room','edu_time_slot'}):
        return (model.deleted_at.is_(None),) if hasattr(model,'deleted_at') else ()
    from app.auth.scope_filters import scoped_conditions
    return scoped_conditions(model,user,permission)

def owned_resource_org(user,org_id,view,resource_id):
    grant=_read.get()
    if owns_calendar_read(user,org_id,('education:schedule:view',)):
        if view!=grant.resource_view or str(resource_id)!=str(grant.resource_id or grant.teacher_id):
            raise AppException('不能读取本次授权范围外的课表',403)
        return org_id
    return None

def includes_original_duties(user,org_id):
    grant=_read.get()
    return bool(owns_calendar_read(user,org_id,('education:schedule:view',)) and grant.include_adjustments)


def can_select_teacher(user, permission):
    return permission in {'homework_collection:manage', 'teaching_log:write'} and permission in user.permissions and resolve_effective_data_scope(user, permission) in {'all', 'organization', 'department'}


async def teaching_actor_options(session, user, permission):
    from .homework_repository import homework_repository
    allowed = can_select_teacher(user, permission)
    teachers = await homework_repository.selectable_teachers(session, user, permission) if allowed else []
    return {'can_select_teacher': allowed, 'teachers': [
        {'value': str(teacher.id), 'label': f'{person.full_name}（{teacher.teacher_no}）'}
        for teacher, person in teachers]}


async def resolve_teaching_actor(session, user, permission, teacher_id=None):
    from .homework_repository import homework_repository
    if permission not in user.permissions:
        raise AppException('无权录入或发起教师业务', 403)
    if teacher_id is not None:
        if not can_select_teacher(user, permission):
            raise AppException('无权代其他教师录入或发起', 403)
        matches = await homework_repository.selectable_teachers(session, user, permission, teacher_id)
        identity = matches[0] if matches else None
        if identity is None:
            raise AppException('所选教师不存在、已停用或不在当前管理范围内', 404)
    else:
        identity = await homework_repository.current_teacher(session, user)
        if identity is None:
            message = '请先选择需要代录入或发起的教师' if can_select_teacher(user, permission) else '当前账号未关联在岗教师资料'
            raise AppException(message, 409)
    ensure_org_access(user, identity[0].org_id, permission)
    return identity


async def read_my_calendar(session,*,user,day,permission='education:schedule:view',calendar_cache=None,include_adjustments=False,teacher_id=None):
    from .homework_repository import homework_repository
    from .timetable_service import timetable_service
    from app.framework.datetime_local import local_now
    from app.auth.dependencies import require_plugin_enabled
    await require_plugin_enabled('edu')(user)
    if (permission not in {'homework_collection:manage','teaching_log:write','education:schedule:view'} or permission not in user.permissions or not isinstance(user.user_id,UUID) or
            get_tenant_schema()!=user.tenant_schema):raise AppException('无权读取本人课表',403)
    if resolve_effective_data_scope(user,permission) not in {'all','organization','department','self','related'}:
        raise AppException('未配置本人课表的查看范围',403)
    if type(day) is not date:raise AppException('请选择有效日期',422)
    if permission!='education:schedule:view' and day>local_now().date():raise AppException('只能选择已经结束的课次，请选择今天或以前的日期',422)
    actor_key=('teaching_actor',id(user),user.tenant_schema,id(session),permission,teacher_id)
    if calendar_cache is not None and actor_key in calendar_cache:
        teacher_row=calendar_cache[actor_key]
    else:
        teacher_row=await resolve_teaching_actor(session,user,permission,teacher_id)
        if calendar_cache is not None:calendar_cache[actor_key]=teacher_row
    teacher,_=teacher_row
    ensure_org_access(user,teacher.org_id,permission)
    token=_read.set(_Read(user,user.tenant_schema,teacher.org_id,teacher.id,include_adjustments=include_adjustments))
    try:
        payload=await timetable_service.published_daily_timetable(day,'teacher',str(teacher.id),user,
            requested_org_id=teacher.org_id,session=session,calendar_cache=calendar_cache)
    finally:_read.reset(token)
    return payload | {'teacher':{'teacher_id':str(teacher.id),'teacher_no':getattr(teacher,'teacher_no','')},
        'lessons':[r for r in payload.get('lessons',[]) if str(teacher.id) in {r.get('lead_teacher_id'),r.get('assistant_teacher_id')}
            or (include_adjustments and str(teacher.id) in {r.get('original_lead_teacher_id'),r.get('original_assistant_teacher_id')})]}

async def read_my_lessons(session,*,user,day,permission='homework_collection:manage',teacher_id=None):
    payload=await read_my_calendar(session,user=user,day=day,permission=permission,**({'teacher_id':teacher_id} if teacher_id is not None else {}))
    if not payload.get('available'):return []
    teacher_id=payload['teacher']['teacher_id']
    return [row for row in payload['lessons'] if row.get('occurrence_code') not in {'cancelled','moved_out','self_study'}
        and teacher_id in {row.get('lead_teacher_id'),row.get('assistant_teacher_id')}]

def calendar_lesson_key(row, day, start, end):
    """日历课次稳定标识；日志、作业和检查共享，包含批准课次及调代课来源。"""
    import hashlib
    identity='|'.join((str(row['id']),str(day),start.isoformat(),end.isoformat(),row.get('occurrence_key') or '',str((row.get('change') or {}).get('id') or '')))
    return hashlib.sha256(identity.encode()).hexdigest()

async def finished_lesson_options(session,*,user,day,permission,teacher_id=None):
    from datetime import datetime,time
    from app.framework.datetime_local import local_now,to_local_datetime
    result=[]
    for row in await read_my_lessons(session,user=user,day=day,permission=permission,**({'teacher_id':teacher_id} if teacher_id is not None else {})):
        try:
            start=to_local_datetime(datetime.fromisoformat(row['starts_at'])) if row.get('starts_at') else to_local_datetime(datetime.combine(day,time.fromisoformat(row['start_time'])))
            end=to_local_datetime(datetime.fromisoformat(row['ends_at'])) if row.get('ends_at') else to_local_datetime(datetime.combine(day,time.fromisoformat(row['end_time'])))
            if start>=end:raise ValueError()
        except (ValueError,TypeError,KeyError):raise AppException('课次时间不完整，请先核对课表作息节次',409) from None
        if end>local_now():continue
        result.append(dict(lesson_key=calendar_lesson_key(row,day,start,end),entry_id=str(row['id']),
            offering_id=str(row['offering_id']),lesson_date=str(day),starts_at=start.isoformat(),ends_at=end.isoformat(),
            course_name=row.get('course_name',''),class_name=row.get('class_name',''),
            label=f"{start:%H:%M}–{end:%H:%M} · {row.get('course_name','')} · {row.get('class_name','')}"))
    return result
