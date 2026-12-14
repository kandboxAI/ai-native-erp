"""每班四节自习巡视：由完整周课表确定，不建立课程或开课计划。"""
from collections import Counter, defaultdict
from uuid import UUID, uuid5

from .scheduling_rules import friday_activity_name

NAMESPACE = UUID('0c97822f-17bd-4be3-85ba-a791a9249dc7')
WEEKLY_PERIODS = 4


def selected_classes(context, options):
    return options.class_ids or ({o.class_id for oid,o in context.offerings.items()
                                  if oid in options.offering_ids} if options.offering_ids else None)


def result_patrols(context,entries,result,options,plan_key=''):
    if result.stats.get('engine')=='cp_sat' and not result.stats.get('complete'):
        return [],[dict(code='SELF_STUDY_PENDING',severity='hard',offering_nos=[],
            message='完整课表尚未生成，自习巡视尚未安排')]
    return arrange(context,schedule_rows(context,entries,result.blocks),plan_key=plan_key,
                   class_ids=selected_classes(context,options))


def display_ready_classes(context, entries):
    """只有实际应用过自动排课且正常课程排齐的班级才展示巡视，不在空白草稿上预排。"""
    arranged=Counter();automatic=set();required=defaultdict(list)
    for row in entries:
        offering=context.offerings.get(row.offering_id)
        if offering is None or is_rule_offering(context,offering):continue
        arranged[offering.id]+=row.consecutive_periods
        if row.source_code=='automatic':automatic.add(offering.class_id)
    for offering in context.offerings.values():
        if not is_rule_offering(context,offering) and offering.status_code=='ready' and offering.weekly_periods:
            required[offering.class_id].append(offering)
    return {cid for cid in automatic if required[cid]
            and all(arranged[o.id]>=o.weekly_periods for o in required[cid])}


def solve_with_patrols(context, entries, options):
    """巡视作为求解时的约束参与排课，临时对象绝不作为课程/计划写入数据库。"""
    from copy import copy
    from types import SimpleNamespace as NS
    from .scheduling_solver import ScheduleSolver, SolveOptions
    projected=copy(context)
    projected.offerings=dict(context.offerings); projected.courses=dict(context.courses)
    projected.offering_teachers=dict(context.offering_teachers)
    course_id=uuid5(NAMESPACE,'self-study-rule-course')
    projected.courses[course_id]=NS(id=course_id,course_name='自习巡视',course_type_code='activity',
        is_lab_required=False,default_consecutive_periods=1,required_room_type_code=None)
    selected=ScheduleSolver.selected_offerings(context,options)
    classes=options.class_ids or ({o.class_id for o in selected} if options.offering_ids else set(context.classes))
    patrol_ids=set()
    for cid in sorted(classes,key=str):
        klass=context.classes.get(cid);tid=getattr(context,'head_teachers',{}).get(cid)
        teacher=context.teachers.get(tid);room=context.rooms.get(getattr(klass,'default_room_id',None))
        if not klass or not getattr(klass,'is_active',True) or getattr(klass,'class_type_code','')!='administrative':continue
        if teacher is None or not teacher.is_active or room is None or not room.is_active:continue
        oid=uuid5(NAMESPACE,f'{context.term.id}:{cid}:rule')
        projected.offerings[oid]=NS(id=oid,offering_no='自习巡视-'+klass.class_name,class_id=cid,
            course_id=course_id,status_code='ready',weekly_periods=4,class_major_id=None,target_scope_code='whole_class',
            delivery_mode_code='offline',joint_group_no=None,fixed_room_id=room.id,is_lab_required=False,
            consecutive_periods=1,priority=30,is_self_study_patrol=True)
        projected.offering_teachers[oid]={'lead':tid};patrol_ids.add(oid)
    projected_options=SolveOptions(class_ids=set(options.class_ids),
        offering_ids=set(options.offering_ids)|patrol_ids if options.offering_ids else set(),
        max_periods_per_offering=options.max_periods_per_offering)
    from .scheduling_global_solver import solve_global
    result=solve_global(projected,entries,projected_options)
    result.blocks=[b for b in result.blocks if not set(b.offering_ids)&patrol_ids]
    result.unplaced=[r for r in result.unplaced if r.offering_id not in patrol_ids]
    result.skipped=[r for r in result.skipped if r['offering_id'] not in {str(i) for i in patrol_ids}]
    # 不把临时巡视对象的编号或授课量泄漏到课程统计/持久化。
    result.diagnostics.extend(i for i in ScheduleSolver(context,entries)._diagnostics(options)
                              if i not in result.diagnostics)
    result.stats.update(blocks=len(result.blocks),scheduled_periods=sum(b.consecutive_periods for b in result.blocks),
        unplaced=len(result.unplaced),selected_offerings=len(selected),remaining_periods=sum(r.remaining_periods for r in result.unplaced))
    return result


