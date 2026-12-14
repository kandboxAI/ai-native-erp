"""已鉴权场地归属变更的锁、编号检查和布尔引用契约。"""
from sqlalchemy import literal, or_, select, union_all
from sqlalchemy.exc import OperationalError, ProgrammingError

from app.auth.scope_filters import scoped_conditions
from app.core.exceptions import AppException

from .models import EduRoom, EduResLab, EduResLabDevice


async def authorized_room(session, room_id, user, permission):
    return (await session.exec(select(EduRoom).where(
        EduRoom.id == room_id, *scoped_conditions(EduRoom, user, permission),
    ).with_for_update())).scalar_one_or_none()


async def contents(session, room_id):
    # 含已删除档案/设备，避免改完父场地后留下跨机构的子记录。
    labs = (await session.exec(select(EduResLab).where(EduResLab.room_id == room_id)
        .order_by(EduResLab.id).with_for_update())).scalars().all()
    devices = (await session.exec(select(EduResLabDevice).where(EduResLabDevice.room_id == room_id)
        .order_by(EduResLabDevice.id).with_for_update())).scalars().all()
    return labs, devices


async def require_no_business_references(session, room_id, lab_ids, device_ids):
    """复用主数据显式外键的最小存在性契约；包括历史、软删除和隐藏范围。"""
    from .master_data_repository import reference_columns
    branches = []
    owned = {EduResLab.__tablename__, EduResLabDevice.__tablename__}
    for target, ids in ((EduRoom, [room_id]), (EduResLab, lab_ids), (EduResLabDevice, device_ids)):
        if not ids:
            continue
        for table, columns in reference_columns(target.__table__):
            if target is EduRoom and table.name in owned:
                continue
            branches.append(select(literal(True)).select_from(table).where(
                or_(*(column.in_(ids) for column in columns))))
    if not branches:
        return
    try:
        referenced = (await session.exec(union_all(*branches).limit(1))).first() is not None
    except (OperationalError, ProgrammingError) as exc:
        raise AppException('无法完整核对场地关联资料，未修改归属机构，请检查数据库结构后重试', status_code=409) from exc
    if referenced:
        raise AppException('该场地或设备已有教学、使用安排、维修等业务或历史记录引用，'
                           '不能直接变更归属机构，请先核对关联业务', status_code=409)


async def number_conflicts(session, org_id, room, labs, devices):
    """只返回来源记录已有编号的占用结论，不披露目标设备或人员资料。"""
    conflicts = []
    room_numbers = (await session.exec(select(EduRoom.room_no).where(
        EduRoom.org_id == org_id, EduRoom.id != room.id, EduRoom.deleted_at.is_(None),
        EduRoom.room_no == room.room_no))).scalars().all()
    conflicts.extend(dict(field='room_no', label='场地编号', number=number) for number in room_numbers)
    for table, rows, column, label in (
        (EduResLab, labs, 'lab_no', '机房编号' if room.room_type_code == 'computer_lab' else '实训室编号'),
        (EduResLabDevice, devices, 'asset_no', '设备资产编号'),
    ):
        numbers = [getattr(row, column) for row in rows if row.deleted_at is None]
        if numbers:
            occupied = (await session.exec(select(getattr(table, column)).where(
                table.org_id == org_id, table.room_id != room.id, table.deleted_at.is_(None),
                getattr(table, column).in_(numbers)).distinct().order_by(getattr(table, column)))).scalars().all()
            conflicts.extend(dict(field=column, label=label, number=number) for number in occupied)
    return conflicts


async def replacement_numbers(session, table, field, prefix, org_id, count, reserved):
    """沿用现有机构编号序列，并避开本次保留的迁入编号；调用方已持有编号锁。"""
    from .repository import next_entity_code
    first = await next_entity_code(session, table=table, field=field, prefix=prefix, org_id=org_id)
    sequence = int(first[len(prefix):])
    reserved = set(reserved)
    result = []
    while len(result) < count:
        number = f'{prefix}{sequence:04d}'
        if number not in reserved:
            result.append(number)
            reserved.add(number)
        sequence += 1
    return result
