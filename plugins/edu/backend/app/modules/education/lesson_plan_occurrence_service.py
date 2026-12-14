"""月度教案应交数量：日期正式课表投影；发布后由任务所属快照留存。"""
import calendar
from datetime import date,timedelta
from uuid import UUID
from app.core.exceptions import AppException
from .timetable_repository import timetable_repository
from .schedule_action_calendar_service import read_action_day,teaching_lessons,dated_entry

async def build_month_occurrences(session,task,user,teacher_map):
    start=task.month
    end=date(start.year,start.month,calendar.monthrange(start.year,start.month)[1])
    cache={'date_from':start,'date_to':end}
    permission='lesson_plan:manage' if 'lesson_plan:manage' in user.permissions else 'lesson_plan:review'
    occurrences={};day=start
    selected_teachers=set(teacher_map)
    plan_entries={}
    while day<=end:
        term=await timetable_repository.term_on_date(session,task.org_id,day)
        plan=await timetable_repository.current_published_plan(session,task.org_id,term.id,on_date=day) if term else None
        if plan is not None:
            context=await timetable_repository.load_context(session,task.org_id,term.id,day)
            if plan.id not in plan_entries:
                plan_entries[plan.id]={str(r.id):r for r in await timetable_repository.list_entries(session,task.org_id,plan.id)}
            entries=plan_entries[plan.id]
            payload=await read_action_day(session,user=user,org_id=task.org_id,day=day,
                permission=permission,context=context,calendar_cache=cache)
            for lesson in teaching_lessons(payload):
                raw=entries.get(lesson['id'])
                if raw is None:continue
                entry=dated_entry(raw,lesson)
                offering=context.offerings[entry.offering_id]
                for teacher_id in {UUID(lesson[k]) for k in ('lead_teacher_id','assistant_teacher_id') if lesson.get(k)} & selected_teachers:
                    if (teacher_id,entry.id,day) in occurrences:
                        raise AppException(f'{day}同一课程存在多个实际课次，请先核对具体安排，不能合并为一份应交教案',409)
                    occurrences[(teacher_id,entry.id,day)]={
                        'teacher_id':teacher_id,'entry':entry,'offering':offering,
                        'course':context.courses[offering.course_id],
                        'klass':context.classes[offering.class_id],
                        'slot':context.slots[entry.start_slot_id],'date':day}
        day+=timedelta(days=1)
    return occurrences
