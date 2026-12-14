"""全局排课入口与精确场地匹配；求解器不访问数据库。"""
from collections import defaultdict
from .course_room_rules import parallel_sports


def solve_global(context, entries, options, **kwargs):
    try:
        from ortools.sat.python import cp_model
    except ImportError as exc:
        from app.core.exceptions import AppException
        raise AppException('自动排课组件尚未安装，请按项目依赖安装 OR-Tools 后重启后端',503) from exc
    from .scheduling_interval_solver import solve_global as solve
    return solve(context,entries,options,**kwargs)


def assign_rooms(selected,context,atoms,cp_model,workers):
    """先尝试直接匹配；不成功时精确求解固定时间的场地分配并返回冲突核心。"""
    records=[]
    for index,(unit,day,slots,x,choices,physical) in enumerate(selected):
        occupied={(day,a) for s in slots for a in atoms[s.id]}
        for part,rooms in enumerate(choices):records.append((index,part,unit[0] if physical else unit[part],rooms,occupied))
    busy=defaultdict(set);exclusive=defaultdict(set);picked={};greedy=True
    for index,part,o,rooms,occupied in sorted(records,key=lambda r:(len(r[3]),-len(r[4]),r[0],r[1])):
        room=next((r for r in rooms if not ((exclusive if parallel_sports(r,context.courses.get(o.course_id)) else busy)[r.id]&occupied)),None)
        if room is None:greedy=False;break
        picked[(index,part)]=room;busy[room.id]|=occupied
        if not parallel_sports(room,context.courses.get(o.course_id)):exclusive[room.id]|=occupied
    if not greedy:
        model=cp_model.CpModel();assumptions={};variables={};normal=defaultdict(list);shared=defaultdict(list)
        for index,p in enumerate(selected):
            requirement=model.new_bool_var(f'placement_{index}');model.add_assumption(requirement);assumptions[requirement.index]=(index,requirement)
        for index,part,o,rooms,occupied in records:
            ys=[];requirement=next(v for i,v in assumptions.values() if i==index)
            for room in rooms:
                y=model.new_bool_var(f'room_{index}_{part}_{room.id}');ys.append(y);variables[(index,part,room.id)]=(room,y)
                target=shared if parallel_sports(room,context.courses.get(o.course_id)) else normal
                for day,a in occupied:target[(room.id,day,a)].append(y)
            model.add(sum(ys)==requirement)
        for key in set(normal)|set(shared):
            if shared[key]:
                used=model.new_bool_var('shared');model.add_max_equality(used,shared[key]);model.add(sum(normal[key])+used<=1)
            else:model.add(sum(normal[key])<=1)
        solver=cp_model.CpSolver();solver.parameters.max_time_in_seconds=5;solver.parameters.num_search_workers=max(1,min(workers,8))
        status=solver.solve(model)
        if status not in {cp_model.OPTIMAL,cp_model.FEASIBLE}:
            if status==cp_model.INFEASIBLE:
                cut=[selected[assumptions[i][0]][3] for i in solver.sufficient_assumptions_for_infeasibility() if i in assumptions]
                return None,cut,'INFEASIBLE'
            return None,[],'UNKNOWN'
        picked={(i,p):room for (i,p,_),(room,y) in variables.items() if solver.value(y)}
    chosen=[(unit,day,slots,[picked[(i,part)] for part in range(len(choices))],physical)
            for i,(unit,day,slots,x,choices,physical) in enumerate(selected)]
    return chosen,[],'FEASIBLE'
