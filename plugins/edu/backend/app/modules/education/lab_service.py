"""实训室管理（需求 18 / 批次 P2-3）的服务层。

需求原文：「实训室的设备管理，50 台机器中多少台可用，多少台不可用；实训室给哪些班级使用；
故障报修。」本模块把这三件事落到 `edu_res_lab`（档案）+ `edu_res_lab_device`（设备实例）+
`edu_res_lab_usage`（历史手工占用，只读）+ `edu_res_lab_fault`（故障）四张表上。

关键口径：

1. **可用数不落冗余列**：`可用数 = count(设备.status_code = 'available')`；
   不可用 = 总数 − 可用（含故障待处理、维修中、待配件、停用、报废）。
2. **实训室本体是 `edu_room`**：建档案时同事务创建/更新场地行，`edu_res_lab` 只放专属属性；
   实训室标识使用 `lab_id`（`edu_res_lab.id`），`room_id` 用于已有场地关联。
3. **故障联动报修单**（现行：校验联系人及照片，统一调用公开 Service 建单）：登记故障时同事务建 `tkt_repair_order`（`processing_mode_code='internal'`，
   状态 `pending`）并回填 `repair_order_id`；缺少联系方式或照片时拒绝提交。
4. **课程安排以排课为准**：手工固定教学、临时使用的保存与删除入口已停用；
   历史占用保留查询及冲突检查，不在查询或启动时自动清理。
5. **设备状态随故障流转**：上报 → `fault_pending`；受理/开始维修 → `repairing`；
   待配件 → `waiting_parts`；仅验收通过 → 回到 `available` 并清空 `current_fault_id`。
"""

from __future__ import annotations

import csv
import io
from datetime import date, datetime, time
from typing import Any
from uuid import UUID

from sqlmodel import select

from app.auth.scope_filters import resolve_write_org_id, scoped_conditions
from app.auth.schemas import AuthenticatedUser
from app.core.exceptions import AppException
from app.framework.datetime_local import format_display_datetime, local_now
from app.framework.db.session import get_session_context
from app.modules.masterdata.models import MdPerson
from app.modules.repair_order.service import service as repair_service

from . import lab_repository as repository
from . import lab_repair  # noqa: F401 注册工单来源与状态回传
from . import lab_room_repository
from .lesson_resource_todos import changed as sync_resource_todos
from .repository import next_entity_code, next_entity_codes
from .models import (
    EduClass,
    EduResLab,
    EduResLabDevice,
    EduResLabFault,
    EduResLabUsage,
    EduRoom,
    EduTeacher,
)

# 实训室侧的编号前缀：档案 SX####、设备资产 SB####、故障单 GZ####、配套场地沿用 CD####。
LAB_NO_PREFIX = "SX"
DEVICE_NO_PREFIX = "SB"
FAULT_NO_PREFIX = "GZ"
ROOM_NO_PREFIX = "CD"

PERM_VIEW = "education:lab:view"
PERM_MANAGE = "education:lab:manage"
PERM_USAGE = "education:lab:usage"
PERM_FAULT = "education:lab:fault"
PERM_REPAIR = "education:lab:repair"
PERM_EXPORT = "education:lab:export"


# 故障类型 → 报修单设备类别（报修单的类别是固定枚举）
FAULT_TO_REPAIR_CATEGORY = {
    "hardware": "it",
    "software": "it",
    "network": "it",
    "power": "utilities",
    "facility": "furniture",
    "other": "other",
}
# 实训室紧急程度 → 报修单紧急程度（三档都保留，顺序不变）
FAULT_TO_REPAIR_URGENCY = {"low": "normal", "normal": "urgent", "urgent": "emergency"}

FAULT_ACTIONS = ("accept", "start", "wait_parts", "complete", "cancel")


def _require(user: AuthenticatedUser, permission: str) -> None:
    if permission not in user.permissions:
        raise AppException(f"缺少权限：{permission}", status_code=403)


def _iso(value: Any) -> str:
    """展示用时间文本；空值返回空串（前端模板直接渲染，不再判空）。"""
    if value is None:
        return ""
    if isinstance(value, datetime):
        return format_display_datetime(value)
    if isinstance(value, (date, time)):
        return value.isoformat()
    return str(value)


def _rate(available: int, total: int) -> float:
    if total <= 0:
        return 0.0
    return round(available * 100 / total, 1)


def _hours(start: Any, end: Any) -> float | None:
    if start is None or end is None or end < start:
        return None
    return round((end - start).total_seconds() / 3600, 1)


def _as_uuid(value: Any) -> UUID | None:
    if value in (None, ""):
        return None
    return UUID(str(value))


