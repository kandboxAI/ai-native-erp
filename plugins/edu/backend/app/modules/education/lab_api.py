"""实训室管理（需求 18 / 批次 P2-3）接口。

路径前缀 `/api/education/lab`。前端两个页面（教务端 `training-room/usage`、
后勤端 `training-room/logistics`）共用同一份 `snapshot`，差异只在页面展示。

权限分工：
- `education:lab:view`：快照与下拉（两页都靠它）；
- `education:lab:manage`：实训室档案与设备台账的增改删；
- `education:lab:usage`：保留旧使用安排接口鉴权，写操作统一返回 410，课程统一通过排课安排；
- `education:lab:fault`：故障上报；
- `education:lab:repair`：仅兼容未关联工单的历史故障处置；
- `repair_order:accept`：原上报人在可见故障中验收，后勤处置沿用报修权限；
- `education:lab:export`：导出 CSV 台账。

**边界**：实训室设备采购单属后勤物资采购，不由教务端维护，
`/purchase/*` 两条路由保留形状但明确返回 400，避免前端静默失败。
"""

from __future__ import annotations

from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response

from app.auth.dependencies import require_permissions
from app.auth.schemas import AuthenticatedUser
from app.core.exceptions import AppException
from app.core.response import success_response

from .lab_schemas import (
    LabDeviceSavePayload,
    LabFaultActionPayload,
    LabFaultContactPayload,
    LabFaultReportPayload,
    LabSavePayload,
    LabScheduleSavePayload,
)
from .lab_service import service
from app.modules.repair_order.schemas import RepairDecisionBody

router = APIRouter(prefix="/lab", tags=["education"])

READ = ["education:lab:view"]
WRITE_LAB = ["education:lab:manage"]
WRITE_USAGE = ["education:lab:usage"]
WRITE_FAULT = ["education:lab:fault"]
WRITE_REPAIR = ["education:lab:repair"]
EXPORT = ["education:lab:export"]


@router.get("/options")
async def options(user: AuthenticatedUser = Depends(require_permissions(READ))) -> dict:
    return success_response(await service.options(user))


@router.get("/snapshot")
async def snapshot(user: AuthenticatedUser = Depends(require_permissions(READ))) -> dict:
    return success_response(await service.snapshot(user))


# ───────── 实训室档案 ─────────


@router.post("/save")
async def save_lab(payload: LabSavePayload, user: AuthenticatedUser = Depends(require_permissions(WRITE_LAB))) -> dict:
    return success_response(await service.save_lab(payload, user))


@router.delete("/{lab_id}")
async def delete_lab(lab_id: UUID, user: AuthenticatedUser = Depends(require_permissions(WRITE_LAB))) -> dict:
    return success_response(await service.delete_lab(lab_id, user))


# ───────── 设备台账 ─────────


@router.post("/device/save")
async def save_device(payload: LabDeviceSavePayload, user: AuthenticatedUser = Depends(require_permissions(WRITE_LAB))) -> dict:
    return success_response(await service.save_device(payload, user))


@router.delete("/device/{device_id}")
async def delete_device(device_id: UUID, user: AuthenticatedUser = Depends(require_permissions(WRITE_LAB))) -> dict:
    return success_response(await service.delete_device(device_id, user))


# ───────── 历史使用安排兼容入口（写入已停用） ─────────


@router.post("/schedule/save", deprecated=True, summary="手工使用安排已停用，请通过排课维护")
async def save_schedule(payload: LabScheduleSavePayload, user: AuthenticatedUser = Depends(require_permissions(WRITE_USAGE))) -> dict:
    return success_response(await service.save_schedule(payload, user))


@router.delete("/schedule/{usage_id}", deprecated=True, summary="历史手工使用安排仅供查询")
async def delete_schedule(usage_id: UUID, user: AuthenticatedUser = Depends(require_permissions(WRITE_USAGE))) -> dict:
    return success_response(await service.delete_schedule(usage_id, user))


# ───────── 故障 ─────────


@router.post("/fault/report")
async def report_fault(payload: LabFaultReportPayload, user: AuthenticatedUser = Depends(require_permissions(WRITE_FAULT))) -> dict:
    return success_response(await service.report_fault(payload, user))


@router.post("/fault/action")
async def fault_action(payload: LabFaultActionPayload, user: AuthenticatedUser = Depends(require_permissions(WRITE_REPAIR))) -> dict:
    return success_response(await service.fault_action(payload, user))


@router.get("/fault/{fault_id}/progress")
async def fault_progress(fault_id: UUID, user: AuthenticatedUser = Depends(require_permissions(READ))) -> dict:
    return success_response(await service.fault_progress(fault_id, user))


@router.post("/fault/{fault_id}/submit")
async def supplement_fault(fault_id: UUID, payload: LabFaultContactPayload,
                           user: AuthenticatedUser = Depends(require_permissions(WRITE_FAULT))) -> dict:
    return success_response(await service.supplement_fault(fault_id, payload, user))


@router.post("/fault/{fault_id}/accept")
async def accept_fault(fault_id: UUID, payload: RepairDecisionBody,
                       user: AuthenticatedUser = Depends(require_permissions([*READ, "repair_order:accept"]))) -> dict:
    return success_response(await service.fault_decision(fault_id, payload.model_dump(), user, approved=True))


@router.post("/fault/{fault_id}/reject")
async def reject_fault(fault_id: UUID, payload: RepairDecisionBody,
                       user: AuthenticatedUser = Depends(require_permissions([*READ, "repair_order:accept"]))) -> dict:
    return success_response(await service.fault_decision(fault_id, payload.model_dump(), user, approved=False))


# ───────── 采购单：本期不由教务端维护 ─────────


@router.post("/purchase/save")
async def save_purchase(_: AuthenticatedUser = Depends(require_permissions(WRITE_LAB))) -> dict:
    raise AppException("实训室设备采购单由后勤物资采购维护，教务端不提供登记入口", status_code=400)


@router.post("/purchase/action")
async def purchase_action(_: AuthenticatedUser = Depends(require_permissions(WRITE_LAB))) -> dict:
    raise AppException("实训室设备采购单由后勤物资采购维护，教务端不提供处置入口", status_code=400)


# ───────── 导出 ─────────


@router.get("/export")
async def export_lab(
    kind: str = Query(default="lab", pattern="^(lab|device|fault)$"),
    user: AuthenticatedUser = Depends(require_permissions(EXPORT)),
) -> Response:
    filename, content = await service.export(user, kind=kind)
    return Response(
        content=content,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename)}"},
    )
