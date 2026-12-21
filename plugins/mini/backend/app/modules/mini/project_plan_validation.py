"""草案允许未完成的业务关系，生效前必须重新检查。"""
from collections import Counter
from graphlib import CycleError, TopologicalSorter

from app.framework.datetime_local import LOCAL_TIMEZONE
from .project_task_schemas import task_choices
from .task_outline import MAX_DEPTH


def check(plan):
    errors, warnings = [], []
    project = plan.project
    members = {m.ref for m in plan.members}
    tasks = {t.ref: t for t in plan.tasks}
    parents = {t.parent_ref for t in plan.tasks if t.parent_ref}
    leaves = tasks.keys() - parents
    requirements = {r.ref for r in plan.requirements}
    marks = {m.ref for m in plan.milestones}
    counts = Counter()
    priorities = {item["value"] for item in task_choices("mini_project_task_priority")}
    start, end = project.planned_start_date, project.planned_end_date
    if start and end and start > end:
        errors.append("项目计划结束日期早于开始日期")
    if project.priority_code not in priorities:
        errors.append("项目优先级无效")
    if project.manager_ref and project.manager_ref not in members:
        errors.append("项目负责人不在成员中")
    if not tasks:
        errors.append("请至少安排一项任务")

    def refs_valid(refs, allowed):
        return len(set(refs)) == len(refs) and all(ref in allowed for ref in refs)

    def outside(day):
        return (start and day < start) or (end and day > end)

    for t in plan.tasks:
        ref = t.ref
        if t.priority_code not in priorities:
            errors.append(f"任务 {ref} 优先级无效")
        if t.assignee_ref and t.assignee_ref not in members:
            errors.append(f"任务 {ref} 负责人不在成员中")
        if t.parent_ref and t.parent_ref not in tasks:
            errors.append(f"任务 {ref} 上级不存在")
        if ref in parents and (t.requirement_refs or t.predecessor_refs or t.estimated_hours or
                               t.planned_start_at or t.planned_end_at):
            errors.append(f"父任务 {ref} 的需求、依赖、工时和排期请填写在最末级任务")
        if not refs_valid(t.requirement_refs, requirements):
            errors.append(f"任务 {ref} 关联的需求不存在或重复")
        if not refs_valid(t.predecessor_refs, leaves):
            errors.append(f"任务 {ref} 的前置任务必须为不重复的最末级任务")
        counts.update(t.requirement_refs)
        a, b = t.planned_start_at, t.planned_end_at
        if a and b and a > b:
            errors.append(f"任务 {ref} 结束早于开始")
        if any(outside(d.astimezone(LOCAL_TIMEZONE).date()) for d in (a, b) if d):
            warnings.append(f"任务 {ref} 超出项目计划日期")
        for key in t.predecessor_refs:
            prev = tasks.get(key)
            if prev and prev.planned_end_at and a and prev.planned_end_at > a:
                warnings.append(f"任务 {ref} 开始时前置任务 {key} 尚未结束")
                break
    try:
        depth = {}
        for ref in TopologicalSorter({t.ref: [t.parent_ref] if t.parent_ref else [] for t in plan.tasks}).static_order():
            if ref in tasks:
                depth[ref] = depth.get(tasks[ref].parent_ref, 0) + 1
        if max(depth.values(), default=0) > MAX_DEPTH:
            errors.append(f"任务分解不能超过 {MAX_DEPTH} 级")
    except CycleError:
        errors.append("上级任务形成循环")
    try:
        TopologicalSorter({t.ref: t.predecessor_refs for t in plan.tasks}).prepare()
    except CycleError:
        errors.append("任务存在循环依赖")
    for r in plan.requirements:
        if r.milestone_ref and r.milestone_ref not in marks:
            errors.append(f"需求 {r.ref} 的验收节点不存在")
        if counts[r.ref] > 500:
            errors.append(f"需求 {r.ref} 关联任务超过 500 项")
        if not counts[r.ref]:
            warnings.append(f"需求 {r.ref} 未关联任务")
        if not r.acceptance_criteria:
            warnings.append(f"需求 {r.ref} 缺少验收标准")
    if len({m.title for m in plan.milestones}) != len(marks):
        errors.append("里程碑名称重复")
    for m in plan.milestones:
        if not refs_valid(m.task_refs, leaves):
            errors.append(f"里程碑 {m.ref} 只能关联不重复的最末级任务")
        if outside(m.due_date):
            warnings.append(f"里程碑 {m.ref} 超出项目计划日期")
        if any(t and t.planned_end_at and t.planned_end_at.astimezone(LOCAL_TIMEZONE).date() > m.due_date
               for t in (tasks.get(key) for key in m.task_refs)):
            warnings.append(f"里程碑 {m.ref} 有任务晚于验收日期")
    missing = sum(not tasks[key].assignee_ref for key in leaves)
    if missing:
        warnings.append(f"{missing} 项任务未分配负责人")
    return {"errors": errors, "warnings": warnings, "question_count": len(plan.questions), "task_count": len(leaves),
            "estimated_hours": sum(tasks[key].estimated_hours for key in leaves),
            "requirement_count": len(requirements), "milestone_count": len(marks)}