class LabService:
    """实训室管理的唯一业务入口。"""

    # ───────── 下拉与快照 ─────────

    async def options(self, user: AuthenticatedUser) -> dict[str, Any]:
        _require(user, PERM_VIEW)
        async with get_session_context() as session:
            lab_rows = await repository.labs(session, user)
            # 班级/任课教师下拉一律读教学主数据，绝不回退 MOCK id
            # （曾因 getEduOptions("studentGroup") 走 mock 通道，把 "MOCK-CLASS-1"
            # 传给后端 UUID 字段导致 422，2026-10-13）。
            class_rows = (
                await session.exec(
                    select(EduClass).where(
                        *scoped_conditions(EduClass, user, PERM_VIEW),
                        EduClass.deleted_at.is_(None),
                    ).order_by(EduClass.class_no)
                )
            ).all()
            teacher_rows = (
                await session.exec(
                    select(EduTeacher, MdPerson.full_name)
                    .join(MdPerson, MdPerson.party_id == EduTeacher.party_id)
                    .where(
                        *scoped_conditions(EduTeacher, user, PERM_VIEW),
                        EduTeacher.deleted_at.is_(None),
                        EduTeacher.is_active == True,  # noqa: E712
                        MdPerson.deleted_at.is_(None),
                    )
                    .order_by(EduTeacher.teacher_no)
                )
            ).all()
            _, person = await repository.user_profile(session, user.user_id)
            phone = await repository.mobile_of_person(session, UUID(str(person.party_id)) if person else None)
            return {
                "organizations": await lab_room_repository.ownership_options(session, user, PERM_MANAGE)
                                 if PERM_MANAGE in user.permissions else [],
                "available_rooms": [
                    {"value": str(room.id), "label": room.room_name, "room_no": room.room_no,
                     "room_type_code": room.room_type_code, "capacity": room.capacity,
                     "is_active": room.is_active, "org_id": str(room.org_id),
                     "campus": (room.flex_form or {}).get("campus_name", "")}
                    for room in (await lab_room_repository.unlinked_rooms(session, user, PERM_MANAGE)
                                 if PERM_MANAGE in user.permissions else [])
                ],
                "reporter_contact": {"contact_name": user.display_name or "", "contact_phone": phone or ""},
                "classes": [
                    {"value": str(row.id), "label": row.class_name, "class_no": row.class_no}
                    for row in class_rows
                ],
                "teachers": [
                    {"value": str(t.id), "label": name, "teacher_no": t.teacher_no}
                    for t, name in teacher_rows
                ],
                "labs": [
                    {
                        "value": str(lab.id),
                        "label": room.room_name,
                        "lab_no": lab.lab_no,
                        "room_no": room.room_no,
                        "planned_machine_count": lab.planned_machine_count,
                    }
                    for lab, room in lab_rows
                ],
                "open_statuses": await repository.dictionaries(session, "edu_lab_open_status"),
                "device_types": await repository.dictionaries(session, "edu_lab_device_type"),
                "device_statuses": await repository.dictionaries(session, "edu_lab_device_status"),
                "allocation_statuses": await repository.dictionaries(session, "edu_lab_device_allocation"),
                "usage_types": await repository.dictionaries(session, "edu_lab_usage_type"),
                "usage_statuses": await repository.dictionaries(session, "edu_lab_usage_status"),
                "fault_targets": await repository.dictionaries(session, "edu_lab_fault_target"),
                "fault_types": await repository.dictionaries(session, "edu_lab_fault_type"),
                "fault_urgencies": await repository.dictionaries(session, "edu_lab_fault_urgency"),
                "fault_statuses": await repository.dictionaries(session, "edu_lab_fault_status"),
            }

    async def snapshot(self, user: AuthenticatedUser) -> dict[str, Any]:
        """一次返回教务端 / 后勤端所需的全部数据（结构对齐前端 `TrainingRoomSnapshot`）。"""
        _require(user, PERM_VIEW)
        async with get_session_context() as session:
            lab_rows = await repository.labs(session, user)
            lab_id_by_room: dict[UUID, UUID] = {UUID(str(room.id)): UUID(str(lab.id)) for lab, room in lab_rows}
            machine_slots = await lab_room_repository.machine_slot_counts(
                session, [(lab.org_id, room.id) for lab, room in lab_rows])
            room_ids = list(lab_id_by_room)

            devices = await repository.devices(session, user, room_ids=room_ids)
            usages = await repository.usages(session, user, room_ids=room_ids)
            faults = await repository.faults(session, user, room_ids=room_ids)
            states = await repair_service.linked_states(session,
                [(fault.repair_order_id, fault.org_id) for fault in faults if fault.repair_order_id],
                user, permission=PERM_VIEW)
            faults = [lab_repair.project_fault(fault, states.get(fault.repair_order_id)) for fault in faults]
            faults_by_device = {}
            for fault in faults:
                faults_by_device.setdefault(fault.device_id, []).append(fault)
            devices = [lab_repair.project_device(device, faults_by_device.get(device.id, [])) for device in devices]

            labels = {
                "open": await repository.label_map(session, "edu_lab_open_status"),
                "room_type": await repository.label_map(session, "edu_room_type"),
                "device": await repository.label_map(session, "edu_lab_device_status"),
                "allocation": await repository.label_map(session, "edu_lab_device_allocation"),
                "device_type": await repository.label_map(session, "edu_lab_device_type"),
                "usage_type": await repository.label_map(session, "edu_lab_usage_type"),
                "usage_status": await repository.label_map(session, "edu_lab_usage_status"),
                "fault_target": await repository.label_map(session, "edu_lab_fault_target"),
                "fault_type": await repository.label_map(session, "edu_lab_fault_type"),
                "fault_urgency": await repository.label_map(session, "edu_lab_fault_urgency"),
                "fault_status": await repository.label_map(session, "edu_lab_fault_status"),
            }
            org_names = await repository.org_names(session, [room.org_id for _, room in lab_rows])

            machines = [
                self._machine_row(device, lab_id_by_room.get(UUID(str(device.room_id))), labels)
                for device in devices
                if UUID(str(device.room_id)) in lab_id_by_room
            ]
            # 按**场地**聚合（`edu_res_lab_device.room_id` 是场地 id，不是 lab_id）
            counts: dict[UUID, dict[str, int]] = {}
            for device in devices:
                room_key = UUID(str(device.room_id))
                if room_key not in lab_id_by_room:
                    continue
                bucket = counts.setdefault(room_key, {})
                bucket[device.status_code] = bucket.get(device.status_code, 0) + 1

            # 未闭环故障集中在哪些实训室
            open_faults: dict[UUID, int] = {}
            for fault in faults:
                if fault.status_code in repository.OPEN_FAULT_STATUS:
                    key = UUID(str(fault.room_id))
                    open_faults[key] = open_faults.get(key, 0) + 1

            today = local_now().date()
            usages_by_room: dict[UUID, int] = {}
            for usage in usages:
                if not self._is_active_on(usage, today):
                    continue
                key = UUID(str(usage.room_id))
                usages_by_room[key] = usages_by_room.get(key, 0) + 1

            labs = []
            for lab, room in lab_rows:
                room_id = UUID(str(room.id))
                open_status = lab.open_status_code if room.is_active else (
                    "maintenance" if lab.open_status_code == "maintenance" else "closed"
                )
                buckets = counts.get(room_id, {})
                total = sum(buckets.values())
                available = buckets.get("available", 0)
                labs.append(
                    {
                        "id": str(lab.id),
                        "org_id": str(room.org_id),
                        "org_name": org_names.get(UUID(str(room.org_id)), ""),
                        "room_id": str(room.id),
                        "lab_no": lab.lab_no,
                        "room_name": room.room_name,
                        "room_no": room.room_no,
                        "room_type_code": room.room_type_code,
                        "room_type_label": labels["room_type"].get(room.room_type_code, room.room_type_code),
                        "campus": (room.flex_form or {}).get("campus_name") or org_names.get(UUID(str(room.org_id)), ""),
                        "building_name": lab.building_name or "",
                        "floor_no": lab.floor_no or "",
                        "manager_name": lab.manager_name_snapshot or "",
                        "manager_user_id": str(lab.manager_user_id) if lab.manager_user_id else "",
                        "capacity": room.capacity,
                        "planned_machine_count": lab.planned_machine_count,
                        "open_status_code": open_status,
                        "occupied_machine_count": machine_slots.get((lab.org_id, room.id), 0),
                        "remaining_machine_count": max(0, lab.planned_machine_count - machine_slots.get((lab.org_id, room.id), 0)),
                        "is_machine_capacity_exceeded": machine_slots.get((lab.org_id, room.id), 0) > lab.planned_machine_count,
                        "open_status_label": labels["open"].get(open_status, open_status),
                        "remark": lab.remark or "",
                        "total_machines": total,
                        "available_machines": available,
                        "unavailable_machines": total - available,
                        "available_rate": _rate(available, total),
                        "open_fault_count": open_faults.get(room_id, 0),
                        "active_usage_count": usages_by_room.get(room_id, 0),
                    }
                )

            schedules = [
                self._schedule_row(usage, lab_id_by_room.get(UUID(str(usage.room_id))), labels) for usage in usages
            ]
            fault_rows = [
                self._fault_row(fault, lab_id_by_room.get(UUID(str(fault.room_id))), labels) for fault in faults
            ]
            for row, fault in zip(fault_rows, faults):
                repair_state = states.get(fault.repair_order_id, {})
                row["repair_order_no"] = repair_state.get("order_no", "")
                row["repair_order_status_code"] = repair_state.get("status_code", "")
                row["expected_completed_at"] = _iso(repair_state.get("expected_completed_at"))
                row["can_supplement"] = (fault.repair_order_id is None and fault.reporter_user_id == user.user_id
                    and fault.status_code in repository.OPEN_FAULT_STATUS and PERM_FAULT in user.permissions)
            lab_by_id = {row["id"]: row for row in labs}
            for row, usage in zip(schedules, usages):
                lab_row = lab_by_id.get(row["lab_id"], {})
                upcoming = usage.status_code != "cancelled" and (
                    (usage.use_date is not None and usage.use_date >= today)
                    or (usage.usage_type_code == "fixed" and (usage.end_date is None or usage.end_date >= today))
                )
                row["impact_note"] = ""
                if upcoming and (lab_row.get("open_status_code") != "open" or lab_row.get("open_fault_count", 0)):
                    row["impact_note"] = (
                        f"{lab_row.get('open_status_label', '')}；可用设备 {lab_row.get('available_machines', 0)} 台，"
                        f"未结束故障 {lab_row.get('open_fault_count', 0)} 项，请确认教学安排"
                    )

            available_total = sum(1 for machine in machines if machine["status_code"] == "available")
            pending_inbound = sum(1 for machine in machines if not machine["inbound_date"])
            unallocated = sum(1 for machine in machines if machine["allocation_status_code"] == "unassigned")
            completed_spans = [
                _hours(fault.reported_at, fault.completed_at) for fault in faults
                if fault.status_code == "completed" and _hours(fault.reported_at, fault.completed_at) is not None
            ]

            return {
                "labs": labs,
                "machines": machines,
                "schedules": schedules,
                "faults": fault_rows,
                # 实训室设备采购单属后勤物资采购，不由教务端维护：这里固定空列表，
                # 前端后勤页「采购」页签只做提示（见 DEV 记录）。
                "purchases": [],
                "summary": {
                    "lab_count": len(labs),
                    "machine_count": len(machines),
                    "available_count": available_total,
                    "unavailable_count": len(machines) - available_total,
                    "open_fault_count": sum(open_faults.values()),
                    "today_usage_count": sum(usages_by_room.values()),
                    "purchase_count": 0,
                    "pending_inbound_count": pending_inbound,
                    "unallocated_count": unallocated,
                    "average_repair_hours": round(sum(completed_spans) / len(completed_spans), 1) if completed_spans else None,
                },
            }

    @staticmethod
    def _is_active_on(usage: EduResLabUsage, day: date) -> bool:
        """该使用安排在今天是否生效（固定教学看日期区间 + 星期，临时使用看具体日期）。"""
        if usage.status_code == "cancelled":
            return False
        if usage.usage_type_code == "temporary":
            return usage.use_date == day
        return (usage.weekday or 0) == day.isoweekday() and repository.date_in_range(
            day, usage.start_date, usage.end_date
        )

    @staticmethod
    def _machine_row(device: EduResLabDevice, lab_id: UUID | None, labels: dict[str, dict[str, str]]) -> dict[str, Any]:
        return {
            "id": str(device.id),
            "lab_id": str(lab_id) if lab_id else "",
            "asset_no": device.asset_no,
            "machine_no": device.machine_no or "",
            "position": device.position or "",
            "device_type_code": device.device_type_code,
            "device_type_label": labels["device_type"].get(device.device_type_code, device.device_type_code),
            "brand_model": device.brand_model or "",
            "configuration": device.configuration or "",
            "purchase_date": _iso(device.purchase_date),
            "inbound_date": _iso(device.inbound_date),
            "status_code": device.status_code,
            "status_label": labels["device"].get(device.status_code, device.status_code),
            "allocation_status_code": device.allocation_status_code,
            "allocation_status_label": labels["allocation"].get(device.allocation_status_code, device.allocation_status_code),
            "current_fault_id": str(device.current_fault_id) if device.current_fault_id else "",
            "remark": device.remark or "",
        }

    @staticmethod
    def _schedule_row(usage: EduResLabUsage, lab_id: UUID | None, labels: dict[str, dict[str, str]]) -> dict[str, Any]:
        return {
            "id": str(usage.id),
            "lab_id": str(lab_id) if lab_id else "",
            "usage_type_code": usage.usage_type_code,
            "usage_type_label": labels["usage_type"].get(usage.usage_type_code, usage.usage_type_code),
            "term_id": str(usage.term_id) if usage.term_id else "",
            "term_label": usage.term_label or "",
            "class_id": str(usage.class_id) if usage.class_id else "",
            "class_name": usage.class_name_snapshot or "",
            "course_id": str(usage.course_id) if usage.course_id else "",
            "course_name": usage.course_name_snapshot or "",
            "teacher_id": str(usage.teacher_id) if usage.teacher_id else "",
            "teacher_name": usage.teacher_name_snapshot or "",
            "start_date": _iso(usage.start_date),
            "end_date": _iso(usage.end_date),
            "use_date": _iso(usage.use_date),
            "weekday": usage.weekday,
            "session_range": usage.session_range or "",
            "start_time": usage.start_time.strftime("%H:%M") if usage.start_time else "",
            "end_time": usage.end_time.strftime("%H:%M") if usage.end_time else "",
            "status_code": usage.status_code,
            "status_label": labels["usage_status"].get(usage.status_code, usage.status_code),
            "remark": usage.remark or "",
        }

    @staticmethod
    def _fault_row(fault: EduResLabFault, lab_id: UUID | None, labels: dict[str, dict[str, str]]) -> dict[str, Any]:
        return {
            "id": str(fault.id),
            "fault_no": fault.fault_no,
            "lab_id": str(lab_id) if lab_id else "",
            "device_id": str(fault.device_id) if fault.device_id else "",
            "device_name": fault.device_name_snapshot or "",
            "target_type_code": fault.target_type_code,
            "target_type_label": labels["fault_target"].get(fault.target_type_code, fault.target_type_code),
            "fault_type_code": fault.fault_type_code,
            "fault_type_label": labels["fault_type"].get(fault.fault_type_code, fault.fault_type_code),
            "description": fault.description,
            "urgency_code": fault.urgency_code,
            "urgency_label": labels["fault_urgency"].get(fault.urgency_code, fault.urgency_code),
            "reporter_name": fault.reporter_name_snapshot or "",
            "reported_at": _iso(fault.reported_at),
            "handler_name": fault.handler_name or "",
            "accepted_at": _iso(fault.accepted_at),
            "repair_started_at": _iso(fault.repair_started_at),
            "completed_at": _iso(fault.completed_at),
            "status_code": fault.status_code,
            "status_label": labels["fault_status"].get(fault.status_code, fault.status_code),
            "repair_note": fault.repair_note or "",
            "repair_order_id": str(fault.repair_order_id) if fault.repair_order_id else "",
            "image_file_ids": [str(value) for value in (fault.image_file_ids or [])],
            "response_hours": _hours(fault.reported_at, fault.accepted_at),
            "repair_hours": _hours(fault.repair_started_at or fault.reported_at, fault.completed_at),
        }

    # ───────── 实训室档案 ─────────

    async def save_lab(self, payload: Any, user: AuthenticatedUser) -> dict[str, Any]:
        _require(user, PERM_MANAGE)
        async with get_session_context() as session:
            values = self._model_dump(payload)
            lab_id = _as_uuid(values.pop("id", None))
            selected_room_id = _as_uuid(values.get("room_id"))

            lab: EduResLab | None = None
            if lab_id is not None:
                lab = await repository.get_lab(session, lab_id, user, permission=PERM_MANAGE)
                if lab is None:
                    raise AppException("实训室不存在或无权修改", status_code=404)
                if selected_room_id and selected_room_id != lab.room_id:
                    raise AppException("已有实训室不能改绑场地，请保留历史关联", status_code=409)
            room_id = lab.room_id if lab is not None else selected_room_id
            room = await lab_room_repository.room_by_id(session, room_id, user=user, permission=PERM_MANAGE) if room_id else None
            if room_id and room is None:
                raise AppException("场地不存在或无权修改", status_code=404)
            if lab is not None:
                lab = await repository.get_lab(session, lab_id, user, permission=PERM_MANAGE, for_update=True)
                if lab is None or room.org_id != lab.org_id:
                    raise AppException("实训室与场地的组织关联无效", status_code=409)
            elif room is not None and await repository.other_room_has_lab(session, room.id):
                raise AppException("该场地已建实训室档案，请直接编辑已有档案", status_code=409)
            requested_org_id = _as_uuid(values.get('org_id'))
            if room is not None and requested_org_id is not None and requested_org_id != room.org_id:
                raise AppException('请在“教室场地”中使用“修改场地归属机构”权限调整，关联场地时不能改归属', status_code=409)
            org_id = resolve_write_org_id(user, room.org_id if room else requested_org_id, PERM_MANAGE)
            if room is None:
                from .organization_rules import ensure_campus_org
                await ensure_campus_org(session, user, org_id)
            if lab is not None:
                from .lab_capacity_service import require_planned_capacity
                await require_planned_capacity(session, lab, values.get('planned_machine_count'))
            from .lab_room_service import require_unchanged_number
            if room is not None:
                require_unchanged_number(values, "room_no", room.room_no, "场地编号")
            if lab is not None:
                require_unchanged_number(values, "lab_no", lab.lab_no,
                                         "机房编号" if room.room_type_code == "computer_lab" else "实训室编号")
            room_before = room.model_dump(mode="json") if room is not None else {}
            if room_before:
                room_before["lab_details"] = lab_room_repository.details_of(lab)
            room_type = values.get("room_type_code") or (room.room_type_code if room else "training_room")
            if room_type not in repository.LAB_ROOM_TYPES:
                raise AppException("实训室只能关联机房或实训室类型的场地", status_code=422)
            if room is not None and room.room_type_code not in repository.LAB_ROOM_TYPES:
                raise AppException("所选场地不是机房或实训室，请先核对场地类型", status_code=409)
            default_status = lab.open_status_code if lab else (
                "open" if room is None or room.is_active else "closed"
            )
            if room is not None and not room.is_active and default_status == "open":
                default_status = "closed"
            open_status = values.get("open_status_code") or default_status
            if open_status not in {"open", "maintenance", "closed"}:
                raise AppException("无效的实训室使用状态", status_code=422)
            await lab_room_repository.lock_numbers(session, org_id)

            room_no = room.room_no if room else (values.get("room_no") or "").strip()
            room_name = (values.get("room_name") or "").strip() or (room.room_name if room else "")
            if not room_name:
                raise AppException("实训室名称不能为空", status_code=400)
            if not room_no:
                # 场地编号沿用 CD#### 口径，与基础数据的「场地编号」保持一致
                room_no = await next_entity_code(
                    session, table=EduRoom, field="room_no", prefix=ROOM_NO_PREFIX, org_id=org_id
                )
            if await repository.room_no_taken(session, org_id, room_no, exclude_id=UUID(str(room.id)) if room else None):
                raise AppException(f"场地编号 {room_no} 已存在", status_code=409)

            if room is None:
                room = EduRoom(
                    org_id=org_id,
                    room_no=room_no,
                    room_name=room_name,
                    room_type_code=room_type,
                    capacity=values.get("capacity"),
                    is_active=open_status == "open",
                    created_by=user.user_id,
                    updated_by=user.user_id,
                )
                session.add(room)
                await session.flush()
            else:
                room.room_no = room_no
                room.room_name = room_name
                room.room_type_code = room_type
                room.capacity = values.get("capacity", room.capacity)
                room.is_active = open_status == "open"
                room.updated_by = user.user_id
                room.updated_at = local_now()

            campus = (values.get("campus") or "").strip()
            if "campus" in values:
                flex = dict(room.flex_form or {})
                flex["campus_name"] = campus
                room.flex_form = flex

            lab_no = lab.lab_no if lab else (values.get("lab_no") or "").strip()
            if not lab_no:
                lab_no = await next_entity_code(
                    session, table=EduResLab, field="lab_no", prefix=LAB_NO_PREFIX, org_id=org_id
                )
            code_payload = {"lab_no": lab_no}
            if await repository.lab_no_taken(session, org_id, lab_no, exclude_id=lab.id if lab else None):
                raise AppException(f"实训室编号 {lab_no} 已存在", status_code=409)

            if lab is None:
                if await repository.other_room_has_lab(session, UUID(str(room.id))):
                    raise AppException("该场地已建实训室档案", status_code=409)
                lab = EduResLab(
                    org_id=org_id,
                    room_id=UUID(str(room.id)),
                    lab_no=code_payload["lab_no"],
                    building_name=values.get("building_name"),
                    floor_no=values.get("floor_no"),
                    manager_user_id=values.get("manager_user_id"),
                    manager_name_snapshot=values.get("manager_name"),
                    planned_machine_count=values.get("planned_machine_count") or 0,
                    open_status_code=open_status,
                    remark=values.get("remark"),
                    created_by=user.user_id,
                    updated_by=user.user_id,
                )
                session.add(lab)
                await session.flush()
            else:
                lab.lab_no = code_payload["lab_no"]
                if "building_name" in values:
                    lab.building_name = values.get("building_name")
                if "floor_no" in values:
                    lab.floor_no = values.get("floor_no")
                if "manager_user_id" in values:
                    lab.manager_user_id = values.get("manager_user_id")
                if "manager_name" in values:
                    lab.manager_name_snapshot = values.get("manager_name")
                if values.get("planned_machine_count") is not None:
                    lab.planned_machine_count = values["planned_machine_count"]
                lab.open_status_code = open_status
                if "remark" in values:
                    lab.remark = values.get("remark")
                lab.updated_by = user.user_id

            from .master_data_audit import stage_change, commit_changes
            from .repository import ENTITY_SPECS
            await session.flush()
            await stage_change(session, ENTITY_SPECS["room"], user, room_before,
                               {**room.model_dump(mode="json"), "lab_details": lab_room_repository.details_of(lab)},
                               "update" if room_before else "create")
            await sync_resource_todos(session, org_id)
            await commit_changes(session)
            lab_id_value = UUID(str(lab.id))
            room_id_value = UUID(str(room.id))

        return {
            "id": str(lab_id_value),
            "lab_no": code_payload["lab_no"],
            "room_id": str(room_id_value),
            "room_no": room_no,
            "room_name": room_name,
        }

    # ───────── 设备实例 ─────────

    async def save_device(self, payload: Any, user: AuthenticatedUser) -> dict[str, Any]:
        """登记设备：支持一次连号登记 `quantity` 台（机房常用）。"""
        _require(user, PERM_MANAGE)
        async with get_session_context() as session:
            values = self._model_dump(payload)
            org_id = resolve_write_org_id(user, None, PERM_MANAGE)
            device_id = _as_uuid(values.pop("id", None))
            quantity = int(values.pop("quantity", None) or 1)

            lab_id = _as_uuid(values.get("lab_id"))
            if lab_id is None:
                raise AppException("请选择实训室", status_code=400)
            lab = await repository.get_lab(session, lab_id, user, permission=PERM_MANAGE)
            if lab is None:
                raise AppException("实训室不存在或无权修改", status_code=404)
            from .lab_capacity_service import lock_device_parent, require_device_capacity, validate_device_values
            lab = await lock_device_parent(session, lab, user, PERM_MANAGE)
            org_id = resolve_write_org_id(user, lab.org_id, PERM_MANAGE)
            room_id = UUID(str(lab.room_id))

            targets: list[EduResLabDevice] = []
            if device_id is not None:
                device = await repository.get_device(session, device_id, user, permission=PERM_MANAGE, for_update=True)
                if device is None:
                    raise AppException("设备不存在或无权修改", status_code=404)
                if device.org_id != org_id or device.room_id != room_id:
                    raise AppException('设备不属于所选实训室，请在原场地维护设备', status_code=409)
                from .lab_room_service import require_unchanged_number
                require_unchanged_number(values, "machine_no", device.machine_no, "机位编号")
                await validate_device_values(session, user, values, original=device)
                await require_device_capacity(session, lab, values, original=device)
                device.position = values.get("position") or device.position
                device.device_type_code = values.get("device_type_code") or device.device_type_code
                device.brand_model = values.get("brand_model", device.brand_model)
                device.configuration = values.get("configuration", device.configuration)
                device.purchase_date = values.get("purchase_date", device.purchase_date)
                device.inbound_date = values.get("inbound_date", device.inbound_date)
                if values.get("status_code"):
                    if device.current_fault_id and values["status_code"] != device.status_code:
                        raise AppException("设备存在未结束故障，请通过后勤工单处置", status_code=409)
                    device.status_code = values["status_code"]
                if values.get("allocation_status_code"):
                    device.allocation_status_code = values["allocation_status_code"]
                if "remark" in values:
                    device.remark = values.get("remark")
                device.updated_by = user.user_id
                targets.append(device)
                await sync_resource_todos(session, org_id)
                await session.commit()
                return {"id": str(device.id), "asset_no": device.asset_no, "created": 1}

            await validate_device_values(session, user, values)
            await require_device_capacity(session, lab, values, quantity=quantity)
            # 新增：资产编号留空时由系统连续编号（逐条取号会算到同一个最大值而撞唯一索引）
            provided = (values.get("asset_no") or "").strip()
            if provided and quantity > 1:
                raise AppException("批量登记时由系统连续编号，请勿手工指定资产编号", status_code=400)
            # 与归属纠正共享机构编号锁，避免不同场地同时自动生成同一资产编号。
            await lab_room_repository.lock_numbers(session, org_id)
            codes = (
                [provided]
                if provided
                else await next_entity_codes(
                    session, table=EduResLabDevice, field="asset_no", prefix=DEVICE_NO_PREFIX, org_id=org_id, count=quantity
                )
            )
            for index, code in enumerate(codes):
                if await repository.asset_no_taken(session, org_id, code):
                    raise AppException(f"资产编号 {code} 已存在", status_code=409)
                machine_no = values.get("machine_no") or ""
                if quantity > 1 and machine_no:
                    machine_no = f"{machine_no}-{index + 1}"
                targets.append(
                    EduResLabDevice(
                        org_id=org_id,
                        room_id=room_id,
                        asset_no=code,
                        machine_no=machine_no,
                        position=values.get("position"),
                        device_type_code=values.get("device_type_code") or "computer",
                        brand_model=values.get("brand_model"),
                        configuration=values.get("configuration"),
                        purchase_date=values.get("purchase_date"),
                        inbound_date=values.get("inbound_date"),
                        status_code=values.get("status_code") or "available",
                        allocation_status_code=values.get("allocation_status_code") or "assigned",
                        remark=values.get("remark"),
                        created_by=user.user_id,
                        updated_by=user.user_id,
                    )
                )
            session.add_all(targets)
            await sync_resource_todos(session, org_id)
            await session.commit()
            return {"id": str(targets[0].id), "asset_no": targets[0].asset_no, "created": len(targets)}

    async def delete_device(self, device_id: UUID, user: AuthenticatedUser) -> dict[str, Any]:
        _require(user, PERM_MANAGE)
        async with get_session_context() as session:
            device = await repository.get_device(session, device_id, user, permission=PERM_MANAGE)
            if device is None:
                raise AppException("设备不存在或无权删除", status_code=404)
            if device.current_fault_id is not None:
                raise AppException("该设备有未闭环故障，请先完成或取消故障再删除", status_code=409)
            device.deleted_at = local_now()
            device.deleted_by = user.user_id
            device.updated_by = user.user_id
            await sync_resource_todos(session, device.org_id)
            await session.commit()
            return {"id": str(device_id), "deleted": True}

    # ───────── 使用安排 ─────────

    async def save_schedule(self, payload: Any, user: AuthenticatedUser) -> dict[str, Any]:
        _require(user, PERM_USAGE)
        raise AppException("实训室手工使用安排已停用，请通过排课统一安排班级、场地和上课时段", status_code=410)

    async def delete_schedule(self, usage_id: UUID, user: AuthenticatedUser) -> dict[str, Any]:
        _require(user, PERM_USAGE)
        raise AppException("实训室手工使用安排已停用，历史记录仅供查询；课程安排请通过排课维护", status_code=410)

    # ───────── 故障 ─────────

    async def report_fault(self, payload: Any, user: AuthenticatedUser) -> dict[str, Any]:
        _require(user, PERM_FAULT)
        from .lab_schemas import LabFaultReportPayload
        values = LabFaultReportPayload.model_validate(self._model_dump(payload)).model_dump()
        async with get_session_context() as session:
            lesson = None
            lesson_ref = values.pop('lesson_ref', None)
            if lesson_ref:
                from .lesson_resource_schemas import LessonRef
                from .lesson_resource_service import own_lesson
                from . import lesson_resource_repository as resource_repo
                lesson, _ = await own_lesson(session, user, LessonRef(**lesson_ref))
                lab = await resource_repo.lab_for_lesson(session, lesson_ref['org_id'], lesson.room_id)
                if lab is not None and lab.id != values['lab_id']:
                    lab = None
            else:
                lab = await repository.get_lab(session, values["lab_id"], user, permission=PERM_FAULT, for_update=True)
            if lab is None:
                raise AppException("实训室不存在或无权上报", status_code=404)
            org_id = resolve_write_org_id(user, lab.org_id, PERM_FAULT)
            room = await repository.get_room(session, lab.room_id)
            device = None
            target_type = values["target_type_code"]
            if target_type not in {"device", "facility"}:
                raise AppException("无效的报障对象", status_code=422)
            if values["fault_type_code"] not in FAULT_TO_REPAIR_CATEGORY or values["urgency_code"] not in FAULT_TO_REPAIR_URGENCY:
                raise AppException("无效的故障类型或紧急程度", status_code=422)
            device_name = (values.get("device_name") or "").strip()
            if target_type == "device":
                if values["device_id"] is None:
                    raise AppException("请选择故障设备", status_code=400)
                device = (await repository.device_for_repair(session, values['device_id'], org_id) if lesson is not None else
                          await repository.get_device(session, values["device_id"], user, permission=PERM_FAULT, for_update=True))
                if device is None or device.room_id != lab.room_id or device.org_id != lab.org_id:
                    raise AppException("故障设备不属于该实训室", status_code=400)
                if device.current_fault_id is not None or await repository.other_open_fault(session, device.id, device.id):
                    raise AppException("该设备已有未结束故障，请在原工单补充进度，勿重复上报", status_code=409)
                if device.status_code == "scrapped":
                    raise AppException("已报废设备不能上报维修", status_code=409)
                device_name = device.machine_no or device.asset_no
            elif values["device_id"] is not None:
                raise AppException("公共设施报障不能指定单台设备", status_code=422)
            elif not device_name:
                raise AppException("公共设施报障需填写设备名称", status_code=400)
            elif await repository.open_facility_fault(session, lab.room_id, device_name, values["fault_type_code"]):
                raise AppException("该公共设施已有同类未结束故障，请勿重复上报", status_code=409)
            _, person = await repository.user_profile(session, user.user_id)
            reporter_name = (person.full_name if person else None) or user.display_name or "当前用户"
            phone = values.get("contact_phone") or await repository.mobile_of_person(session, UUID(str(person.party_id)) if person else None)
            if not phone:
                raise AppException("请填写联系电话后提交故障，系统将同步生成后勤工单", status_code=422)
            if len(phone.strip()) < 5:
                raise AppException("联系电话至少填写 5 个字符", status_code=422)
            await repository.lock_fault_number(session, org_id)
            now = local_now()
            fault = EduResLabFault(
                org_id=org_id,
                fault_no=await next_entity_code(session, table=EduResLabFault, field="fault_no", prefix=FAULT_NO_PREFIX, org_id=org_id),
                room_id=lab.room_id, device_id=device.id if device is not None else None,
                device_name_snapshot=device_name, target_type_code=target_type,
                fault_type_code=values["fault_type_code"], description=values["description"],
                urgency_code=values["urgency_code"], reporter_user_id=user.user_id,
                reporter_name_snapshot=reporter_name, reported_at=now, status_code="reported",
                created_by=user.user_id, updated_by=user.user_id,
            )
            session.add(fault)
            await session.flush()
            order = await self._create_fault_order(session, lab, room, device, fault, values, phone, reporter_name, user)
            fault.repair_order_id = order.id
            if lesson is not None:
                from .lesson_resource_service import link_fault
                await link_fault(session, user, lesson, fault)
            if device is not None:
                device.current_fault_id = fault.id
                device.status_code = "fault_pending"
                device.updated_by = user.user_id
            await sync_resource_todos(session, fault.org_id)
            await session.commit()
            return {"id": str(fault.id), "fault_no": fault.fault_no,
                    "repair_order_id": str(order.id), "repair_order_no": order.order_no,
                    "device_status_code": device.status_code if device is not None else ""}

    async def _create_fault_order(self, session, lab, room, device, fault, values, phone, reporter_name, user):
        device_name = fault.device_name_snapshot or "公共设施"
        org_id = fault.org_id
        if fault.fault_type_code not in FAULT_TO_REPAIR_CATEGORY or fault.urgency_code not in FAULT_TO_REPAIR_URGENCY:
            raise AppException("故障类型或紧急程度不受支持，请先核对历史分类", status_code=422)
        order = await repair_service.create_in_session(session, {
            "device_name": device_name, "category_code": FAULT_TO_REPAIR_CATEGORY[fault.fault_type_code],
            "asset_no": device.asset_no if device is not None else None,
            "campus_name": (room.flex_form or {}).get("campus_name") if room else None,
            "building_name": lab.building_name, "room_name": room.room_name if room else None,
            "location_detail": " · ".join(filter(None, [lab.building_name, room.room_name if room else None, device_name]))[:255],
            "fault_description": fault.description, "urgency_code": FAULT_TO_REPAIR_URGENCY[fault.urgency_code],
            "contact_name": values.get("contact_name") or reporter_name or user.display_name or "当前用户", "contact_phone": phone,
            "report_image_ids": values["image_file_ids"],
        }, user, permission=PERM_FAULT, org_id=org_id, resolve_asset_no=False)
        return order

    async def supplement_fault(self, fault_id: UUID, payload: Any, user: AuthenticatedUser) -> dict:
        """原上报人为未关联且未结束的历史故障补建工单，不创建第二条故障。"""
        _require(user, PERM_FAULT)
        from .lab_schemas import LabFaultContactPayload
        values = LabFaultContactPayload.model_validate(self._model_dump(payload)).model_dump()
        async with get_session_context() as session:
            fault = await repository.get_fault(session, fault_id, user, permission=PERM_FAULT)
            if fault is None or fault.reporter_user_id != user.user_id:
                raise AppException("仅原上报人可为本人历史故障补建工单", status_code=403)
            lab = await repository.get_lab_by_room(session, fault.room_id)
            if lab is None:
                raise AppException("实训室不存在", status_code=404)
            lab = await repository.get_lab(session, lab.id, user, permission=PERM_FAULT, for_update=True)
            if lab is None:
                raise AppException("实训室不存在或无权上报", status_code=404)
            fault = await repository.get_fault(session, fault_id, user, permission=PERM_FAULT, for_update=True)
            if fault is None or fault.repair_order_id is not None or fault.status_code not in repository.OPEN_FAULT_STATUS:
                raise AppException("故障已关联工单或已结束，请刷新查看", status_code=409)
            if lab.org_id != fault.org_id:
                raise AppException("故障与实训室所属组织不一致，请核对历史数据", status_code=409)
            device = None
            if fault.device_id is not None:
                device = await repository.get_device(session, fault.device_id, user, permission=PERM_FAULT, for_update=True)
                if device is None or device.org_id != fault.org_id or device.room_id != fault.room_id or device.status_code == "scrapped":
                    raise AppException("故障设备不存在、无权访问或已报废", status_code=409)
            room = await repository.get_room(session, fault.room_id)
            _, person = await repository.user_profile(session, user.user_id)
            phone = values.get("contact_phone") or await repository.mobile_of_person(session, UUID(str(person.party_id)) if person else None)
            if not phone or len(phone.strip()) < 5:
                raise AppException("请填写有效的联系电话", status_code=422)
            order = await self._create_fault_order(session, lab, room, device, fault, values, phone, fault.reporter_name_snapshot, user)
            fault.repair_order_id = order.id
            fault.updated_by = user.user_id
            await lab_repair.sync_repair(session, order, user)
            await session.commit()
            return {"id": str(fault.id), "fault_no": fault.fault_no, "repair_order_id": str(order.id), "repair_order_no": order.order_no}

    async def fault_progress(self, fault_id: UUID, user: AuthenticatedUser) -> dict[str, Any]:
        _require(user, PERM_VIEW)
        async with get_session_context() as session:
            fault = await repository.get_fault(session, fault_id, user)
            if fault is None:
                raise AppException("故障记录不存在或无权查看", status_code=404)
            if fault.repair_order_id is None:
                raise AppException("历史故障尚未关联后勤工单，请先核对补单", status_code=409)
            return await repair_service.linked_progress(session, fault.repair_order_id, fault.org_id, user, permission=PERM_VIEW)

    async def fault_decision(self, fault_id: UUID, payload: dict, user: AuthenticatedUser, *, approved: bool):
        _require(user, PERM_VIEW)
        _require(user, "repair_order:accept")
        async with get_session_context() as session:
            fault = await repository.get_fault(session, fault_id, user)
            if fault is None or fault.repair_order_id is None:
                raise AppException("故障记录不存在或未关联工单", status_code=404)
            order_id = fault.repair_order_id
            states = await repair_service.linked_states(session, [(order_id, fault.org_id)], user, permission=PERM_VIEW)
            if order_id not in states:
                raise AppException("故障关联工单不存在或所属组织不一致", status_code=409)
        # 历史故障恢复须复核；关联工单由后勤服务校验并回传
        await repair_service.reporter_decision(order_id, payload, user, approved=approved)
        return {"id": str(fault_id), "approved": approved}

    async def fault_action(self, payload: Any, user: AuthenticatedUser) -> dict[str, Any]:
        """故障处置：受理 / 开始维修 / 待配件 / 完成 / 取消。"""
        _require(user, PERM_REPAIR)
        async with get_session_context() as session:
            values = self._model_dump(payload)
            action = (values.get("action") or "").strip()
            if action not in FAULT_ACTIONS:
                raise AppException(f"不支持的处置动作：{action}", status_code=400)
            fault = await repository.get_fault(session, _as_uuid(values.get("id")), user, permission=PERM_REPAIR)
            if fault is None:
                raise AppException("故障记录不存在或无权处置", status_code=404)

            if fault.repair_order_id is not None:
                raise AppException("该故障已关联后勤工单，请在报修处理办理，维修完成后由原上报人验收", status_code=409)
            now = local_now()
            device = (
                await repository.get_device(session, UUID(str(fault.device_id)), user, permission=PERM_REPAIR)
                if fault.device_id is not None
                else None
            )
            if action == "accept":
                if fault.status_code != "reported":
                    raise AppException("只有「待受理」的故障可以受理", status_code=409)
                fault.status_code = "accepted"
                fault.accepted_at = now
                if values.get("handler_name"):
                    fault.handler_name = values["handler_name"]
            elif action == "start":
                if fault.status_code not in ("reported", "accepted", "waiting_parts"):
                    raise AppException("当前状态不能开始维修", status_code=409)
                fault.status_code = "repairing"
                fault.repair_started_at = fault.repair_started_at or now
                if values.get("handler_name"):
                    fault.handler_name = values["handler_name"]
            elif action == "wait_parts":
                if fault.status_code in ("completed", "cancelled"):
                    raise AppException("已闭环的故障不能再改状态", status_code=409)
                fault.status_code = "waiting_parts"
            elif action == "complete":
                if fault.status_code in ("completed", "cancelled"):
                    raise AppException("该故障已闭环", status_code=409)
                fault.status_code = "completed"
                fault.completed_at = now
                fault.repair_note = values.get("repair_note") or fault.repair_note
                if values.get("handler_name"):
                    fault.handler_name = values["handler_name"]
            else:  # cancel
                if fault.status_code == "completed":
                    raise AppException("已完成的故障不能取消", status_code=409)
                fault.status_code = "cancelled"
                fault.completed_at = now
                fault.repair_note = values.get("repair_note") or fault.repair_note
            fault.updated_by = user.user_id

            if device is not None:
                if action in ("complete", "cancel"):
                    device.status_code = "disabled"  # 历史故障恢复须复核；关联工单由后勤服务校验并回传
                    device.current_fault_id = None
                elif action in ("start", "accept"):
                    device.status_code = "repairing" if action == "start" else "fault_pending"
                else:
                    device.status_code = "waiting_parts"
                device.updated_by = user.user_id

            await sync_resource_todos(session, fault.org_id)
            await session.commit()
            return {
                "id": str(fault.id),
                "status_code": fault.status_code,
                "device_status_code": device.status_code if device is not None else "",
            }

    # ───────── 删除与导出 ─────────

    async def delete_lab(self, lab_id: UUID, user: AuthenticatedUser) -> dict[str, Any]:
        """删除实训室档案：设备或使用安排还在时不允许删（先清设备与排期）。"""
        _require(user, PERM_MANAGE)
        async with get_session_context() as session:
            lab = await repository.get_lab(session, lab_id, user, permission=PERM_MANAGE)
            if lab is None:
                raise AppException("实训室不存在或无权删除", status_code=404)
            room_id = UUID(str(lab.room_id))
            room = await lab_room_repository.room_by_id(session, room_id, user=user, permission=PERM_MANAGE)
            if room is None or room.org_id != lab.org_id:
                raise AppException("实训室关联场地已失效，请先核对档案", status_code=409)
            lab = await repository.get_lab(session, lab_id, user, permission=PERM_MANAGE, for_update=True)
            if lab is None:
                raise AppException("实训室不存在或无权删除", status_code=404)
            dependent = await lab_room_repository.live_dependents(session, room_id)
            if dependent:
                raise AppException(f"该实训室还有{dependent}，请先处理相关记录", status_code=409)
            now = local_now()
            lab.deleted_at = now
            lab.deleted_by = user.user_id
            lab.updated_by = user.user_id
            before = room.model_dump(mode="json")
            room.is_active = False
            room.updated_by = user.user_id
            from .master_data_audit import stage_change, commit_changes
            from .repository import ENTITY_SPECS
            await stage_change(session, ENTITY_SPECS["room"], user, before,
                               room.model_dump(mode="json"), "update")
            await sync_resource_todos(session, lab.org_id)
            await commit_changes(session)
            return {"id": str(lab_id), "deleted": True}

    async def export(self, user: AuthenticatedUser, *, kind: str = "lab") -> tuple[str, bytes]:
        _require(user, PERM_EXPORT)
        data = await self.snapshot(user) if kind in ("lab", "device", "fault") else None
        if data is None:
            raise AppException(f"不支持的导出类型：{kind}", status_code=400)
        headers: list[str]
        rows: list[list[Any]]
        if kind == "lab":
            headers = ["实训室编号", "名称", "场地编号", "楼栋", "管理员", "规划机位", "设备总数", "可用", "不可用", "可用率(%)", "开放状态"]
            rows = [
                [
                    item["lab_no"],
                    item["room_name"],
                    item["room_no"],
                    item["building_name"],
                    item["manager_name"],
                    item["planned_machine_count"],
                    item["total_machines"],
                    item["available_machines"],
                    item["unavailable_machines"],
                    item["available_rate"],
                    item["open_status_label"],
                ]
                for item in data["labs"]
            ]
            return self._csv(f"实训室台账-{local_now().strftime('%Y%m%d')}", headers, rows)
        if kind == "device":
            headers = ["资产编号", "机位号", "所属实训室", "位置", "类型", "品牌型号", "入库日期", "状态", "分配状态"]
            lab_names = {item["id"]: item["room_name"] for item in data["labs"]}
            rows = [
                [
                    item["asset_no"],
                    item["machine_no"],
                    lab_names.get(item["lab_id"], ""),
                    item["position"],
                    item["device_type_label"],
                    item["brand_model"],
                    item["inbound_date"],
                    item["status_label"],
                    item["allocation_status_label"],
                ]
                for item in data["machines"]
            ]
            return self._csv(f"实训室设备台账-{local_now().strftime('%Y%m%d')}", headers, rows)
        headers = ["故障单号", "实训室", "设备", "报障对象", "故障类型", "紧急程度", "状态", "上报时间", "上报人", "处理人", "完成时间", "响应(小时)", "维修(小时)"]
        lab_names = {item["id"]: item["room_name"] for item in data["labs"]}
        rows = [
            [
                item["fault_no"],
                lab_names.get(item["lab_id"], ""),
                item["device_name"],
                item["target_type_label"],
                item["fault_type_label"],
                item["urgency_label"],
                item["status_label"],
                item["reported_at"],
                item["reporter_name"],
                item["handler_name"],
                item["completed_at"],
                item["response_hours"],
                item["repair_hours"],
            ]
            for item in data["faults"]
        ]
        return self._csv(f"实训室故障台账-{local_now().strftime('%Y%m%d')}", headers, rows)

    @staticmethod
    def _csv(title: str, headers: list[str], rows: list[list[Any]]) -> tuple[str, bytes]:
        buffer = io.StringIO()
        writer = csv.writer(buffer)
        writer.writerow(headers)
        for row in rows:
            writer.writerow(["" if value is None else value for value in row])
        return f"{title}.csv", buffer.getvalue().encode("utf-8-sig")

    # ───────── 内部工具 ─────────

    @staticmethod
    def _model_dump(payload: Any) -> dict[str, Any]:
        if isinstance(payload, dict):
            return dict(payload)
        return payload.model_dump(exclude_unset=True)


service = LabService()

__all__ = ["service", "LabService"]
