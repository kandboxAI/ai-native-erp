"""全局时间区间模型，使用NoOverlap传播完整周课表约束。"""
from collections import Counter,defaultdict
from time import monotonic
from .course_room_rules import parallel_sports, allows_single_lab_period
from .scheduling_rules import is_evening_slot,joint_size


def solve_global(context,entries,options,*,time_limit=60,optimize_seconds=12,workers=8):
    from ortools.sat.python import cp_model
    from .scheduling_solver import ScheduleSolver,SolveResult,SolveBlock,UnplacedOffering,WEEKDAYS
    from .scheduling_global_solver import assign_rooms
    from .timetable_service import timetable_service
    from app.core.exceptions import AppException
    started=monotonic();base=ScheduleSolver(context,entries);units,skipped=base._units(options);hints=0
    result=SolveResult(skipped=skipped);model=cp_model.CpModel()
    classes=defaultdict(list);teachers=defaultdict(list);patrols=defaultdict(list);fixed_rooms=defaultdict(list)
    blocks=[];requirements={};nights=[];unit_days=defaultdict(list);teacher_blocks=defaultdict(list);night_eligible=set();room_pool_intervals=[]
    class_codes=defaultdict(set);teacher_codes=defaultdict(set);room_codes=defaultdict(list);patrol_codes=defaultdict(set);dummy=6*max(1,len(base.slots))
    times=sorted({t for s in base.slots for t in (s.start_time,s.end_time)})
    atoms={s.id:{i for i in range(len(times)-1) if s.start_time<times[i+1] and times[i]<s.end_time} for s in base.slots}
    quantum=60_000_000 if all(not t.second and not t.microsecond for t in times) else 1_000_000 if all(not t.microsecond for t in times) else 1
    day_span=86_400_000_000//quantum
    def clock(t):return ((t.hour*3600+t.minute*60+t.second)*1_000_000+t.microsecond)//quantum
    def fail(status,message,core=()):
        result.diagnostics=[dict(code='GLOBAL_'+status,message=message,offering_nos=list(core))]
        for unit in units:
            for o in unit:
                remaining=max(0,int(o.weekly_periods or 0)-base.scheduled.get(o.id,0))
                if remaining:
                    label=base._label(o)
                    result.unplaced.append(UnplacedOffering(o.id,o.offering_no,label['class_name'],label['course_name'],
                        int(o.weekly_periods or 0),base.scheduled.get(o.id,0),remaining,
                        message if o.offering_no in core else '全局方案尚未生成，请先处理上方指出的约束',
                        '尚未生成完整方案，原课表保留；搜索超时不表示已经证明无解'))
        result.stats=dict(engine='cp_sat',solution_status=status,complete=False,wall_time_seconds=round(monotonic()-started,3),
            reference_hints=hints,units=len(units),blocks=0,scheduled_periods=0,unplaced=len(result.unplaced),skipped=len(skipped),blocked_reasons={},
            locked_entries=len(base.entries),occupancy=base._occupancy(),selected_classes=len({o.class_id for u in units for o in u}),
            selected_offerings=sum(map(len,units)),remaining_periods=sum(u.remaining_periods for u in result.unplaced),attempts=1)
        return result
    room_shortages=[i for i in base._diagnostics(options) if i['code']=='ROOM_POOL_CAPACITY_SHORTAGE']
    if room_shortages:
        return fail('INFEASIBLE',room_shortages[0]['message'],room_shortages[0]['offering_nos'])
    fixed=[timetable_service._entry_data(e,context) for e in base.entries if e.offering_id in context.offerings]
    for row in fixed:
        hard=[i for i in timetable_service._validate_candidate(row,[r for r in fixed if r['id']!=row['id']],context) if i['severity']=='hard']
        if hard:return fail('INVALID','原有固定课次存在冲突，未覆盖：'+hard[0]['message'],hard[0].get('offering_nos',[]))
    teacher_load=Counter()
    for u,unit in enumerate(units):
        if any(base.scheduled.get(o.id,0)>int(o.weekly_periods or 0) for o in unit):
            return fail('INVALID','原有固定课次超过计划周课时',[o.offering_no for o in unit])
        if len(unit)>1:
            signatures={(o.course_id,context.lead_of(o.id),o.weekly_periods,o.delivery_mode_code) for o in unit}
            assistants=[context.assistant_of(o.id) for o in unit if context.assistant_of(o.id)]
            profile=context.teacher_profiles.get(context.lead_of(unit[0].id))
            if len(signatures)!=1 or context.lead_of(unit[0].id) in assistants or (unit[0].delivery_mode_code=='online_joint' and
                (len(assistants)!=len(set(assistants)) or (profile and profile.max_online_classes and len(unit)>profile.max_online_classes))):
                return fail('INVALID','联课配置不一致或线上联班超过教师配置',[o.offering_no for o in unit])
            locked=[{(e.weekday,e.start_slot_id,e.consecutive_periods) for e in base.entries if e.offering_id==o.id} for o in unit]
            if any(v!=locked[0] for v in locked[1:]):return fail('INVALID','联课各班已有固定课次不一致，请对齐或覆盖重排整组自动课次',[o.offering_no for o in unit])
        remaining=base._remaining(unit,options)
        if not remaining:continue
        n=base._consecutive_periods(unit[0]);left=remaining;sizes=[]
        lab=(base._needs_lab(unit[0],context.courses.get(unit[0].course_id)) and base._rule('LAB_CONSECUTIVE')
             and not allows_single_lab_period(context.courses.get(unit[0].course_id)))
        while left:
            size=min(n,left)
            if lab:
                if left<2:return fail('INFEASIBLE','剩余上机课时不足两节，无法满足连排要求',[o.offering_no for o in unit])
                if left-size==1:size=3 if size==4 else size+1
            sizes.append(size);left-=size
        physical=len(unit)>1 and unit[0].delivery_mode_code=='offline'
        if physical:
            choices=[base._room_candidates(o) for o in unit];common=set.intersection(*({r.id for r in rs} for rs in choices))
            count=joint_size(context,unit)
            room_parts=[([r for r in choices[0] if r.id in common and (parallel_sports(r,context.courses.get(unit[0].course_id))
                or not base._rule('ROOM_CAPACITY') or r.capacity is None or r.capacity>=count)],unit[0])]
        else:room_parts=[(base._room_candidates(o),o) for o in unit]
        if any(not rs for rs,_ in room_parts):return fail('INFEASIBLE','没有满足课程、固定场地或合班容量的场地',[o.offering_no for o in unit])
        # 全部选中课程都是必排项。不要使用assumptions：它会让CP-SAT退为
        # 单线程并禁止部分预处理，导致完整学校数据耗尽搜索时间。
        requirement=model.new_bool_var(f'require_{u}');model.add(requirement==1);requirements[requirement.index]=unit
        members={t for o in unit for t in base._teachers_of(o)};keys=set().union(*(base._conflict_keys(o) for o in unit))
        patrol=all(getattr(o,'is_self_study_patrol',False) for o in unit)
        if not patrol:
            for t in members:teacher_load[t]+=remaining
        previous={}
        for b,size in enumerate(sizes):
            windows={}
            for day in WEEKDAYS:
                for start in range(len(base.slots)):
                    slots=base._slot_block(start,size)
                    if not slots or base._hard_ok(unit,day,slots,[]) is not None:continue
                    ids={s.id for s in slots};available=[]
                    for rs,o in room_parts:
                        available.append([r for r in rs if not (base.exclusive_room if parallel_sports(r,context.courses.get(o.course_id)) else base.busy_room)[(r.id,day)]&ids])
                    if all(available):windows[day*len(base.slots)+start]=(day,slots,available)
            if not windows:return fail('INFEASIBLE','课程没有共同可用的时间与场地窗口',[o.offering_no for o in unit])
            if not patrol and any(any(is_evening_slot(s) for s in ss) for _,ss,_ in windows.values()):night_eligible.update(members)
            code=model.new_int_var_from_domain(cp_model.Domain.from_values(sorted(windows)),f'position_{u}_{b}')
            start_var=model.new_int_var(0,7*day_span,'starts');end=model.new_int_var(0,7*day_span,'ends')
            duration=model.new_int_var(1,day_span,'duration');dayvar=model.new_int_var(1,5,'weekday');night=model.new_int_var(0,size,'night')
            model.add_allowed_assignments([code,start_var,end,dayvar,night],
                [(k,d*day_span+clock(ss[0].start_time),d*day_span+clock(ss[-1].end_time),d,sum(is_evening_slot(s) for s in ss)) for k,(d,ss,_) in windows.items()])
            model.add(duration==end-start_var)
            interval=model.new_optional_interval_var(start_var,duration,end,requirement,f'lesson_{u}_{b}')
            if size in previous:model.add(code>previous[size]).only_enforce_if(requirement)
            previous[size]=code
            occupied_codes=[]
            for offset in range(size):
                dummy+=1;position=model.new_int_var(0,dummy,'occupied_position')
                model.add(position==code+offset).only_enforce_if(requirement)
                model.add(position==dummy).only_enforce_if(requirement.Not());occupied_codes.append(position)
            for key in keys:classes[key].append(interval)
            for key in keys:class_codes[key].update(occupied_codes)
            for t in members:
                (patrols if patrol else teachers)[t].append(interval)
                if not patrol:teacher_blocks[t].append((dayvar,night))
                if patrol:patrol_codes[(t,unit[0].class_id)].update(occupied_codes)
                else:teacher_codes[t].update(occupied_codes)
            # 一定只在单个场地上课的资源直接参与时间模型；可选场地由精确子模型匹配。
            for part,(rs,o) in enumerate(room_parts):
                if not any(parallel_sports(r,context.courses.get(o.course_id)) for r in rs):
                    room_pool_intervals.append((frozenset(r.id for r in rs),interval))
                if len(rs)==1 and not parallel_sports(rs[0],context.courses.get(o.course_id)):
                    fixed_rooms[rs[0].id].append(interval);room_codes[rs[0].id].extend(occupied_codes)
            for day in WEEKDAYS:
                same=model.new_bool_var('same_day');model.add(dayvar==day).only_enforce_if(same);model.add(dayvar!=day).only_enforce_if(same.Not())
                unit_days[(u,day)].append(same)
            blocks.append((unit,size,code,windows,requirement,physical,dayvar,night));nights.append(night)
        if patrol:
            for day in WEEKDAYS:model.add(sum(unit_days[(u,day)])<=2).only_enforce_if(requirement)
    for resource in [classes,teachers,fixed_rooms]:
        for intervals in resource.values():model.add_no_overlap(intervals)
    # 候选机房必须在时间求解时一起占用容量，不能先排出撞满机房的时间表，
    # 再靠场地子问题逐条排除重试。精确分配仍由子问题复核，不放宽场地约束。
    slot_positions={s.id:i for i,s in enumerate(base.slots)}
    for pool in {p for p,_ in room_pool_intervals if len(p)>1}:
        intervals=[interval for candidates,interval in room_pool_intervals if candidates<=pool]
        for entry in entries:
            if entry.room_id not in pool or entry.start_slot_id not in slot_positions:continue
            ss=base._slot_block(slot_positions[entry.start_slot_id],entry.consecutive_periods)
            if ss:
                intervals.append(model.new_fixed_size_interval_var(entry.weekday*day_span+clock(ss[0].start_time),
                    clock(ss[-1].end_time)-clock(ss[0].start_time),'locked_room_capacity'))
        model.add_cumulative(intervals,[1]*len(intervals),len(pool))
    for resource in [class_codes,teacher_codes,room_codes]:
        for positions in resource.values():model.add_all_different(list(positions))
    for (teacher,_),positions in patrol_codes.items():model.add_all_different(list(teacher_codes[teacher]|positions))
    for t,intervals in patrols.items():
        for duty in intervals:
            for lesson in teachers[t]:model.add_no_overlap([duty,lesson])
    for t,load in teacher_load.items():
        profile=context.teacher_profiles.get(t);locked=sum(len(base.teacher_periods[(t,d)]) for d in WEEKDAYS)
        if profile and profile.max_weekly_periods and load+locked>profile.max_weekly_periods:
            return fail('INFEASIBLE',f'{context.teacher_name(t)} 的课时超过每周上限',
                        [o.offering_no for unit in units for o in unit if t in base._teachers_of(o)])
    # 同学校、同学期已有课表只提供初始搜索提示，绝不当作锁定约束。
    # 有冲突的旧位置仍须移动；提示不能替代完整模型或独立结果校验。
    from .self_study_rule import is_rule_offering
    reference=defaultdict(set);used=defaultdict(set);hints=0
    patrol_by_class={o.class_id:o.id for unit in units for o in unit if getattr(o,'is_self_study_patrol',False)}
    locked_ids={e.id for e in entries}
    positions={s.id:i for i,s in enumerate(base.slots)}
    for entry in getattr(context,'solver_reference_entries',()):
        if entry.id in locked_ids or entry.start_slot_id not in positions:continue
        offering=context.offerings.get(entry.offering_id)
        if offering is None:continue
        oid=patrol_by_class.get(offering.class_id) if is_rule_offering(context,offering) else offering.id
        start=positions[entry.start_slot_id]
        reference[oid,entry.weekday].update(s.id for s in base.slots[start:start+entry.consecutive_periods])
    hinted={}
    for index,(unit,size,code,windows,requirement,*_) in enumerate(blocks):
        for value,(day,slots,_) in sorted(windows.items()):
            ids={s.id for s in slots}
            if all(ids<=reference[o.id,day] and not ids&used[o.id,day] for o in unit):
                model.add_hint(code,value);hints+=1;hinted[index]=value
                for o in unit:used[o.id,day].update(ids)
                break
    solver=cp_model.CpSolver();solver.parameters.max_time_in_seconds=time_limit
    solver.parameters.cp_model_probing_level=0
    solver.parameters.stop_after_first_solution=True
    if hints:solver.parameters.repair_hint=True
    solver.parameters.num_search_workers=max(1,min(workers,8));solver.parameters.random_seed=0
    deadline=monotonic()+time_limit
    def capture(current):
        selected=[]
        for unit,size,code,windows,requirement,physical,_,_ in blocks:
            value=current.value(code);day,slots,choices=windows[value]
            at=model.new_bool_var('placement');model.add(code==value).only_enforce_if(at);model.add(code!=value).only_enforce_if(at.Not())
            selected.append((unit,day,slots,at,choices,physical))
        return assign_rooms(selected,context,atoms,cp_model,workers)
    while True:
        solver.parameters.max_time_in_seconds=max(.01,deadline-monotonic())
        status=solver.solve(model)
        if status not in {cp_model.OPTIMAL,cp_model.FEASIBLE}:break
        chosen,cut,room_status=capture(solver)
        if chosen is not None:break
        if room_status=='INFEASIBLE' and cut and monotonic()<deadline:model.add(sum(cut)<len(cut));continue
        status=cp_model.UNKNOWN;break
    if status not in {cp_model.OPTIMAL,cp_model.FEASIBLE}:
        if status==cp_model.INFEASIBLE:
            core=[o.offering_no for lit in solver.sufficient_assumptions_for_infeasibility() for o in requirements.get(lit,())]
            # 常规并行求解不使用假设，返回完整约束集合；不冒充最小冲突核。
            if not core:core=[o.offering_no for unit in units for o in unit]
            return fail('INFEASIBLE','全局校验确认当前约束无法同时满足，请核对这些课程的课时、共同时间及场地',core)
        return fail('UNKNOWN' if status==cp_model.UNKNOWN else 'INVALID','搜索时间内尚未找到完整课表，未证明无解' if status==cp_model.UNKNOWN else '排课约束模型无效')
    first_seconds=monotonic()-started;best_night=solver.value(sum(nights));hint_values=list(solver.response_proto.solution)
    def warm_start():
        model.clear_hints()
        for i,value in enumerate(hint_values):model.add_hint(model.get_int_var_from_proto_index(i),value)
    if optimize_seconds>0 and nights:
        solver.parameters.stop_after_first_solution=False
        warm_start();model.minimize(sum(nights));solver.parameters.max_time_in_seconds=optimize_seconds/2;status=solver.solve(model)
        if status in {cp_model.OPTIMAL,cp_model.FEASIBLE}:
            values=list(solver.response_proto.solution)
            candidate,_,_=capture(solver)
            if candidate is not None:chosen=candidate;best_night=solver.value(sum(nights));hint_values=values
        model.add(sum(nights)<=best_night);day_squares=[];period_squares=[];day_counts=[];period_counts=[]
        population=night_eligible|{t for t,_ in base.fixed_evenings}
        for teacher in population:
            items=teacher_blocks[teacher];nightdays=[]
            for day in WEEKDAYS:
                if base.fixed_evenings.get((teacher,day)):nightdays.append(1);continue
                onday=[]
                for d,n in items:
                    isday=model.new_bool_var('night_on_day')
                    model.add(d==day).only_enforce_if(isday);model.add(n>0).only_enforce_if(isday)
                    same=model.new_bool_var('same');late=model.new_bool_var('late')
                    model.add(d==day).only_enforce_if(same);model.add(d!=day).only_enforce_if(same.Not())
                    model.add(n>0).only_enforce_if(late);model.add(n==0).only_enforce_if(late.Not())
                    model.add_bool_or([same.Not(),late.Not(),isday]);onday.append(isday)
                if onday:
                    used=model.new_bool_var('night_day');model.add_max_equality(used,onday);nightdays.append(used)
            count=model.new_int_var(0,5,'night_days');model.add(count==sum(nightdays))
            square=model.new_int_var(0,25,'night_days_squared');model.add_multiplication_equality(square,[count,count]);day_counts.append(count);day_squares.append(square)
            locked=sum(len(base.fixed_evenings.get((teacher,d),())) for d in WEEKDAYS)
            bound=max(1,teacher_load[teacher]+locked)
            periods=model.new_int_var(0,bound,'night_periods');model.add(periods==sum(n for _,n in items)+locked)
            ps=model.new_int_var(0,bound*bound,'night_periods_squared');model.add_multiplication_equality(ps,[periods,periods]);period_counts.append(periods);period_squares.append(ps)
        total_days=model.new_int_var(0,5*len(population),'total_night_days');model.add(total_days==sum(day_counts))
        total_ds=model.new_int_var(0,(5*len(population))**2,'total_night_days_squared');model.add_multiplication_equality(total_ds,[total_days,total_days])
        pbound=sum(max(1,teacher_load[t]+sum(len(base.fixed_evenings.get((t,d),())) for d in WEEKDAYS)) for t in population)
        total_periods=model.new_int_var(0,pbound,'total_night_periods');model.add(total_periods==sum(period_counts))
        total_ps=model.new_int_var(0,pbound*pbound,'total_night_periods_squared');model.add_multiplication_equality(total_ps,[total_periods,total_periods])
        model.minimize(100*(len(population)*sum(day_squares)-total_ds)+10*(len(population)*sum(period_squares)-total_ps))
        warm_start();solver.parameters.max_time_in_seconds=optimize_seconds/2;status=solver.solve(model)
        if status in {cp_model.OPTIMAL,cp_model.FEASIBLE}:
            candidate,_,_=capture(solver)
            if candidate is not None:chosen=candidate
    checked=ScheduleSolver(context,entries)
    for unit,day,slots,rooms,physical in sorted(chosen,key=lambda b:(b[1],b[2][0].start_time,b[0][0].offering_no)):
        rooms=[rooms[0]]*len(unit) if physical else rooms
        failure=checked._hard_ok(unit,day,slots,rooms)
        if failure:raise AppException('全局结果未通过独立约束校验：'+failure,409)
        score,reasons=checked._score(unit,day,slots,rooms)
        for o,r in zip(unit,rooms):checked._mark_busy(o,day,{s.id for s in slots},r.id)
        result.blocks.append(SolveBlock([o.id for o in unit],day,slots[0].id,len(slots),[r.id for r in rooms],score,reasons))
    result.diagnostics=base._diagnostics(options)
    result.stats=dict(engine='cp_sat',solution_status='FEASIBLE',complete=True,wall_time_seconds=round(monotonic()-started,3),
        feasible_seconds=round(first_seconds,3),reference_hints=hints,units=len(units),blocks=len(result.blocks),scheduled_periods=sum(b.consecutive_periods for b in result.blocks),
        unplaced=0,skipped=len(skipped),blocked_reasons={},locked_entries=len(entries),occupancy=checked._occupancy(),
        selected_classes=len({o.class_id for unit in units for o in unit}),selected_offerings=sum(map(len,units)),remaining_periods=0,attempts=1)
    return result
