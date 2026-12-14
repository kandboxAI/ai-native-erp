"""教师画像（需求 2 / 批次 P2-2）接口：维度与指标配置、画像计算、汇总统计、成长任务与导出。

权限分工（与 `catalog_evaluation.py` 对齐）：
- `education:portrait:view`：查询权限范围内的画像快照（教师本人另走 `/me`，不受数据范围限制）；
- `education:portrait:manage`：维护画像维度与指标定义；
- `education:portrait:aggregate`：计算画像、补录人工指标、发布与归档；
- `education:portrait:summary`：查看教务科汇总画像；
- `education:portrait:export`：导出画像。

**需求 2 的权限隔离**：教师端只用 `/me`，服务层按 `visibility_code` 抹掉考核打分；
教务端用 `/snapshots`、`/summary` 等，走 `data_scope` 收窄。
"""

from __future__ import annotations

from datetime import date
from urllib.parse import quote
from uuid import UUID
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from .teaching_assessment_schemas import AssessmentListQuery

from app.auth.dependencies import get_current_user, require_permissions
from app.auth.schemas import AuthenticatedUser
from app.core.response import success_response
from app.framework.export.xlsx_builder import XLSX_MEDIA_TYPE

from .portrait_overview_schemas import OverviewTeachersResult, PortraitOverviewResult
from .portrait_overview_service import service as overview_service
from .portrait_service import service
from . import teaching_assessment_service as assessment_service
from .teaching_assessment_schemas import AssessmentPreview, AssessmentSave
from .schemas import (
    PortraitAggregatePayload,
    PortraitDimensionCreate,
    PortraitDimensionUpdate,
    PortraitExportQuery,
    PortraitGrowthCreate,
    PortraitGrowthQuery,
    PortraitGrowthUpdate,
    PortraitManualScore,
    PortraitMetricCreate,
    PortraitMetricUpdate,
    PortraitPublishPayload,
    PortraitSnapshotQuery,
    PortraitSummaryQuery,
)

router = APIRouter(prefix="/portrait", tags=["education"])
assessment_access = require_permissions([
    "education:portrait:view", "education:portrait:summary", assessment_service.ASSESS_PERMISSION,
])


@router.get("/teaching-assessments")
async def list_teaching_assessments(
    query: Annotated[AssessmentListQuery, Query()],
    user: AuthenticatedUser = Depends(assessment_access),
) -> dict:
    return success_response(await assessment_service.list_records(user, query))


@router.get("/teaching-assessments/{teacher_id}")
async def teaching_assessment(
    teacher_id: UUID, evaluation_month: date, user: AuthenticatedUser = Depends(assessment_access),
) -> dict:
    return success_response(await assessment_service.detail(user, teacher_id, evaluation_month))


@router.post("/teaching-assessments/{teacher_id}/recommend")
async def recommend_teaching_assessment(
    teacher_id: UUID, payload: AssessmentPreview, user: AuthenticatedUser = Depends(assessment_access),
) -> dict:
    return success_response(await assessment_service.preview(user, teacher_id, payload))


@router.put("/teaching-assessments/{teacher_id}")
async def save_teaching_assessment(
    teacher_id: UUID, payload: AssessmentSave, user: AuthenticatedUser = Depends(assessment_access),
) -> dict:
    return success_response(await assessment_service.save(user, teacher_id, payload))


# 事实资料与实时统计独立于评分快照及 AI；指定教师只向教务授权人员开放。
@router.get("/overview/teachers", response_model=OverviewTeachersResult)
async def overview_teachers(
    user: AuthenticatedUser = Depends(require_permissions(["education:portrait:view", "education:portrait:summary"])),
) -> dict:
    return success_response(await overview_service.teachers(user))


@router.get("/overview/me", response_model=PortraitOverviewResult)
async def my_overview(
    user: AuthenticatedUser = Depends(require_permissions(["education:portrait:view"])),
) -> dict:
    return success_response(await overview_service.overview(user, own=True))


@router.get("/overview/{teacher_id}", response_model=PortraitOverviewResult)
async def teacher_overview(
    teacher_id: UUID,
    user: AuthenticatedUser = Depends(require_permissions(["education:portrait:view", "education:portrait:summary"])),
) -> dict:
    return success_response(await overview_service.overview(user, teacher_id))


# ───────── 选项与配置 ─────────
@router.get("/options")
async def options(user: AuthenticatedUser = Depends(get_current_user)) -> dict:
    return success_response(await service.options(user))


@router.get("/dimensions")
async def list_dimensions(user: AuthenticatedUser = Depends(get_current_user)) -> dict:
    return success_response(await service.list_dimensions(user))