def is_self_study(course):
    return bool(course and (getattr(course, 'course_type_code', '') == 'self_study'
                           or (getattr(course, 'course_name', '') or '').strip() in {'自习', '自习（班主任）', '自习(班主任)'}))


def is_rule_offering(context, offering):
    return is_self_study(context.courses.get(offering.course_id))


def imported_patrols(context, entries):
    """历史原课表明确记载的自习位置；保留原节次，不重新分配或计薪。

    仅识别导入来源，普通自动排课仍执行每班四节规则。底层复用历史课表
    条目的关联，不把这些巡视记录展示为需要配置的常规开课计划。
    """
    from types import SimpleNamespace
    slots = sorted((s for s in context.slots.values() if s.is_schedulable), key=lambda s:(s.start_time,s.sort_no))
    positions = {s.id:i for i,s in enumerate(slots)}
    expanded = []
    for entry in entries:
        offering = context.offerings.get(entry.offering_id)
        if entry.source_code not in {'import', 'historical_import'} or offering is None or not is_rule_offering(context, offering):
            continue
        if entry.start_slot_id not in positions:
            continue
        start = positions[entry.start_slot_id]
        for offset,slot in enumerate(slots[start:start+entry.consecutive_periods]):
            expanded.append(SimpleNamespace(id=entry.id if not offset else uuid5(NAMESPACE,f'import:{entry.id}:{slot.id}'),
                offering_id=entry.offering_id, source_code=entry.source_code, start_slot_id=slot.id,
                room_id=entry.room_id,weekday=entry.weekday,week_pattern_code=entry.week_pattern_code,remark=entry.remark))
    result = []
    for entry in expanded:
        offering = context.offerings.get(entry.offering_id)
        if entry.source_code not in {'import', 'historical_import'} or offering is None or not is_rule_offering(context, offering):
            continue
        klass = context.classes.get(offering.class_id)
        teacher = context.lead_of(offering.id)
        slot = context.slots.get(entry.start_slot_id)
        room = context.rooms.get(entry.room_id)
        if not klass or not slot or not teacher:
            continue
        result.append(dict(id=str(entry.id), offering_id=None, offering_no='', course_id=None,
            course_name='自习巡视', class_id=str(klass.id), class_major_id=None, class_name=klass.class_name,
            weekday=entry.weekday, start_slot_id=str(slot.id), occupied_slot_ids=[str(slot.id)],
            consecutive_periods=1, teaching_periods=0, room_id=str(room.id) if room else None,
            room_name=room.room_name if room else '', lead_teacher_id=str(teacher),
            lead_teacher_name=context.teacher_name(teacher), assistant_teacher_id=None, assistant_teacher_name='',
            week_pattern_code=entry.week_pattern_code, start_time=slot.start_time.strftime('%H:%M'),
            end_time=slot.end_time.strftime('%H:%M'), joint_group_no=f'self-study:{teacher}:{entry.weekday}:{slot.id}',
            delivery_mode_code='offline', source_code='self_study_patrol', is_fixed_duty=True,
            occurrence_code='regular', is_historical_import=entry.source_code == 'historical_import',
            remark=entry.remark or '原课表自习巡视，不计授课课时'))
    return result


def schedule_rows(context, entries, blocks=()):
    """只读转换实际课块；求解与展示复用同一套巡视分配输入。"""
    slots = sorted((s for s in context.slots.values() if s.is_schedulable), key=lambda s: (s.start_time, s.sort_no))
    result = []
    for item in [*entries, *blocks]:
        offering_ids = getattr(item, 'offering_ids', None) or [item.offering_id]
        start = next((i for i, s in enumerate(slots) if s.id == item.start_slot_id), None)
        if start is None:
            continue
        occupied = slots[start:start + item.consecutive_periods]
        for index, oid in enumerate(offering_ids):
            offering = context.offerings.get(oid)
            if offering is None or is_rule_offering(context, offering):
                continue
            room = item.rooms[index] if hasattr(item, 'rooms') else item.room_id
            result.append(dict(class_id=str(offering.class_id), weekday=item.weekday,
                occupied_slot_ids=[str(s.id) for s in occupied], room_id=str(room) if room else None,
                lead_teacher_id=str(context.lead_of(oid)) if context.lead_of(oid) else None,
                assistant_teacher_id=str(context.assistant_of(oid)) if context.assistant_of(oid) else None))
    return result


