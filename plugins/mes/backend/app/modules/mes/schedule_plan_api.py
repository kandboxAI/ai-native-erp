from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.exc import IntegrityError

from app.auth.dependencies import require_permissions
from app.core.exceptions import AppException
from app.core.response import success_response,paginated_response
from app.framework.harness_context import is_model_request
from .schedule_plan_schemas import (
    ReadinessUpdate, SchedulePlanAdjustment, SchedulePlanCommand, SchedulePlanCreate,
    SchedulePlanEntriesQuery, SchedulePlanQuery,
)
from .schedule_plan_service import service

router=APIRouter(prefix="/schedule-plans",tags=["MES自动排程方案"])


@router.get("", summary="分页查找 MES 排程方案", description="按方案编号或名称 keyword 搜索，建议 page_size 不超过 20。使用返回的 id（UUID）查询方案摘要，不能将显示编号 plan_no 作为路径参数。")
async def page(query:SchedulePlanQuery=Depends(),user=Depends(require_permissions(["mes:schedule:list"]))):
    return paginated_response(**await service.page(query,user))


@router.post("")
async def create(body:SchedulePlanCreate,user=Depends(require_permissions(["mes:schedule:manage"]))):
    try:return success_response(await service.create(body,user))
    except IntegrityError as error:raise AppException("方案资料冲突或已被修改，请重新读取后计算",409) from error


@router.get(
    "/{identifier}", summary="查询 MES 排程方案摘要",
    description="智能体读取方案状态、排程窗口、未排工序数量和预测放行。identifier 使用方案列表返回的 id（UUID）。查看工序、逐件阶段或失败原因时，调用 GET /api/mes/schedule-plans/{identifier}/entries 分页读取。预测时间不代表实际报工或发货。",
)
async def detail(identifier:UUID,user=Depends(require_permissions(["mes:schedule:list"]))):
    if is_model_request():
        return success_response(await service.summary(identifier, user))
    return success_response(await service.detail(identifier, user))


@router.get(
    "/{identifier}/entries", summary="分页读取 MES 排程工序、逐件阶段或失败原因",
    description="用 GET 和方案 UUID 调用。section 取 operations（各工序是否排上及预计起止）、segments（逐件加工、检验和设备安排）或 issues（失败或校验原因）。用 page 和 page_size 分页，page_size 最大 20，按 total 判断是否还有下一页。",
)
async def entries(
    identifier: UUID, query: Annotated[SchedulePlanEntriesQuery, Query()],
    user=Depends(require_permissions(["mes:schedule:list"])),
):
    return paginated_response(**await service.entries(identifier, query, user))


# 排产管理页包含调整原因和人员信息，不发布为模型工具。
@router.get("/{identifier}/review", include_in_schema=False)
async def review(identifier: UUID, user=Depends(require_permissions(["mes:schedule:list"]))):
    return success_response(await service.detail(identifier, user, review=True))


@router.post("/{identifier}/apply")
async def apply(identifier:UUID,body:SchedulePlanCommand,user=Depends(require_permissions(["mes:schedule:manage","mes:schedule:apply"]))):
    try:return success_response(await service.apply(identifier,body,user))
    except IntegrityError as error:raise AppException("方案关联发生变化，未应用，请重新计算",409) from error


@router.post("/{identifier}/adjust", include_in_schema=False)
async def adjust(identifier: UUID, body: SchedulePlanAdjustment,
                 user=Depends(require_permissions(["mes:schedule:list", "mes:schedule:manage"]))):
    try:
        return success_response(await service.adjust(identifier, body, user))
    except IntegrityError as error:
        raise AppException("方案关联资料已变化，未保存调整，请重新读取方案", 409) from error


@router.post("/{identifier}/cancel")
async def cancel(identifier:UUID,body:SchedulePlanCommand,user=Depends(require_permissions(["mes:schedule:manage"]))):
    return success_response(await service.cancel(identifier,body,user))


@router.put("/{identifier}/readiness")
async def readiness(identifier:UUID,body:ReadinessUpdate,user=Depends(require_permissions(["mes:schedule:manage"]))):
    return success_response(await service.update_readiness(identifier,body,user))
