"""方案风险投影。无权查看的占用来源仅提供设备和时间。"""
from bisect import bisect_right
from collections import defaultdict
from datetime import datetime, time, timedelta
from math import ceil
from zoneinfo import ZoneInfo


TZ = ZoneInfo("Asia/Shanghai")
BOTTLENECK_PERCENT = 90


def equipment_windows(problem):
    if "equipment_windows" in problem:
        return problem["equipment_windows"]
    # 旧方案保留在各候选工艺中的设备日历。
    windows = {}
    for order in problem.get("orders", []):
        operations = order["operations"]
        inspection = [op["after_inspection"] for op in operations if op.get("after_inspection")]
        if order.get("inspection"):
            inspection.append(order["inspection"])
        for operation in operations + inspection:
            for machine in operation["machines"]:
                windows[machine["id"]] = machine["work"]
    return windows


def merge(intervals):
    result = []
    for start, end in sorted(intervals):
        if result and start <= result[-1][1]:
            result[-1] = (result[-1][0], max(end, result[-1][1]))
        else:
            result.append((start, end))
    return result


def overlap(a, b):
    start, end = max(a[0], b[0]), min(a[1], b[1])
    return (start, end) if start < end else None


def occupied_minutes(intervals, window):
    clipped = [part for interval in intervals if (part := overlap(interval, window))]
    return round(sum(end - start for start, end in merge(clipped)), 2)


def closed_periods(work, period):
    start, end = period
    for opens, closes in work:
        if closes <= start:
            continue
        if opens >= end:
            break
        if start < opens:
            yield start, opens
        start = min(end, closes)
    if start < end:
        yield start, end


def project_risks(plan, pairs, segments, names, problem, now, is_current, visible_bookings=()):
    origin = plan.window_start_at
    by_row = {row.id: (row, task, order) for row, task, order in pairs}
    by_device = defaultdict(list)
    for device, start, end, order_no, name in visible_bookings:
        by_device[str(device)].append((start, end, order_no, name))
    stage_intervals = defaultdict(list)
    for stage in segments:
        if stage.equipment_id and stage.is_equipment_occupied:
            offset = tuple((value - origin).total_seconds() / 60
                           for value in (stage.planned_start_at, stage.planned_end_at))
            stage_intervals[str(stage.equipment_id)].append((offset, stage))

    def operation(stage):
        row, _, order = by_row[stage.plan_operation_id]
        return {"plan_operation_id": row.id, "work_order_id": order.id,
                "work_order_no": row.work_order_no_snapshot, "operation_name": row.operation_name_snapshot}

    def at(offset):
        return origin + timedelta(minutes=offset)

    windows = equipment_windows(problem)
    reservations = problem.get("reservations", {}).get("machine", {})
    unknown = set(problem.get("unknown_equipment_ids", []))
    first_day = origin.astimezone(TZ).date()
    last_day = (plan.window_end_at - timedelta(microseconds=1)).astimezone(TZ).date()
    days = [first_day + timedelta(days=offset) for offset in range((last_day - first_day).days + 1)]
    conflicts, loads = [], []
    for equipment_id, intervals in stage_intervals.items():
        intervals.sort(key=lambda entry: entry[0])
        label = names.get(intervals[0][1].equipment_id) or intervals[0][1].equipment_name_snapshot or "设备名称未维护"
        work = merge(windows.get(equipment_id, []))
        reserved = merge(reservations.get(equipment_id, []))
        reserved_ends = [end for _, end in reserved]
        device = dict(equipment_id=equipment_id, equipment_name=label)

        def add_conflict(kind, period, stage, other=None):
            start, end = at(period[0]), at(period[1])
            sources = sorted({(order_no, name) for first, last, order_no, name in by_device[equipment_id]
                              if first < end and last > start}) if kind == "reserved" else []
            conflicts.append(dict(**device, kind=kind, start_at=start, end_at=end,
                                  operation=operation(stage), other_operation=operation(other) if other else None,
                                  visible_sources=[dict(work_order_no=order_no, operation_name=name) for order_no, name in sources]))

        active = []
        for period, stage in intervals:
            active = [(other_time, other) for other_time, other in active if other_time[1] > period[0]]
            for other_time, other in active:
                add_conflict("overlap", overlap(period, other_time), stage, other)
            active.append((period, stage))
            if is_current and stage.planned_end_at <= now:
                continue
            start_index = bisect_right(reserved_ends, period[0])
            for index in range(start_index, len(reserved)):
                other_time = reserved[index]
                if other_time[0] >= period[1]:
                    break
                add_conflict("reserved", overlap(period, other_time), stage)
            if equipment_id in unknown:
                add_conflict("unknown", period, stage)
            elif equipment_id in windows:
                for gap in closed_periods(work, period):
                    add_conflict("calendar", gap, stage)

        planned = [interval for interval, _ in intervals]
        for day in days:
            start = (datetime.combine(day, time.min, TZ) - origin).total_seconds() / 60
            day_window = (start, start + 1440)
            planned_minutes = occupied_minutes(planned, day_window)
            available = occupied_minutes(work, day_window) if equipment_id in windows else None
            other_minutes = occupied_minutes(reserved, day_window)
            used = occupied_minutes(planned + reserved, day_window)
            percent = 100 * used / available if available and equipment_id not in unknown else None
            loads.append(dict(**device, day=day, planned_minutes=planned_minutes, other_minutes=other_minutes,
                              available_minutes=available if equipment_id not in unknown else None,
                              load_percent=round(percent, 1) if percent is not None else None,
                              is_bottleneck=percent is not None and percent >= BOTTLENECK_PERCENT))

    orders = defaultdict(list)
    for row, _, order in pairs:
        orders[str(order.id)].append(row)
    delays = []
    for completion in plan.result_snapshot.get("completions", []):
        rows = orders.get(str(completion.get("work_order_id")))
        due = completion.get("due_at")
        shipping = completion.get("shipping_release_at") if completion.get("shipping_complete") else None
        estimated = shipping or completion.get("inspection_release_at")
        if not (rows and due and estimated):
            continue
        due, estimated = datetime.fromisoformat(due), datetime.fromisoformat(estimated)
        if estimated <= due:
            continue
        related = [row for row in rows if row.planned_end_at and row.planned_end_at > due]
        last = max((row for row in rows if row.planned_end_at), key=lambda row: row.planned_end_at, default=None)
        delays.append(dict(work_order_id=rows[0].work_order_id, work_order_no=rows[0].work_order_no_snapshot,
                           due_at=due, estimated_at=estimated, basis="shipping" if shipping else "inspection",
                           delay_minutes=ceil((estimated - due).total_seconds() / 60),
                           operations=[dict(plan_operation_id=row.id, operation_name=row.operation_name_snapshot)
                                       for row in (related or ([last] if last else []))]))
    loads.sort(key=lambda row: (not row["is_bottleneck"], -(row["load_percent"] or 0), row["day"], row["equipment_name"]))
    conflicts.sort(key=lambda row: (row["start_at"], row["equipment_name"]))
    delays.sort(key=lambda row: (-row["delay_minutes"], row["work_order_no"]))
    return dict(is_current=is_current, bottleneck_percent=BOTTLENECK_PERCENT, loads=loads,
                conflict_total=len(conflicts), conflicts=conflicts[:200], delays=delays)
