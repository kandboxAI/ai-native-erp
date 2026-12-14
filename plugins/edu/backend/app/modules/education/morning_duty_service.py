"""固定早读值班的只读展示规则；不建立课程、开课计划或真实授课记录。"""
from uuid import UUID, uuid5
from .scheduling_rules import friday_activity_name

MORNING_NAMES = {1: '升旗/素养', 2: '语文早自习', 3: '英语早自习', 4: '语文早自习', 5: '英语早自习'}
NAMESPACE = UUID('ad3b7a70-2bbc-474e-b821-9174a762d0ed')


def is_morning_slot(slot):
    return (getattr(slot,'is_active',True) and getattr(slot,'is_shown_in_timetable',True)
            and getattr(slot, 'start_time', None) is not None and getattr(slot, 'end_time', None) is not None
            and any(word in (getattr(slot, 'slot_name', '') or '') for word in ('早读','早自习','晨读')))


def morning_lessons(context, day, *, view='school', resource_id='', existing=(), teaching_date=None, closed=False):
    weekday = (teaching_date or day).isoweekday()
    if closed or weekday not in MORNING_NAMES:
        return []
    slots = [s for s in getattr(context,'slots',{}).values() if is_morning_slot(s) or (friday_activity_name(s, weekday) and getattr(s,"is_active",True) and getattr(s,"is_shown_in_timetable",True))]
    if not slots:
        return []
    result = []
    for klass in context.classes.values():
        if not getattr(klass, 'is_active', True) or getattr(klass, 'class_type_code', '') != 'administrative':
            continue
        teacher_id = context.head_teachers.get(klass.id)
        teacher = context.teachers.get(teacher_id)
        if teacher is None or not teacher.is_active:
            teacher_id = None
        room_id = getattr(klass, 'default_room_id', None) if weekday != 1 else None
        if (view == 'class' and str(klass.id) != resource_id
            or view == 'teacher' and (teacher_id is None or str(teacher_id) != resource_id)
            or view == 'room' and (room_id is None or str(room_id) != resource_id)):
            continue
        for slot in slots:
            # 保留已显式安排或已取消的早读，不覆盖人工课程及其调代课结果。
            if any((not friday_activity_name(slot,weekday) or r.get('course_name') == friday_activity_name(slot,weekday)) and str(r.get('class_id')) == str(klass.id) and str(slot.id) in
                   [str(v) for v in (r.get('occupied_slot_ids') or [r.get('start_slot_id')])] for r in existing):
                continue
            identity = str(uuid5(NAMESPACE, f'{context.term.id}:{klass.id}:{slot.id}:{day}'))
            room = context.rooms.get(room_id)
            result.append(dict(id=identity, occurrence_key='morning-duty:'+identity, offering_id=None,
                course_id=None, class_id=str(klass.id), class_name=klass.class_name,
                course_name=friday_activity_name(slot, weekday) or MORNING_NAMES[weekday], weekday=day.isoweekday(), execution_date=str(day),
                start_slot_id=str(slot.id), occupied_slot_ids=[str(slot.id)], consecutive_periods=1,
                teaching_periods=0, room_id=str(room_id) if room_id else None, room_name=room.room_name if room else '',
                start_time=slot.start_time.strftime('%H:%M'), end_time=slot.end_time.strftime('%H:%M'),
                lead_teacher_id=str(teacher_id) if teacher_id else None,
                lead_teacher_name=context.teacher_name(teacher_id) if teacher_id else '班主任待指定',
                assistant_teacher_id=None, assistant_teacher_name='', occurrence_code='self_study',
                source_code='fixed_weekly_activity' if friday_activity_name(slot,weekday) else 'fixed_morning_duty', is_fixed_duty=True, change=None))
    return result


def include_morning_duties(payload, context, day, view, resource_id, rule=None, exam_label='', *, existing=None):
    if not payload.get('available'):
        return payload
    weekday = (rule.teaching_date if rule and rule.action_code == 'teaching_date' else day).isoweekday()
    slot_map = {str(key): value for key, value in getattr(context, 'slots', {}).items()}
    payload = payload | {'lessons': [row | {'is_fixed_duty': True, 'teaching_periods': 0, 'source_code': 'fixed_weekly_activity'}
        if friday_activity_name(slot_map.get(str(row.get('start_slot_id'))), weekday)
        and row.get('course_name') == friday_activity_name(slot_map.get(str(row.get('start_slot_id'))), weekday)
        else row for row in payload['lessons']]}
    additions = morning_lessons(context, day, view=view, resource_id=resource_id,
        existing=payload['lessons'] if existing is None else existing, teaching_date=rule.teaching_date if rule and rule.action_code == 'teaching_date' else None,
        closed=bool(exam_label) or bool(rule and rule.action_code == 'cancelled'))
    return payload | {'lessons': sorted([*payload['lessons'], *additions], key=lambda r: (r.get('start_time') or '', r['id']))}
