"""场地归属纠正：仅重分配冲突编号，随场地保存和变更留痕一起提交。"""
from uuid import UUID

from app.auth.scope_filters import ensure_org_access
from app.core.exceptions import AppException
from app.framework.db.models import utc_now

from . import room_ownership_repository as repository

PERMISSION = 'education:room:transfer'


async def transfer_room(session, room, target_org_id, user, *, details=None):
    target_org_id = UUID(str(target_org_id))
    if room.org_id == target_org_id:
        return []
    for permission in (PERMISSION, 'education:update'):
        if permission not in user.permissions:
            raise AppException('修改场地归属机构需要“修改场地归属机构”及教务修改权限', status_code=403)
        if await repository.authorized_room(session, room.id, user, permission) is None:
            raise AppException('无权修改该场地的归属机构', status_code=403)
        ensure_org_access(user, target_org_id, permission)
    from .organization_rules import ensure_campus_org
    await ensure_campus_org(session, user, target_org_id)
    labs, devices = await repository.contents(session, room.id)
    if labs or devices:
        if 'education:lab:manage' not in user.permissions:
            raise AppException('同步实训室及设备归属需要实训室管理权限', status_code=403)
        for org_id in (room.org_id, target_org_id):
            ensure_org_access(user, org_id, 'education:lab:manage')
    if any(row.org_id != room.org_id for row in [*labs, *devices]):
        raise AppException('场地与档案、设备的机构关联异常，请先核对数据', status_code=409)
    from .lab_room_service import require_unchanged_number
    for lab in labs:
        if lab.deleted_at is None:
            require_unchanged_number(details or {}, 'lab_no', lab.lab_no, '实训室编号')
    # 旧字段未声明外键的来源关系也不能通过迁移丢失后勤归属。
    if any(row.inbound_order_id or row.current_fault_id for row in devices):
        raise AppException('设备已关联后勤入库或故障记录，不能直接变更场地归属机构', status_code=409)
    await repository.require_no_business_references(session, room.id,
        [row.id for row in labs], [row.id for row in devices])
    from .lab_room_repository import lock_numbers
    for org_id in sorted({room.org_id, target_org_id}, key=str):
        await lock_numbers(session, org_id)
    conflicts = await repository.number_conflicts(session, target_org_id, room, labs, devices)
    changes = []
    replacements = []
    from .models import EduRoom, EduResLab, EduResLabDevice
    for table, rows, field, prefix, entity, label in (
        (EduRoom, [room], 'room_no', 'CD', 'room', '场地编号'),
        (EduResLab, labs, 'lab_no', 'SX', 'lab', '机房编号' if room.room_type_code == 'computer_lab' else '实训室编号'),
        (EduResLabDevice, devices, 'asset_no', 'SB', 'device', '设备资产编号'),
    ):
        occupied = {item['number'] for item in conflicts if item['field'] == field}
        affected = [row for row in rows if row.deleted_at is None and getattr(row, field) in occupied]
        if not affected:
            continue
        numbers = await repository.replacement_numbers(session, table, field, prefix, target_org_id,
            len(affected), [getattr(row, field) for row in rows])
        for row, number in zip(affected, numbers, strict=True):
            changes.append(dict(entity_key=entity, record_id=str(row.id), field=field, label=label,
                                before=getattr(row, field), after=number))
            replacements.append((row, field, number))
    # 取号查询全部完成后一起改机构及编号，避免自动 flush 在原机构临时撞号。
    for row, field, number in replacements:
        setattr(row, field, number)
    now = utc_now()
    for row in [room, *labs, *devices]:
        row.org_id = target_org_id
        row.updated_at = now
        row.updated_by = user.user_id
    return changes
