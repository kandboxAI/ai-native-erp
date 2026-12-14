"""调代课/请假的内部日期读取契约；仅业务服务消费，不注册全组织课表接口。

候选筛选及冲突复核需要同组织日期投影；调用方在输出前限制本人/相关班级，
推荐仅输出候选与占用结论，不输出无关教师的完整课程。身份、租户和权限不变。
"""
from datetime import date,timedelta
from uuid import UUID
from app.auth.dependencies import require_plugin_enabled
from app.auth.scope_filters import ensure_org_access,resolve_effective_data_scope
from app.core.exceptions import AppException
from app.framework.db.tenant import get_tenant_schema
from .teacher_lesson_calendar_service import _Read,_read,bind_calendar_cache
from .timetable_service import timetable_service

PERMISSIONS=frozenset({
    'education:payroll:view',
    'education:schedule-change:view','education:schedule-change:apply','education:schedule-change:approve',
    'education:teacher-leave:apply','education:teacher-leave:approve',
    'education:lesson-evaluation:view','education:lesson-evaluation:manage',
    'lesson_plan:manage','lesson_plan:review',
    'education:teaching-check:stats',
})

async def read_action_day(session,*,user,org_id,day,permission,context,class_ids=None,calendar_cache=None):
    await require_plugin_enabled('edu')(user)
    if (permission not in PERMISSIONS or permission not in user.permissions or
        get_tenant_schema()!=user.tenant_schema or type(day) is not date):
        raise AppException('无权读取教学安排',403)
    scope=resolve_effective_data_scope(user,permission)
    if permission=='education:payroll:view' and scope not in {'all','organization'}:raise AppException('月度课时统计需要本单位范围授权',403)
    ensure_org_access(user,org_id,permission)
    classes=set(context.classes) if class_ids is None else set(class_ids)
    if not classes.issubset(context.classes):raise AppException('班级不属于本次教学范围',403)
    if calendar_cache is not None:
        bind_calendar_cache(calendar_cache,user,org_id,session)
        final=calendar_cache.get('range_to',calendar_cache.get('date_to',day))
        if 'date_from' not in calendar_cache or not calendar_cache['date_from']<=day<=calendar_cache['date_to']:
            calendar_cache.clear()
            calendar_cache.update(date_from=day,date_to=min(final,day+timedelta(days=120)),range_to=final)
        bind_calendar_cache(calendar_cache,user,org_id,session)
    token=_read.set(_Read(user,user.tenant_schema,org_id,UUID(int=0),'school',org_id,include_adjustments=permission=='education:payroll:view'))
    try:
        payload=await timetable_service.published_daily_timetable(day,'school',str(org_id),user,
            requested_org_id=org_id,session=session,calendar_cache=calendar_cache)
    finally:_read.reset(token)
    return payload | {'lessons':[r for r in payload.get('lessons',[]) if UUID(r['class_id']) in classes]}

def teaching_lessons(payload):
    return [r for r in payload.get('lessons',[]) if not r.get('is_fixed_duty')
            and r.get('occurrence_code') not in {'cancelled','moved_out','self_study'}]

def lesson_interval(lesson,day):
    from datetime import datetime,time
    from app.framework.datetime_local import to_local_datetime
    try:
        begin=to_local_datetime(datetime.fromisoformat(lesson['starts_at'])) if lesson.get('starts_at') else to_local_datetime(datetime.combine(day,time.fromisoformat(lesson['start_time'])))
        end=to_local_datetime(datetime.fromisoformat(lesson['ends_at'])) if lesson.get('ends_at') else to_local_datetime(datetime.combine(day,time.fromisoformat(lesson['end_time'])))
        if begin>=end:raise ValueError()
    except (ValueError,TypeError,KeyError):
        raise AppException('课次起止时间不完整，请先核对实际课表',409) from None
    return begin,end

def dated_entry(raw,lesson):
    """给旧推荐/冲突算法一个当日投影，不修改ORM对象或周模板。"""
    from types import SimpleNamespace
    return SimpleNamespace(id=raw.id,offering_id=raw.offering_id,plan_id=raw.plan_id,
        weekday=date.fromisoformat(lesson['execution_date']).isoweekday() if lesson.get('execution_date') else lesson['weekday'],
        start_slot_id=UUID(str(lesson['start_slot_id'])),room_id=UUID(lesson['room_id']) if lesson.get('room_id') else None,
        consecutive_periods=lesson['consecutive_periods'],week_pattern_code='every',
        actual_teacher_ids=tuple(UUID(lesson[k]) for k in ('lead_teacher_id','assistant_teacher_id') if lesson.get(k)))
