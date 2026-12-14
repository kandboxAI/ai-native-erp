"""规划机位上限；调用者先锁场地、档案，再计数和写设备，保持同一事务。"""
from app.core.exceptions import AppException
from . import lab_repository, lab_room_repository


def occupies_machine_slot(device_type_code, allocation_status_code, status_code):
    return device_type_code == 'computer' and allocation_status_code == 'assigned' and status_code != 'scrapped'


async def validate_device_values(session, user, values, *, original=None):
    from app.modules.dictionary.service import validate_dictionary_item_reference
    for field, code, label, default in (
        ('device_type_code', 'edu_lab_device_type', '设备类型', 'computer'),
        ('allocation_status_code', 'edu_lab_device_allocation', '分配状态', 'assigned'),
        ('status_code', 'edu_lab_device_status', '设备状态', 'available'),
    ):
        if original is not None and (field not in values or values[field] == getattr(original, field)):
            continue
        value = values.get(field) or default
        if not await validate_dictionary_item_reference(session, current_user=user, dict_code=code, item_code=value):
            raise AppException(f'{label}不存在或已停用，请重新选择', status_code=422)


async def lock_device_parent(session, lab, user, permission):
    # 与两个场地编辑入口统一为“场地 → 档案 → 设备”，避免数量校验竞态及反向锁序。
    room = await lab_room_repository.room_by_id(session, lab.room_id, user=user, permission=permission)
    if room is None or room.org_id != lab.org_id:
        raise AppException('设备所属场地不存在或无权维护', status_code=404)
    fresh = await lab_repository.get_lab(session, lab.id, user, permission=permission, for_update=True)
    if fresh is None or fresh.room_id != room.id or fresh.org_id != room.org_id:
        raise AppException('实训室与场地关联已变化，请刷新后重试', status_code=409)
    return fresh


async def occupied_slots(session, org_id, room_id):
    counts = await lab_room_repository.machine_slot_counts(session, [(org_id, room_id)])
    return counts.get((org_id, room_id), 0)


async def require_device_capacity(session, lab, values, *, original=None, quantity=1):
    current = int(original is not None and occupies_machine_slot(
        original.device_type_code, original.allocation_status_code, original.status_code))
    target = int(occupies_machine_slot(
        values.get('device_type_code') or (original.device_type_code if original else 'computer'),
        values.get('allocation_status_code') or (original.allocation_status_code if original else 'assigned'),
        values.get('status_code') or (original.status_code if original else 'available'),
    )) * quantity
    increase = target - current
    # 存量超额允许修备注、维修及减少占位，不允许继续增加。
    if increase <= 0:
        return
    used = await occupied_slots(session, lab.org_id, lab.room_id)
    limit = lab.planned_machine_count
    if used + increase > limit:
        raise AppException(
            f'规划机器数为 {limit} 台，已占用 {used} 台，本次增加 {increase} 台，'
            f'最多还能增加 {max(0, limit - used)} 台。请先核对或调整规划机器数', status_code=409)


async def require_planned_capacity(session, lab, proposed):
    if proposed is None or proposed == lab.planned_machine_count:
        return
    used = await occupied_slots(session, lab.org_id, lab.room_id)
    if proposed < used:
        raise AppException(f'已有 {used} 台计算机占用机位，规划机器数不能设置为 {proposed} 台', status_code=409)
