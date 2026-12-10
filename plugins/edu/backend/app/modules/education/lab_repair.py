"""教育侧维修适配：后勤工单为状态源，回传和设备恢复在同一事务内完成。"""

from app.modules.repair_order.integration import register_change_handler, register_file_reader, register_source

from . import lab_repository as repository

FAULT_STATUS = {
    "pending": "reported", "processing": "repairing", "outsourced": "repairing",
    "pending_acceptance": "pending_acceptance", "completed": "completed",
    "cancelled": "cancelled", "rejected": "rejected", "scrapped": "scrapped",
}


def project_fault(fault, state):
    """列表使用工单实时摘要，兼容旧记录；只返回副本，不隐式回写历史数据。"""
    if state is None:
        return fault
    return fault.model_copy(update={
        "status_code": FAULT_STATUS[state["status_code"]],
        "handler_name": state["handler_name"], "accepted_at": state["accepted_at"],
        "repair_started_at": state["accepted_at"], "completed_at": state["completed_at"],
        "repair_note": state["completion_note"],
    })


def project_device(device, faults):
    related = [item for item in faults if item.device_id == device.id]
    active = next((item for item in related if item.status_code in repository.OPEN_FAULT_STATUS), None)
    if active is not None:
        value = {"reported": "fault_pending", "waiting_parts": "waiting_parts"}.get(active.status_code, "repairing")
        if device.status_code in {"disabled", "scrapped"}:
            value = device.status_code
        return device.model_copy(update={"status_code": value, "current_fault_id": active.id})
    current = next((item for item in related if item.id == device.current_fault_id), None)
    if current is None:
        return device
    value = device.status_code
    if current.status_code == "completed" and value not in {"disabled", "scrapped"}:
        value = "available"
    elif current.status_code in {"cancelled", "rejected"}:
        value = "scrapped" if value == "scrapped" else "disabled"
    elif current.status_code == "scrapped":
        value = "scrapped"
    return device.model_copy(update={"status_code": value, "current_fault_id": None})


async def sync_repair(session, order, user) -> None:
    fault = await repository.fault_for_repair(session, order.id, order.org_id)
    if fault is None:
        return
    was_scrapped = fault.status_code == "scrapped"
    fault.status_code = FAULT_STATUS[order.status_code]
    fault.handler_name = order.handler_name
    fault.accepted_at = order.accepted_at
    fault.repair_started_at = order.accepted_at
    fault.completed_at = order.completed_at if order.status_code == "completed" else None
    fault.repair_note = order.completion_note or order.reject_reason or order.cancel_reason
    fault.updated_by = user.user_id
    from .lesson_resource_todos import changed
    if fault.device_id is None:
        await changed(session, order.org_id)
        return
    device = await repository.device_for_repair(session, fault.device_id, order.org_id)
    if device is None:
        await changed(session, order.org_id)
        return
    # 旧数据允许存在多次报障；一个工单完成不能覆盖另一未解决故障。
    other = await repository.other_open_fault(session, device.id, fault.id)
    if other is not None:
        device.current_fault_id = other.id
        if device.status_code not in {"disabled", "scrapped"}:
            device.status_code = {"reported": "fault_pending", "waiting_parts": "waiting_parts"}.get(other.status_code, "repairing")
    elif order.status_code == "completed":
        device.current_fault_id = None
        if device.status_code not in {"disabled", "scrapped"}:
            device.status_code = "available"
    elif order.status_code in {"cancelled", "rejected", "scrapped"}:
        device.current_fault_id = None
        device.status_code = "scrapped" if order.status_code == "scrapped" or device.status_code == "scrapped" else "disabled"
    else:
        device.current_fault_id = fault.id
        if was_scrapped and device.status_code == "scrapped":
            # 原报废处置已由所属模块作废，恢复进行中的维修流程。
            device.status_code = "repairing"
        if device.status_code not in {"disabled", "scrapped"}:
            device.status_code = "fault_pending" if order.status_code == "pending" else "repairing"
    device.updated_by = user.user_id
    await changed(session, order.org_id)


register_source("education_lab", "实训室", repository.repair_source_condition)
register_change_handler(sync_repair)
async def can_read_repair_file(session, order_id, user, org_id):
    from app.core.exceptions import AppException
    try:
        if await repository.can_read_repair(session,order_id,user,org_id):
            return True
    except AppException:
        pass
    from .lesson_resource_service import can_read_repair_file as course_reader
    return await course_reader(session,order_id,user,org_id)


register_file_reader(can_read_repair_file)
