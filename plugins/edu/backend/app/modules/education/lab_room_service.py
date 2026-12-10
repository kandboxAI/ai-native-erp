"""场地与实训室共用 EduRoom；写入随调用者事务提交，不另建副本或后台同步。"""

from app.core.exceptions import AppException

from . import lab_room_repository as repository
from .models import EduResLab

LAB_ROOM_TYPES = ("training_room", "computer_lab")


def require_unchanged_number(payload, field, current, label):
    if field in payload and str(payload[field] or "").strip() != str(current or "").strip():
        raise AppException(f"{label}创建后不可修改", status_code=409)


async def validate_room_change(session, room, payload):
    require_unchanged_number(payload, "room_no", room.room_no, "场地编号")
    if "room_no" in payload:
        payload["room_no"] = room.room_no
    lab = await repository.lab_by_room(session, room.id, room.org_id)
    if lab is None:
        return
    if payload.get("room_type_code", room.room_type_code) not in LAB_ROOM_TYPES:
        reason = await repository.type_conversion_blocker(session, room.id)
        if reason:
            raise AppException(f"暂不能修改场地类型：{reason}，再修改场地类型", status_code=409)


def prepare_details(details, room_type, user):
    values = {key: value for key, value in (details or {}).items() if value is not None}
    if not values:
        return None
    if room_type not in LAB_ROOM_TYPES:
        raise AppException("只有机房或实训室类型可以维护实训室扩展信息", status_code=422)
    if "education:lab:manage" not in user.permissions:
        raise AppException("维护实训室扩展信息需要实训室管理权限", status_code=403)
    return values


async def sync_from_room(session, room_id, user, *, status_changed=False, details=None):
    """基础场地保存后的公开能力；父场地已完成权限、范围及并发校验。"""
    room = await repository.room_by_id(session, room_id)
    if room is None:
        return
    from .lesson_resource_todos import changed
    if room.room_type_code not in LAB_ROOM_TYPES:
        # 类型纠错保留父场地、编号和历史，仅归档其自有实训室扩展。
        lab = await repository.lab_by_room(session, room.id, room.org_id)
        if lab is not None:
            reason = await repository.type_conversion_blocker(session, room.id)
            if reason:
                raise AppException(f"暂不能修改场地类型：{reason}，再修改场地类型", status_code=409)
            await retire_deleted_room_archives(session, room.id, room.org_id, user)
            return
        await changed(session, room.org_id)
        return
    lab = await repository.lab_by_room(session, room.id, room.org_id)
    values = details or {}
    if lab is not None:
        require_unchanged_number(values, "lab_no", lab.lab_no,
                                 "机房编号" if room.room_type_code == "computer_lab" else "实训室编号")
    if lab is None:
        from .repository import next_entity_code
        from .lab_repository import lab_no_taken

        await repository.lock_numbers(session, room.org_id)
        lab_no = (values.get("lab_no") or "").strip() or await next_entity_code(
            session, table=EduResLab, field="lab_no", prefix="SX", org_id=room.org_id,
        )
        if await lab_no_taken(session, room.org_id, lab_no):
            raise AppException(f"实训室编号 {lab_no} 已存在", status_code=409)
        lab = await repository.add_lab(session, dict(
            org_id=room.org_id, room_id=room.id, lab_no=lab_no,
            planned_machine_count=0, open_status_code="open" if room.is_active else "closed",
            created_by=user.user_id, updated_by=user.user_id,
        ))
    elif status_changed:
        # 仅显式切换启停时同步；改名称或容量不会意外结束维护状态。
        lab.open_status_code = "open" if room.is_active else (
            "maintenance" if lab.open_status_code == "maintenance" else "closed"
        )
        lab.updated_by = user.user_id

    if values:
        from .lab_capacity_service import require_planned_capacity
        await require_planned_capacity(session, lab, values.get('planned_machine_count'))
        for key, field in {"building_name": "building_name", "manager_name": "manager_name_snapshot",
                           "planned_machine_count": "planned_machine_count", "remark": "remark"}.items():
            if key in values:
                setattr(lab, field, values[key])
        if values.get("open_status_code"):
            lab.open_status_code = values["open_status_code"]
        lab.updated_by = user.user_id

    await changed(session, room.org_id)


async def require_room_reference(session, room_id, org_id):
    if not await repository.require_selectable_reference(session, room_id, org_id):
        raise AppException("所选场地已停用、维护中或不属于当前组织，请重新选择", status_code=409)


async def retire_deleted_room_archives(session, room_id, org_id, user):
    """场地删除派生动作，复用父场地删除授权及同一事务，不单独提交。"""
    from app.framework.db.models import utc_now
    now = utc_now()
    for lab in await repository.archives_for_room_deletion(session, room_id, org_id):
        lab.deleted_at = now
        lab.deleted_by = user.user_id
        lab.updated_at = now
        lab.updated_by = user.user_id
        lab.open_status_code = 'closed'
    from .lesson_resource_todos import changed
    await changed(session, org_id)
