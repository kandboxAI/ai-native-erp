"""财务授权范围内按月核对真实课表课时，不执行工资计算。"""
from calendar import monthrange
from datetime import timedelta
from types import SimpleNamespace
from app.core.exceptions import AppException
from app.framework.db.session import get_session_context
from .payslip_service import organization,month_date
from . import payslip_repository as repo
from .schedule_action_calendar_service import read_action_day
from .teacher_workload_accounting import lesson_accounting
from .teacher_leave_repository import approved_lesson_items

async def monthly(user,month,keyword='',dispatch=None,page=1,page_size=20):
    org=await organization(user)
    start=month_date(month);end=start.replace(day=monthrange(start.year,start.month)[1])
    async with get_session_context() as session:
        all_rows=await repo.workload_teachers(session,org,keyword,dispatch)
        teachers=all_rows[(page-1)*page_size:page*page_size]
        context=SimpleNamespace(classes=await repo.workload_classes(session,org))
        cache={'date_from':start,'date_to':end};days=[];errors=[];missing=[]
        if teachers:
            day=start
            while day<=end:
                try:
                    payload=await read_action_day(session,user=user,org_id=org,day=day,permission='education:payroll:view',context=context,calendar_cache=cache)
                    days.append((day,payload))
                    if not payload.get('available'):missing.append(str(day))
                except AppException as exc:
                    if exc.status_code in {401,403}:raise
                    errors.append(str(day))
                day+=timedelta(days=1)
        result=[]
        for teacher,name in teachers:
            tid=str(teacher.id)
            leaves=await approved_lesson_items(session,teacher_id=teacher.id,org_id=org,start=start,end=end)
            keys={(str(r.schedule_entry_id),r.occurrence_date) for r in leaves}
            totals=dict(base=0,added=0,reduced=0,actual=0);substitute=0;seen=set()
            for day,payload in days:
                for row in payload.get('lessons',[]):
                    if tid not in {row.get(k) for k in ('lead_teacher_id','assistant_teacher_id','original_lead_teacher_id','original_assistant_teacher_id')}:continue
                    key=(day,row.get('joint_group_no') or row.get('occurrence_key') or row['id'],row.get('start_time'),row.get('course_name'))
                    if key in seen:continue
                    seen.add(key)
                    amounts=lesson_accounting(row,tid,on_leave=(str(row['id']),day) in keys)
                    for k in totals:totals[k]+=amounts[k]
                    if row.get('occurrence_code')=='substituted' and amounts['added']:substitute+=amounts['actual']
            available=any(p.get('available') for _,p in days)
            result.append(dict(teacher_id=teacher.id,teacher_no=teacher.teacher_no,name=name,is_labor_dispatch=teacher.is_labor_dispatch,
                **{k:v if available and not errors and not missing else None for k,v in totals.items()},substitute=substitute if available and not errors and not missing else None,
                status='partial' if errors or (available and missing) else 'available' if available else 'unavailable'))
        return dict(total=len(all_rows),rows=result,month=month,error_dates=errors,unavailable_dates=missing)