@router.post("/dimensions")
async def create_dimension(
    payload: PortraitDimensionCreate, user: AuthenticatedUser = Depends(get_current_user)
) -> dict:
    return success_response(await service.save_dimension(user, payload))


@router.patch("/dimensions/{dimension_id}")
async def update_dimension(
    dimension_id: UUID, payload: PortraitDimensionUpdate, user: AuthenticatedUser = Depends(get_current_user)
) -> dict:
    return success_response(await service.save_dimension(user, payload, dimension_id))


@router.delete("/dimensions/{dimension_id}")
async def delete_dimension(dimension_id: UUID, user: AuthenticatedUser = Depends(get_current_user)) -> dict:
    return success_response(await service.delete_dimension(user, dimension_id))


@router.post("/metrics")
async def create_metric(payload: PortraitMetricCreate, user: AuthenticatedUser = Depends(get_current_user)) -> dict:
    return success_response(await service.save_metric(user, payload))


@router.patch("/metrics/{metric_id}")
async def update_metric(
    metric_id: UUID, payload: PortraitMetricUpdate, user: AuthenticatedUser = Depends(get_current_user)
) -> dict:
    return success_response(await service.save_metric(user, payload, metric_id))


@router.delete("/metrics/{metric_id}")
async def delete_metric(metric_id: UUID, user: AuthenticatedUser = Depends(get_current_user)) -> dict:
    return success_response(await service.delete_metric(user, metric_id))


# ───────── 画像计算与查询 ─────────
@router.get("/teachers")
async def teachers(params: PortraitSnapshotQuery = Depends(), user: AuthenticatedUser = Depends(get_current_user)) -> dict:
    return success_response(await service.teachers(user, params))


@router.get("/snapshots")
async def list_snapshots(
    params: PortraitSnapshotQuery = Depends(), user: AuthenticatedUser = Depends(get_current_user)
) -> dict:
    return success_response(await service.list_snapshots(user, params))


@router.get("/snapshots/{snapshot_id}")
async def snapshot_detail(snapshot_id: UUID, user: AuthenticatedUser = Depends(get_current_user)) -> dict:
    return success_response(await service.snapshot_detail(user, snapshot_id))


@router.post("/snapshots/aggregate")
async def aggregate(
    payload: PortraitAggregatePayload, user: AuthenticatedUser = Depends(get_current_user)
) -> dict:
    return success_response(await service.aggregate(user, payload))


@router.post("/snapshots/manual")
async def save_manual(payload: PortraitManualScore, user: AuthenticatedUser = Depends(get_current_user)) -> dict:
    return success_response(await service.save_manual(user, payload))


@router.post("/snapshots/publish")
async def publish(payload: PortraitPublishPayload, user: AuthenticatedUser = Depends(get_current_user)) -> dict:
    return success_response(await service.publish(user, payload))


@router.post("/snapshots/archive")
async def archive(payload: PortraitPublishPayload, user: AuthenticatedUser = Depends(get_current_user)) -> dict:
    return success_response(await service.archive(user, payload))


# ───────── 教师本人（不受数据范围限制） ─────────
@router.get("/me")
async def me(
    params: PortraitSnapshotQuery = Depends(),
    user: AuthenticatedUser = Depends(require_permissions(["education:portrait:view"])),
) -> dict:
    return success_response(await service.me(user, params))


# ───────── 教务科汇总画像 ─────────
@router.get("/summary")
async def summary(params: PortraitSummaryQuery = Depends(), user: AuthenticatedUser = Depends(get_current_user)) -> dict:
    return success_response(await service.summary(user, params))


# ───────── 成长任务 ─────────
@router.get("/growths")
async def list_growths(
    params: PortraitGrowthQuery = Depends(), user: AuthenticatedUser = Depends(get_current_user)
) -> dict:
    return success_response(await service.list_growths(user, params))


@router.post("/growths")
async def create_growth(payload: PortraitGrowthCreate, user: AuthenticatedUser = Depends(get_current_user)) -> dict:
    return success_response(await service.create_growth(user, payload))


@router.patch("/growths/{growth_id}")
async def update_growth(
    growth_id: UUID, payload: PortraitGrowthUpdate, user: AuthenticatedUser = Depends(get_current_user)
) -> dict:
    return success_response(await service.update_growth(user, growth_id, payload))


# ───────── 导出 ─────────
@router.get("/export")
async def export(query: PortraitExportQuery = Depends(), user: AuthenticatedUser = Depends(get_current_user)) -> Response:
    filename, content = await service.export(user, query)
    return Response(
        content=content,
        media_type=XLSX_MEDIA_TYPE,
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename)}"},
    )


__all__ = ["router"]
