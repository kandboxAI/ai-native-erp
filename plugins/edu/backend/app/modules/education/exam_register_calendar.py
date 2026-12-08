"""统考校历只读契约：仅名称和日期，普通课程停课不修改原课表及考勤事实。"""
from dataclasses import replace
from . import exam_register_repository as repo

async def events(session,org_id,start,end):
    return [dict(name=e.exam_name,start=e.start_date,end=e.end_date) for e in await repo.confirmed_between(session,org_id,start,end)]

def label_for(events,day):
    return '、'.join(dict.fromkeys(e['name'] for e in events if e['start']<=day<=e['end']))

def cancel_occurrences(occurrences,events):
    return [replace(r,kind='cancelled',duties=(),scheduled_teaching_periods=0,exam_label=label_for(events,r.execution_date),exam_original_kind=r.kind)
        if label_for(events,r.execution_date) else r for r in occurrences]

def cancel_lessons(lessons,label):
    if not label:return lessons
    result=[]
    for lesson in lessons:
        if lesson.get('occurrence_code')=='moved_out':result.append(lesson);continue
        result.append(lesson|dict(occurrence_code='cancelled',teaching_periods=0,
            original_lead_teacher_id=lesson.get('original_lead_teacher_id',lesson.get('lead_teacher_id')),
            original_assistant_teacher_id=lesson.get('original_assistant_teacher_id',lesson.get('assistant_teacher_id')),
            lead_teacher_id=None,assistant_teacher_id=None,lead_teacher_name='',assistant_teacher_name='',
            change={'reason':'全校统考：'+label}))
    return result
