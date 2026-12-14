"""统一场地与实训室的一对一关联、可用性和事务锁。仅供已鉴权业务调用。"""

from uuid import UUID

from sqlalchemy import exists, func, tuple_
from sqlmodel import select

from app.auth.scope_filters import scoped_conditions, org_column_scope_condition

from .models import EduResLab, EduResLabDevice, EduResLabFault, EduResLabUsage, EduRoom


async def ownership_options(session, user, permission):
    """场地创建的最小机构引用契约；不返回组织联系方式或管理资料。"""
    from app.modules.organization.models import SysOrg
    from .organization_rules import SCHOOL_LEVEL_TYPES, ORG_TYPE_CAMPUS
    condition = org_column_scope_condition(SysOrg.id, user, permission)
    rows = (await session.exec(select(SysOrg.id, SysOrg.org_name).where(
        SysOrg.deleted_at.is_(None), SysOrg.is_active.is_(True),
        SysOrg.org_type_code.in_([*SCHOOL_LEVEL_TYPES, ORG_TYPE_CAMPUS]),
        *([condition] if condition is not None else []),
    ).order_by(SysOrg.sort_no, SysOrg.org_name))).all()
    return [dict(value=str(row.id), label=row.org_name) for row in rows]


def selectable_condition():
    """停用场地及维护/关闭中的实训室不能用于新的教学安排。"""
    blocked = exists(select(EduResLab.id).where(
        EduResLab.room_id == EduRoom.id, EduResLab.org_id == EduRoom.org_id,
        EduResLab.deleted_at.is_(None), EduResLab.open_status_code != "open",
    ))
    return EduRoom.is_active.is_(True) & ~blocked


async def blocked_room_ids(session, org_id):
    return set((await session.exec(select(EduResLab.room_id).where(
        EduResLab.org_id == org_id, EduResLab.deleted_at.is_(None),
        EduResLab.open_status_code != "open",
    ))).all())


async def lock_numbers(session, org_id):
    # 实训室编号跨两个入口生成；锁键包含事务级租户 schema，编号仅在本组织内分配。
    await session.exec(select(func.pg_advisory_xact_lock(func.hashtext(
        func.concat(func.current_schema(), ":edu_lab_room:", str(org_id))
    ))))


async def room_by_id(session, room_id, *, user=None, permission=None):
    conditions = [EduRoom.id == room_id, EduRoom.deleted_at.is_(None)]
    if user is not None:
        conditions.extend(scoped_conditions(EduRoom, user, permission))
    return (await session.exec(select(EduRoom).where(*conditions).with_for_update())).first()


async def lab_by_room(session, room_id, org_id):
    return (await session.exec(select(EduResLab).where(
        EduResLab.room_id == room_id, EduResLab.org_id == org_id,
        EduResLab.deleted_at.is_(None),
    ).with_for_update())).first()


async def archives_for_room_deletion(session, room_id, org_id):
    """父场地已完成删除鉴权、引用和归属检查；只锁其自有未删除扩展。"""
    return (await session.exec(select(EduResLab).where(
        EduResLab.room_id == room_id, EduResLab.org_id == org_id,
        EduResLab.deleted_at.is_(None),
    ).order_by(EduResLab.id).with_for_update())).all()


async def unlinked_rooms(session, user, permission):
    linked = exists(select(EduResLab.id).where(
        EduResLab.room_id == EduRoom.id, EduResLab.deleted_at.is_(None),
    ))
    return list((await session.exec(select(EduRoom).where(
        *scoped_conditions(EduRoom, user, permission),
        EduRoom.room_type_code.in_(("training_room", "computer_lab")), ~linked,
    ).order_by(EduRoom.room_no))).all())


async def add_lab(session, values):
    lab = EduResLab(**values)
    session.add(lab)
    await session.flush()
    return lab


def details_of(lab):
    if lab is None:
        return None
    return dict(lab_no=lab.lab_no, building_name=lab.building_name,
                manager_name=lab.manager_name_snapshot, planned_machine_count=lab.planned_machine_count,
                open_status_code=lab.open_status_code, remark=lab.remark)


async def details_for_rooms(session, room_ids):
    """仅投影已鉴权场地的扩展表单字段，不包含设备、报修或人员联系方式。"""
    if not room_ids:
        return {}
    labs = (await session.exec(select(EduResLab).join(EduRoom, EduRoom.id == EduResLab.room_id).where(
        EduRoom.id.in_(room_ids), EduRoom.deleted_at.is_(None), EduResLab.deleted_at.is_(None),
        EduRoom.org_id == EduResLab.org_id,
    ))).all()
    return {lab.room_id: details_of(lab) for lab in labs}


async def require_selectable_reference(session, room_id, org_id):
    return (await session.exec(select(EduRoom.id).where(
        EduRoom.id == UUID(str(room_id)), EduRoom.org_id == org_id,
        EduRoom.deleted_at.is_(None), selectable_condition(),
    ))).first() is not None


async def live_dependents(session, room_id):
    """已鉴权父场地的布尔引用契约，避免子记录范围隐藏后误删实训室。"""
    from .lab_repository import OPEN_FAULT_STATUS

    for table, label in ((EduResLabDevice, "设备台账"), (EduResLabUsage, "使用安排"),
                         (EduResLabFault, "未结束故障")):
        conditions = [table.room_id == room_id, table.deleted_at.is_(None)]
        if table is EduResLabFault:
            conditions.append(table.status_code.in_(OPEN_FAULT_STATUS))
        if (await session.exec(select(table.room_id).where(*conditions).limit(1))).first() is not None:
            return label
    return None


async def type_conversion_blocker(session, room_id):
    """已锁定并鉴权的父场地：只判断尚在办理的实训业务，不删除历史。"""
    from .lab_repository import OPEN_FAULT_STATUS
    checks = (
        (EduResLabDevice, (EduResLabDevice.status_code != 'scrapped',
                          EduResLabDevice.allocation_status_code != 'unassigned'),
         '还有未移走的实训设备，请先在设备台账中调整分配或办理报废'),
        (EduResLabUsage, (EduResLabUsage.status_code.notin_(['finished', 'cancelled']),),
         '还有未结束的实训室使用安排，请先结束或取消这些安排'),
        (EduResLabFault, (EduResLabFault.status_code.in_(OPEN_FAULT_STATUS),),
         '还有未结束的实训设备故障，请先处理完成'),
    )
    for model, conditions, reason in checks:
        query = select(model.room_id).where(model.room_id == room_id,
            model.deleted_at.is_(None), *conditions).limit(1)
        if (await session.exec(query)).first() is not None:
            return reason
    return None


async def machine_slot_counts(session, org_room_pairs):
    """已鉴权父场地的机位占用聚合；隐藏的子设备也计入上限，不返回设备明细。"""
    if not org_room_pairs:
        return {}
    rows = (await session.exec(select(
        EduResLabDevice.org_id, EduResLabDevice.room_id, func.count(EduResLabDevice.id),
    ).where(
        tuple_(EduResLabDevice.org_id, EduResLabDevice.room_id).in_(org_room_pairs),
        EduResLabDevice.deleted_at.is_(None), EduResLabDevice.device_type_code == 'computer',
        EduResLabDevice.allocation_status_code == 'assigned', EduResLabDevice.status_code != 'scrapped',
    ).group_by(EduResLabDevice.org_id, EduResLabDevice.room_id))).all()
    return {(org_id, room_id): count for org_id, room_id, count in rows}