def arrange(context, entries, *, plan_key='', class_ids=None):
    """确定性周规则：先满足每日一节；必要时同班主任多班同步巡视，每班每日最多两节。

    各班分别占用本班教室；巡视之间可共享教师时间，与授课/不可排时间不可重叠。
    不修改正式课表条目，源课表不变则规则结果不变；缺口作为发布前硬提示。
    """
    slots = sorted((s for s in context.slots.values() if getattr(s,'is_schedulable',False) and getattr(s,'is_teaching',False)
                    and s.start_time is not None and s.end_time is not None), key=lambda s: (s.start_time, s.sort_no))
    slot_map = {str(s.id): s for s in context.slots.values()}
    class_busy, teacher_busy, room_busy = defaultdict(list), defaultdict(list), defaultdict(list)
    def busy(store, key, day, start, end):
        return any(start < stop and begin < end for begin, stop in store[(key, day)])
    for row in entries:
        for sid in row.get('occupied_slot_ids', [row.get('start_slot_id')]):
            slot = slot_map.get(str(sid))
            if slot is None or slot.start_time is None or slot.end_time is None:
                continue
            interval = (slot.start_time, slot.end_time); day = row['weekday']
            class_busy[(str(row['class_id']), day)].append(interval)
            if row.get('room_id'): room_busy[(str(row['room_id']), day)].append(interval)
            for role in ('lead_teacher_id', 'assistant_teacher_id'):
                if row.get(role): teacher_busy[(str(row[role]), day)].append(interval)
    for row in getattr(context, 'unavailable', ()):
        slot = context.slots.get(row.time_slot_id)
        if slot and slot.start_time is not None and slot.end_time is not None:
            teacher_busy[(str(row.teacher_id), row.weekday)].append((slot.start_time, slot.end_time))
    classes = [c for c in context.classes.values() if getattr(c, 'is_active', True)
        and getattr(c, 'class_type_code', '') == 'administrative'
        and (class_ids is None or c.id in class_ids)]
    candidates, metadata, issues = {}, {}, []
    for klass in sorted(classes, key=lambda c: str(c.id)):
        cid = str(klass.id); tid = getattr(context, 'head_teachers', {}).get(klass.id)
        teacher = context.teachers.get(tid)
        rid = getattr(klass, 'default_room_id', None); room = context.rooms.get(rid)
        reason = '未指定在岗班主任' if teacher is None or not teacher.is_active else '未配置可用的班级固定教室' if room is None or not room.is_active else ''
        metadata[cid] = klass, tid, rid, room
        if reason:
            candidates[cid] = []
        else:
            candidates[cid] = [(day, slot) for day in range(1, 6) for slot in slots
                if not friday_activity_name(slot, day)
                and not busy(class_busy, cid, day, slot.start_time, slot.end_time)
                and not busy(teacher_busy, str(tid), day, slot.start_time, slot.end_time)
                and not busy(room_busy, str(rid), day, slot.start_time, slot.end_time)]
        if reason:
            issues.append(dict(severity='hard', code='SELF_STUDY_SETUP_REQUIRED', class_id=cid,
                teacher_id=str(tid) if tid else None, offering_nos=[], entry_ids=[],
                message=f'{klass.class_name}：{reason}，每周4节自习巡视尚未安排'))
    # 多轮轮流安排，防止一个班先占满其他班唯一可用的教室时间。
    chosen = defaultdict(list); daily = Counter(); patrol = defaultdict(set)
    order = sorted(candidates, key=lambda cid: (len(candidates[cid]), cid))
    for _ in range(WEEKLY_PERIODS):
        for cid in order:
            klass, tid, rid, room = metadata[cid]
            options = [(day, slot) for day, slot in candidates[cid]
                if daily[(cid, day)] < 2 and (day, slot.id) not in {(d, s.id) for d, s in chosen[cid]}
                and not busy(room_busy, str(rid), day, slot.start_time, slot.end_time)]
            if not options: continue
            # 优先分日；有余量时单班巡视，紧张时复用同一教师已经安排的巡视时段。
            day, slot = min(options, key=lambda ds: (daily[(cid, ds[0])],
                bool(patrol[(str(tid), ds[0], ds[1].id)]), ds[0], ds[1].start_time, str(ds[1].id)))
            chosen[cid].append((day, slot)); daily[(cid, day)] += 1
            patrol[(str(tid), day, slot.id)].add(cid)
            room_busy[(str(rid), day)].append((slot.start_time, slot.end_time))
    result = []
    for cid in order:
        klass, tid, rid, room = metadata[cid]
        for day, slot in chosen[cid]:
            identity = str(uuid5(NAMESPACE, f'{context.term.id}:{plan_key}:{cid}:{day}:{slot.id}'))
            result.append(dict(id=identity, offering_id=None, offering_no='', course_id=None,
                course_name='自习巡视', class_id=cid, class_major_id=None, class_name=klass.class_name,
                weekday=day, start_slot_id=str(slot.id), occupied_slot_ids=[str(slot.id)],
                consecutive_periods=1, teaching_periods=0, room_id=str(rid), room_name=room.room_name,
                lead_teacher_id=str(tid), lead_teacher_name=context.teacher_name(tid),
                assistant_teacher_id=None, assistant_teacher_name='', week_pattern_code='every',
                start_time=slot.start_time.strftime('%H:%M'), end_time=slot.end_time.strftime('%H:%M'),
                joint_group_no=f'self-study:{tid}:{day}:{slot.id}', delivery_mode_code='offline',
                source_code='self_study_patrol', is_fixed_duty=True, occurrence_code='regular',
                remark='班主任自习巡视，不计授课课时'))
        if len(chosen[cid]) < WEEKLY_PERIODS and candidates[cid]:
            issues.append(dict(severity='hard', code='SELF_STUDY_INCOMPLETE', class_id=cid,
                teacher_id=str(tid), offering_nos=[], entry_ids=[],
                message=f'{klass.class_name}：自习巡视应排4节，已排{len(chosen[cid])}节，缺{4-len(chosen[cid])}节；请核对班主任授课、不可排时间及本班教室占用'))
        elif not candidates[cid] and not any(i['class_id']==cid for i in issues):
            issues.append(dict(severity='hard', code='SELF_STUDY_INCOMPLETE', class_id=cid,
                teacher_id=str(tid), offering_nos=[], entry_ids=[],
                message=f'{klass.class_name}：自习巡视应排4节，已排0节；班主任与本班教室没有共同可用时段'))
    return result, issues


