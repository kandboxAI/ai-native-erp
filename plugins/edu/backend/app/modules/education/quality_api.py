"""教学质量评估（需求 16 / 批次 P2-1）接口：指标定义、评估任务、聚合、人工补录、发布、看板与导出。

权限分工（与 `catalog_evaluation.py` 对齐）：
- `education:quality:view`：查询任务、指标、记录与看板；
- `education:quality:manage`：维护评估任务与指标定义；
- `education:quality:aggregate`：聚合评估、补录人工评分、调整权重；
- `education:quality:publish`：发布与归档；
- `education:quality:export`：导出评估结果。

**取数口径**（Q-3）：跨模块取数一律走 `education/metrics.py`（只读聚合层），
本接口不直接读其它业务表，也不改各模块内部实现。
"""

from __future__ import annotations

from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, Depends
from fastapi.responses import Response

from app.auth.dependencies import get_current_user
from app.auth.schemas import AuthenticatedUser
from app.core.response import success_response
from app.framework.export.xlsx_builder import XLSX_MEDIA_TYPE

from .quality_service import service
from .schemas import (
    QualityAggregatePayload,
    QualityDashboardQuery,
    QualityExportQuery,
    QualityManualScorePayload,
    QualityMetricUpdate,
    QualityRecordQuery,
    QualityTaskCreate,
    QualityTaskQuery,
    QualityTaskUpdate,
    QualityWeights,
)

router = APIRouter(prefix="/quality", tags=["education"])


@router.get("/options")
async def options(user: AuthenticatedUser = Depends(get_current_user)) -> dict:
    return success_response(await service.options(user))


@router.get("/metrics")
async def metrics(user: AuthenticatedUser = Depends(get_current_user)) -> dict:
    data = await service.options(user)
    return success_response({"items": data["metrics"]})


@router.patch("/metrics/{metric_key}")
async def save_metric(
    metric_key: str, payload: QualityMetricUpdate, user: AuthenticatedUser = Depends(get_current_user)
) -> dict:
    return success_response(await service.save_metric(user, metric_key, payload))


# ───────── 评估任务 ─────────
@router.get("/tasks")
async def list_tasks(params: QualityTaskQuery = Depends(), user: AuthenticatedUser = Depends(get_current_user)) -> dict:
    return success_response(await service.list_tasks(user, params))


@router.post("/tasks")
async def create_task(payload: QualityTaskCreate, user: AuthenticatedUser = Depends(get_current_user)) -> dict:
    return success_response(await service.create_task(user, payload))


@router.get("/tasks/{task_id}")
async def task_detail(task_id: UUID, user: AuthenticatedUser = Depends(get_current_user)) -> dict:
    return success_response(await service.task_detail(user, task_id))


@router.patch("/tasks/{task_id}")
async def update_task(
    task_id: UUID, payload: QualityTaskUpdate, user: AuthenticatedUser = Depends(get_current_user)
) -> dict:
    return success_response(await service.update_task(user, task_id, payload))


@router.delete("/tasks/{task_id}")
async def delete_task(task_id: UUID, user: AuthenticatedUser = Depends(get_current_user)) -> dict:
    return success_response(await service.delete_task(user, task_id))


@router.post("/tasks/{task_id}/aggregate")
async def aggregate(
    task_id: UUID,
    payload: QualityAggregatePayload | None = None,
    user: AuthenticatedUser = Depends(get_current_user),
) -> dict:
    return success_response(await service.aggregate(user, task_id, payload or QualityAggregatePayload()))


@router.post("/tasks/{task_id}/weights")
async def save_weights(
    task_id: UUID, payload: QualityWeights, user: AuthenticatedUser = Depends(get_current_user)
) -> dict:
    return success_response(await service.save_weights(user, task_id, payload))


@router.post("/tasks/{task_id}/publish")
async def publish(task_id: UUID, user: AuthenticatedUser = Depends(get_current_user)) -> dict:
    return success_response(await service.publish(user, task_id))


@router.post("/tasks/{task_id}/archive")
async def archive(task_id: UUID, user: AuthenticatedUser = Depends(get_current_user)) -> dict:
    return success_response(await service.archive(user, task_id))


# ───────── 评估记录 ─────────
@router.get("/records")
async def list_records(
    params: QualityRecordQuery = Depends(), user: AuthenticatedUser = Depends(get_current_user)
) -> dict:
    return success_response(await service.list_records(user, params))


@router.get("/records/{record_id}")
async def record_detail(record_id: UUID, user: AuthenticatedUser = Depends(get_current_user)) -> dict:
    return success_response(await service.record_detail(user, record_id))


@router.post("/records/manual")
async def save_manual(payload: QualityManualScorePayload, user: AuthenticatedUser = Depends(get_current_user)) -> dict:
    return success_response(await service.save_manual(user, payload))


# ───────── 看板与导出 ─────────
@router.get("/dashboard")
async def dashboard(
    params: QualityDashboardQuery = Depends(), user: AuthenticatedUser = Depends(get_current_user)
) -> dict:
    return success_response(await service.dashboard(user, params))


@router.get("/export")
async def export(query: QualityExportQuery = Depends(), user: AuthenticatedUser = Depends(get_current_user)) -> Response:
    filename, content = await service.export(user, query)
    return Response(
        content=content,
        media_type=XLSX_MEDIA_TYPE,
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename)}"},
    )


__all__ = ["router"]
