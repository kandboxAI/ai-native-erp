"""按日生成教学检查用表；不保存巡查结果、不替代实际考勤。"""
from datetime import timedelta
from types import SimpleNamespace
from app.auth.dependencies import require_plugin_enabled
from app.auth.scope_filters import ensure_org_access
from app.core.exceptions import AppException
from app.framework.db.session import get_session_context
from . import timetable_inspection_repository as repo
from .timetable_service import resolve_school_org
from .schedule_action_calendar_service import read_action_day
from .timetable_inspection_excel import build_inspection_register

async def export_inspection_register(user, query):
    await require_plugin_enabled('edu')(user)
    if not {repo.VIEW,repo.EXPORT}.issubset(user.permissions):
        raise AppException("无权导出教学检查登记表",403)
    org_id = await resolve_school_org(user, repo.VIEW)
    ensure_org_access(user,org_id,repo.EXPORT)
    async with get_session_context() as session:
        context = await repo.export_context(session,user,org_id,query.date_from,query.date_to)
        if not context['classes']:
            raise AppException("当前学校没有可导出的班级，或班级不在你的查看范围内",404)
        cache = dict(date_from=query.date_from,date_to=query.date_to)
        pages=[]
        day=query.date_from
        while day<=query.date_to:
            matches=[(term,year) for term,year in context['terms'] if term.start_date<=day<=term.end_date]
            if len(matches)>1:
                raise AppException(f"{day} 对应多个学期，请先核对学期日期",409)
            term,year = matches[0] if matches else (None,None)
            classes=[c for c in context['classes'] if year and year.start_date.year-c.cohort+1 in query.grade_levels]
            if term and classes:
                payload=await read_action_day(session,user=user,org_id=org_id,day=day,permission=repo.EXPORT,
                    context=SimpleNamespace(classes={c.id:c for c in classes}),calendar_cache=cache)
            else:
                payload=dict(available=False,lessons=[],time_slots=[])
            pages.append(dict(day=day,term_name=term.term_name if term else '',
                week=(day-term.start_date).days//7+1 if term else None,
                classes=[dict(id=str(c.id),name=c.class_name,grade=year.start_date.year-c.cohort+1) for c in classes],
                slots=payload.get('time_slots') or [dict(id=str(s.id),slot_name=s.slot_name,sort_no=s.sort_no,
                    is_teaching=s.is_teaching) for s in context['slots']],
                lessons=payload.get('lessons',[]),course_types={str(k):v for k,v in context['course_types'].items()},
                note='' if payload.get('available') else '未配置学期' if not term else '所选年级暂无班级' if not classes else '暂无已生效课表'))
            day+=timedelta(days=1)
    return build_inspection_register(context['school'],pages)
