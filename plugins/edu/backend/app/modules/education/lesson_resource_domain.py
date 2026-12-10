"""无数据库的资源容量计算；时间区间为左闭右开，普通数量与指定设备共用实际库存。"""
from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID


@dataclass(frozen=True)
class Demand:
    device_type_code: str
    quantity: int
    device_id: UUID | None = None
    id: UUID | None = None


@dataclass(frozen=True)
class ResourceWindow:
    key: str
    entry_id: UUID | None
    room_id: UUID | None
    class_id: UUID | None
    course_id: UUID | None
    starts_at: datetime
    ends_at: datetime
    demands: tuple[Demand, ...] = ()
    joint_group_no: str | None = None
    booking_id: UUID | None = None
    version_no: int = 0
    plan_id: UUID | None = None
    requirements_confirmed: bool = False
    source: object = field(default=None, compare=False, repr=False)
    usage_type_code: str | None = None
    term_id: UUID | None = None


def mirrors_usage(candidate, usage):
    """Only a positively identified lesson can reuse its own fixed room booking.

    Compare per candidate: a broad fixed booking still protects the rest of its
    time from other classes instead of disappearing from the resource calendar.
    """
    if (not usage.key.startswith('usage:') or usage.usage_type_code not in {'fixed', 'temporary'}
            or not candidate.class_id or not candidate.course_id):
        return False
    if (candidate.class_id, candidate.course_id, candidate.room_id) != (usage.class_id, usage.course_id, usage.room_id):
        return False
    if usage.usage_type_code == 'fixed':
        return usage.starts_at <= candidate.starts_at and candidate.ends_at <= usage.ends_at
    return usage.starts_at == candidate.starts_at and usage.ends_at == candidate.ends_at


def overlaps(a, b):
    return a.starts_at < b.ends_at and b.starts_at < a.ends_at


def same_session(a, b):
    if a.key == b.key:
        return True
    # 同一联班课的场地可以共用；各班设备需求仍分别计量。
    return bool(a.joint_group_no and a.joint_group_no == b.joint_group_no
                and a.starts_at == b.starts_at and a.ends_at == b.ends_at)


def peak_load(candidate, rows, weight):
    """避免把候选课次前半段和后半段的两组预约误加成同时占用。"""
    events = []
    for row in rows:
        count = weight(row)
        if not count or not overlaps(candidate, row):
            continue
        events.extend(((max(candidate.starts_at, row.starts_at), count),
                       (min(candidate.ends_at, row.ends_at), -count)))
    current = peak = 0
    for _, delta in sorted(events, key=lambda event: (event[0], event[1])):
        current += delta
        peak = max(peak, current)
    return peak


def assess(candidate: ResourceWindow, others: tuple[ResourceWindow, ...], devices, *, room_open=True):
    """devices 为当前组织授权父对象下的设备标量；只返回差额，不泄漏其他课次信息。"""
    others = tuple(row for row in others if row.key != candidate.key and overlaps(candidate, row))
    issues, quantities = [], []
    if not candidate.room_id or not room_open:
        issues.append('课程场地已停用、维护或未设置')
    if any(row.room_id == candidate.room_id and not same_session(row, candidate) for row in others):
        issues.append('该时段场地已被其他课程或临时使用占用')
    device_map = {row.id: row for row in devices}
    counts = {}
    for row in devices:
        if (row.room_id == candidate.room_id and row.status_code == 'available' and not row.current_fault_id
                and getattr(row, 'allocation_status_code', 'assigned') == 'assigned'):
            counts[row.device_type_code] = counts.get(row.device_type_code, 0) + 1
    named = {}
    for demand in candidate.demands:
        if demand.device_id:
            named[demand.device_type_code] = named.get(demand.device_type_code, 0) + 1
    for demand in candidate.demands:
        kind = demand.device_type_code
        used = peak_load(candidate, others, lambda row: sum(
            d.quantity for d in row.demands if d.device_type_code == kind and row.room_id == candidate.room_id))
        ordinary = sum(d.quantity for d in candidate.demands if d.device_type_code == kind and not d.device_id)
        free = max(0, counts.get(kind, 0) - used - named.get(kind, 0))
        if demand.device_id:
            device = device_map.get(demand.device_id)
            busy = any(d.device_id == demand.device_id for row in others for d in row.demands)
            usable = bool(device and device.room_id == candidate.room_id and device.device_type_code == kind
                          and device.status_code == 'available' and not device.current_fault_id and not busy
                          and getattr(device, 'allocation_status_code', 'assigned') == 'assigned')
            if not usable:
                issues.append('指定关键设备不可用、不在当前场地或已被占用')
            if ordinary + named.get(kind, 0) + used > counts.get(kind, 0):
                usable = False
                issues.append(f'{kind} 设备总需求超过本时段可用台数')
            available = int(usable)
        else:
            available = free
            if demand.quantity > available:
                issues.append(f'{kind} 需要 {demand.quantity} 台，本时段最多可用 {available} 台')
        quantities.append({'requirement_id': str(demand.id) if demand.id else None,
                           'device_type_code': kind, 'device_id': str(demand.device_id) if demand.device_id else None,
                           'required_quantity': demand.quantity, 'available_quantity': available})
    return {'ready': not issues, 'issues': list(dict.fromkeys(issues)), 'quantities': quantities}
