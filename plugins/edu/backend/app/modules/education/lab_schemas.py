"""实训室管理（需求 18 / 批次 P2-3）的入参模型。

字段与 `edu_res_lab*` 表对齐（snake_case），前端在 `web/src/api/trainingRoom.ts`
里做中文标签 ↔ 字典取值的转换，后端只认字典取值。

有意不接受的字段（封住外部写入口）：
- `asset_no` 之外的设备 id、`repair_order_id`、`current_fault_id`：由后端联动写入；
- `*_snapshot` 名称快照：由后端按 id 反查后落库，避免前端伪造。
"""

from __future__ import annotations

from datetime import date, time
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator
from .lesson_resource_schemas import LessonRef


class _Payload(BaseModel):
    """统一忽略未知字段：前端表单常带 `dateRange` / `timeRange` 之类的 UI 辅助键。"""

    model_config = ConfigDict(extra="ignore")


def _parse_time(value: Any) -> time | None:
    """接受 `time`、`"HH:MM"`、`"HH:MM:SS"`，空串与 None 一律当未填。"""
    if value is None or value == "":
        return None
    if isinstance(value, time):
        return value
    text = str(value).strip()
    if not text:
        return None
    parts = text.split(":")
    try:
        hour = int(parts[0])
        minute = int(parts[1]) if len(parts) > 1 else 0
        second = int(parts[2]) if len(parts) > 2 else 0
    except (ValueError, IndexError) as exc:  # pragma: no cover - 非法输入由 FastAPI 转 400
        raise ValueError("时间格式应为 HH:MM") from exc
    return time(hour=hour, minute=minute, second=second)


class LabRoomDetailsPayload(_Payload):
    """机房/实训室两处表单共用的扩展字段；不写入 EduRoom。"""

    lab_no: str | None = Field(default=None, max_length=64)
    building_name: str | None = Field(default=None, max_length=128)
    manager_name: str | None = Field(default=None, max_length=128)
    planned_machine_count: int | None = Field(default=None, ge=0)
    open_status_code: Literal["open", "maintenance", "closed"] | None = None
    remark: str | None = Field(default=None, max_length=2000)


class LabSavePayload(_Payload):
    """实训室档案（同时写 `edu_room` 与 `edu_res_lab`）。"""

    id: UUID | None = None
    org_id: UUID | None = None
    room_id: UUID | None = None
    lab_no: str | None = Field(default=None, max_length=64)
    room_name: str | None = Field(default=None, max_length=128)
    room_no: str | None = Field(default=None, max_length=64)
    room_type_code: str | None = Field(default=None, max_length=64)
    campus: str | None = Field(default=None, max_length=128)
    building_name: str | None = Field(default=None, max_length=128)
    floor_no: str | None = Field(default=None, max_length=32)
    manager_name: str | None = Field(default=None, max_length=128)
    manager_user_id: UUID | None = None
    capacity: int | None = Field(default=None, ge=1, le=10000)
    planned_machine_count: int | None = Field(default=None, ge=0)
    open_status_code: str = Field(default="open", max_length=64)
    remark: str | None = None


class LabDeviceSavePayload(_Payload):
    """设备实例（一台一行）。"""

    id: UUID | None = None
    lab_id: UUID | None = None
    asset_no: str | None = Field(default=None, max_length=64)
    machine_no: str | None = Field(default=None, max_length=64)
    position: str | None = Field(default=None, max_length=64)
    device_type_code: str = Field(default="computer", max_length=64)
    brand_model: str | None = Field(default=None, max_length=128)
    configuration: str | None = Field(default=None, max_length=512)
    purchase_date: date | None = None
    inbound_date: date | None = None
    status_code: str = Field(default="available", max_length=64)
    allocation_status_code: str = Field(default="assigned", max_length=64)
    remark: str | None = None
    # 批量登记：一次给同一间实训室连号登记 n 台
    quantity: int | None = Field(default=None, ge=1, le=200)


class LabScheduleSavePayload(_Payload):
    """旧手工使用安排请求形状，仅兼容校验；保存入口已停用。"""

    id: UUID | None = None
    lab_id: UUID
    usage_type_code: str = Field(default="fixed", max_length=64)
    term_id: UUID | None = None
    term_label: str | None = Field(default=None, max_length=64)
    class_id: UUID | None = None
    class_name: str | None = Field(default=None, max_length=128)
    course_id: UUID | None = None
    course_name: str | None = Field(default=None, max_length=128)
    teacher_id: UUID | None = None
    teacher_name: str | None = Field(default=None, max_length=128)
    start_date: date | None = None
    end_date: date | None = None
    use_date: date | None = None
    weekday: int | None = Field(default=None, ge=1, le=7)
    session_range: str | None = Field(default=None, max_length=64)
    start_time: time | None = None
    end_time: time | None = None
    status_code: str = Field(default="planned", max_length=64)
    remark: str | None = None
    # 保留旧请求形状；手工使用安排写接口统一返回 410，不再使用 strict 控制保存。
    strict: bool = True

    @field_validator("start_time", "end_time", mode="before")
    @classmethod
    def coerce_time(cls, value: Any) -> Any:
        return _parse_time(value)


class LabFaultContactPayload(_Payload):
    contact_name: str | None = Field(default=None, min_length=1, max_length=128)
    contact_phone: str | None = Field(default=None, min_length=5, max_length=32)
    image_file_ids: list[UUID] = Field(min_length=1, max_length=6)

    @field_validator("contact_name", "contact_phone", mode="before")
    @classmethod
    def trim_contact(cls, value):
        return value.strip() if isinstance(value, str) else value


class LabFaultReportPayload(LabFaultContactPayload):
    lesson_ref: LessonRef | None = None
    """实训室故障上报。"""

    lab_id: UUID
    device_id: UUID | None = None
    device_name: str | None = Field(default=None, max_length=128)
    target_type_code: str = Field(default="device", max_length=64)
    fault_type_code: str = Field(default="hardware", max_length=64)
    description: str = Field(min_length=1, max_length=2000)
    urgency_code: str = Field(default="normal", max_length=64)

    @field_validator("description", "contact_name", "contact_phone", mode="before")
    @classmethod
    def trim_text(cls, value):
        if isinstance(value, str):
            value = value.strip()
            if not value:
                raise ValueError("内容不能为空")
        return value


class LabFaultActionPayload(_Payload):
    """故障处置动作（后勤侧）。"""

    id: UUID
    action: str
    handler_name: str | None = Field(default=None, max_length=128)
    repair_note: str | None = Field(default=None, max_length=2000)
    device_status_code: str | None = Field(default=None, max_length=64)