def merge_patrols(lessons, view):
    """教师视图合并同时间巡视；班级、场地视图保留各自记录。"""
    if view != 'teacher': return lessons
    result, seen = [], {}
    for row in lessons:
        if row.get('source_code') != 'self_study_patrol': result.append(row); continue
        key = (row.get('lead_teacher_id'), row['weekday'], row['start_slot_id'])
        if key not in seen:
            row = dict(row); seen[key]=row; result.append(row)
        else:
            target=seen[key]; target['class_name'] += '、'+row['class_name']
            target['room_name']='各班教室巡视'; target['room_id']=None
    return result


def project_day(lessons, workspace, day, view, resource_id, *, teaching_day=None, closed=False, include_original=False):
    """按真实日期展示巡视；批准调课占用巡视时间时明确提示，不展示冲突值班。"""
    lessons = [r for r in lessons if r.get('source_code') != 'self_study_patrol']
    def visible(row):
        if view == 'school': return True
        if view == 'class': return str(row.get('class_id')) == resource_id
        if view == 'room': return str(row.get('room_id')) == resource_id
        return resource_id in {str(row.get(k)) for k in ('lead_teacher_id','assistant_teacher_id')}
    def issue_visible(issue):
        if view == 'school': return True
        if view == 'class': return issue.get('class_id') == resource_id
        if view == 'teacher': return issue.get('teacher_id') == resource_id
        return False
    issues = [i for i in workspace.get('self_study_issues', []) if issue_visible(i)] if not closed else []
    additions=[]
    for row in workspace['entries'] if not closed else ():
        if row.get('source_code') != 'self_study_patrol' or row['weekday'] != (teaching_day or day).isoweekday(): continue
        conflicts = [r for r in lessons if r.get('occurrence_code') not in {'cancelled','moved_out'}
            and r.get('start_time') and r.get('end_time')
            and row['start_time'] < r['end_time'] and r['start_time'] < row['end_time']
            and (r.get('class_id') == row['class_id'] or r.get('room_id') == row['room_id']
                 or row['lead_teacher_id'] in {r.get('lead_teacher_id'), r.get('assistant_teacher_id')})]
        if conflicts:
            issue=dict(class_id=row['class_id'],teacher_id=row['lead_teacher_id'],
                code='SELF_STUDY_CHANGED_CONFLICT',message=f"{row['class_name']} {row['start_time']} 的自习巡视与当日调整后的课次冲突，请教务重新安排")
            if issue_visible(issue):issues.append(issue)
            # 纸质原件中的巡视责任与实际授课冲突时，保留班级自习位置，明确待安排巡视。
            # 不在教师个人课表中制造同一教师同时授课、巡视的假象。
            teacher_only = all(r.get('class_id') != row['class_id'] and r.get('room_id') != row['room_id'] for r in conflicts)
            if not row.get('is_historical_import') or not teacher_only:
                continue
            row = row | dict(original_lead_teacher_id=row['lead_teacher_id'],
                lead_teacher_id=None, lead_teacher_name='待安排巡视',
                remark='原课表自习；原巡视教师同时授课，待教务安排巡视，不计授课课时')
        additions.append(row | dict(weekday=day.isoweekday(),execution_date=str(day),
            occurrence_key=f"self-study:{row['id']}:{day}",change=None))
    result = [r for r in [*lessons,*additions] if visible(r) or (include_original and view=='teacher'
        and resource_id in {r.get('original_lead_teacher_id'),r.get('original_assistant_teacher_id')})]
    return merge_patrols(result,view),issues
