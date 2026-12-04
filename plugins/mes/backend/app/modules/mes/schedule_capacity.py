"""逐道工序的必要产能条件；只证明明显不可能，不代替完整CP-SAT求解。"""

from datetime import timedelta
from zoneinfo import ZoneInfo


def earliest_end(windows, start, duration):
    if not duration:
        return start
    return min((max(start, lo) + duration for lo, hi in windows
        if max(start, lo) + duration <= hi), default=None)


def earliest_operation_end(operation, start, count, include_setup):
    work = [window for person in operation["people"] for window in person["work"]]
    machines = [window for machine in operation["machines"] for window in machine["work"]]
    if include_setup and operation["setup"]:
        end = earliest_end(work, start, operation["setup"])
        if machines and end is not None:
            machine_end = earliest_end(machines, start, operation["setup"])
            end = max(end, machine_end) if machine_end is not None else None
        if end is None:
            return None, "准备", operation["setup"], start
        start = end
    run = operation["run"]
    load, unload = operation["load"], operation["unload"]
    run_windows = work
    if machines and operation.get("lunch"):
        run_windows = [window for person in operation["people"] for window in person["auto"]]
    for _ in range(count):
        if not machines:
            end = earliest_end(work, start, run)
            if end is None:
                return None, "单件加工或检验", run, start
        else:
            duration = load + run + unload
            machine_end = earliest_end(machines, start, duration)
            if machine_end is None:
                return None, "单件设备占用（含装卸）", duration, start
            end = start
            for stage, windows, minutes in (("装料", work, load), ("单件加工", run_windows, run), ("卸料", work, unload)):
                next_end = earliest_end(windows, end, minutes)
                if next_end is None:
                    return None, stage, minutes, end
                end = next_end
            end = max(end, machine_end)
        start = end
    return start, None, None, None


def route_blockers(problem, labels, origin):
    """按快照推算乐观的最早时间，找出即使独占资源也无法通过的工序。"""
    if not problem.get("orders"):
        return []
    local_tz = ZoneInfo("Asia/Shanghai")
    issues = []

    def at(offset):
        return (origin + timedelta(minutes=offset)).astimezone(local_tz).strftime("%m月%d日 %H:%M")

    def advance(operation, title, ready, batch, count, include_setup):
        if operation["kind"] == "external":
            returned = operation["external_returns"][batch]
            if returned < ready:
                issues.append(f"{title}预计 {at(returned)} 回厂，但前序及放行最早 {at(ready)} 完成。请核对供应商回厂时间。")
                return None
            ready = returned
        else:
            ready, stage, duration, earliest = earliest_operation_end(operation, ready, count, include_setup)
            if ready is None:
                issues.append(f"{title}最早从 {at(earliest)} 安排{stage}，排程窗口内没有满足连续 {duration} 分钟的可用时段。"
                    "请核对工时、人员或设备日历及窗口结束时间。")
                return None
        if inspection := operation.get("after_inspection"):
            suffix = "回厂检验" if operation["kind"] == "external" else "工序放行检验"
            return advance(inspection, f"{title} / {suffix}", ready, batch, count, include_setup)
        return ready

    for order in problem["orders"]:
        ready = order["ready"]
        order_no = labels["order"][order["id"]]
        remaining_only = order.get("remaining_only", False)
        batches = [] if remaining_only else [("first", "首件", 1)]
        if order["quantity"] > 1:
            batches.append(("remaining", "剩余批量", order["quantity"] - 1))
        for batch, batch_label, count in batches:
            for operation in order["operations"]:
                name = labels["operation"].get(operation["id"], "工序")
                ready = advance(operation, f"{order_no} / {name} / {batch_label}", ready, batch, count,
                    batch == "first" or remaining_only)
                if ready is None:
                    break
            if ready is not None and (inspection := order.get("inspection")):
                ready = advance(inspection, f"{order_no} / {batch_label}独立检验", ready, batch, count, True)
            if ready is None:
                break
    return issues


def available_minutes(windows):
    """资格与日历可能给出重叠区间，按并集计算，不能重复累加。"""
    total = 0
    end = None
    for start, finish in sorted(windows):
        if finish <= start:
            continue
        total += max(0, finish - max(start, end if end is not None else start))
        end = max(end if end is not None else finish, finish)
    return total


def capacity_issues(orders, labels):
    issues = []

    def check(operation, title, count):
        if operation["kind"] != "external":
            required = count * (operation["run"] + operation["load"] + operation["unload"])
            required += operation["setup"]
            shortages = []
            # 同一道工序在首件与剩余批量固定人员；一人两机不会缩短本工序的逐件耗时。
            key = "auto" if operation.get("lunch") else "work"
            people = operation["people"]
            if people:
                capacity = max(available_minutes(p[key]) for p in people)
                if required > capacity:
                    shortages.append(f"候选人员最多可用{capacity}分钟")
            machines = operation["machines"]
            if operation["kind"] == "machine" and machines:
                capacity = max(available_minutes(m["work"]) for m in machines)
                if required > capacity:
                    shortages.append(f"单台候选设备最多可用{capacity}分钟")
            if shortages:
                issues.append(f"{title}：安排{count}件，含准备和装卸至少需要{required}分钟；{'，'.join(shortages)}。"
                    "本工序固定人员和设备，不按候选数量累加产能；请核对单件工时或排程窗口")
        if operation.get("after_inspection"):
            check(operation["after_inspection"], title + " / 独立检验", count)

    for order in orders:
        count = order["quantity"] - (1 if order.get("remaining_only") else 0)
        if count <= 0:
            continue
        name = labels["order"].get(order["id"], "工单")
        for index, operation in enumerate(order["operations"], 1):
            operation_name = labels["operation"].get(operation["id"], "工序")
            check(operation, f"{name} / 第{index}道 {operation_name}", count)
        if order.get("inspection"):
            # 独立的首件检验与最终检验可分别选择资源，不能错误要求由同一人完成全部件数。
            for key, quantity in (("首件检验", 0 if order.get("remaining_only") else 1), ("最终检验", order["quantity"] - 1)):
                if quantity > 0:
                    check(order["inspection"], f"{name} / {key}", quantity)
    return issues
