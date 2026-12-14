from __future__ import annotations

from io import BytesIO
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, File, Header, Query, UploadFile
from fastapi.responses import Response

from app.auth.dependencies import require_any_permissions, require_permissions
from app.auth.schemas import AuthenticatedUser
from app.core.response import paginated_response, success_response
from app.framework.export.attachment_headers import binary_attachment_disposition

from . import inventory_policy as _inventory_policy  # noqa: F401  注册库存食材隔离规则
from .excel import build_menu_template, build_plan_workbook, parse_menu_workbook
from .ingredient_analysis import confirm_source, job_progress, read_analysis, retry_job, submit_analysis, visible_jobs
from .ledger_excel import build_ledger_workbook
from .ledger_schemas import LedgerDocumentWrite, LedgerListQuery, LedgerMonthQuery
from .ledger_service import service as ledger_service
from .schemas import (
    DailyProcurementGenerate,
    CreateInboundWrite,
    IngredientAnalysisConfirmWrite,
    IngredientAnalysisRequest,
    IngredientProfileListQuery,
    IngredientProfileWrite,
    NutritionOptimizeWrite,
    PlanGenerate,
    PlanListQuery,
    PlanMenuUpdate,
    PlanStatusWrite,
    ProcurementBatchUpdate,
    RecipeBatchConfirmWrite,
    RecipeListQuery,
    RecipeWrite,
)
from .service import service
from .planning_tasks import planning_tasks
from .archive_api import router as archive_router
from .plate_count_api import router as plate_count_router


router = APIRouter(prefix="/api/canteen", tags=["canteen"])
router.include_router(archive_router)
router.include_router(plate_count_router)
XLSX_MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


@router.get("/ledger/options")
async def ledger_options(
    current_user: AuthenticatedUser = Depends(require_permissions(["canteen_ledger:list"])),
) -> dict[str, Any]:
    return success_response(await ledger_service.options(current_user))


@router.get("/ledger/records")
async def ledger_records(
    query: LedgerListQuery = Depends(),
    current_user: AuthenticatedUser = Depends(require_permissions(["canteen_ledger:list"])),
) -> dict[str, Any]:
    result = await ledger_service.records(query, current_user)
    return paginated_response(
        items=result["items"],
        total=result["total"],
        page=result["page"],
        page_size=result["page_size"],
    )


@router.get("/ledger/overview")
async def ledger_overview(
    query: LedgerMonthQuery = Depends(),
    current_user: AuthenticatedUser = Depends(require_permissions(["canteen_ledger:list"])),
) -> dict[str, Any]:
    return success_response(await ledger_service.overview(query, current_user))


@router.put("/ledger/records/{order_id}/documents")
async def ledger_documents(
    order_id: UUID,
    payload: LedgerDocumentWrite,
    current_user: AuthenticatedUser = Depends(require_permissions(["canteen_ledger:update"])),
) -> dict[str, Any]:
    return success_response(await ledger_service.replace_documents(order_id, payload, current_user), "票证资料已保存")


@router.get("/ledger/export")
async def ledger_export(
    query: LedgerMonthQuery = Depends(),
    current_user: AuthenticatedUser = Depends(require_permissions(["canteen_ledger:export"])),
) -> Response:
    records: list[dict] = []
    page = 1
    while True:
        result = await ledger_service.records(
            LedgerListQuery(month=query.month, warehouse_id=query.warehouse_id, page=page, page_size=100),
            current_user,
        )
        records.extend(result["items"])
        if len(records) >= result["total"]:
            break
        page += 1
    overview = await ledger_service.overview(query, current_user)
    filename = f"食堂电子台账_{query.month}.xlsx"
    return Response(
        content=build_ledger_workbook(records, overview),
        media_type=XLSX_MEDIA_TYPE,
        headers={"Content-Disposition": binary_attachment_disposition(filename, ".xlsx")},
    )


@router.get("/procurement/options")
async def options(
    current_user: AuthenticatedUser = Depends(require_permissions(["canteen_plan:list"])),
) -> dict[str, Any]:
    return success_response(await service.options(current_user))


@router.get("/recipe/options")
async def recipe_options(
    current_user: AuthenticatedUser = Depends(require_permissions(["canteen_recipe:list"])),
) -> dict[str, Any]:
    return success_response(await service.options(current_user, archive_kind="recipes"))


@router.get("/ingredient/options")
async def ingredient_options(
    current_user: AuthenticatedUser = Depends(require_permissions(["canteen_ingredient:list"])),
) -> dict[str, Any]:
    return success_response(await service.options(current_user, archive_kind="ingredients"))


@router.get("/ingredient/list")
async def ingredient_list(
    query: IngredientProfileListQuery = Depends(),
    _: AuthenticatedUser = Depends(require_permissions(["canteen_ingredient:list"])),
) -> dict[str, Any]:
    result = await service.ingredient_list(query)
    return paginated_response(**result)


@router.get("/ingredient/analysis-jobs")
async def ingredient_analysis_jobs(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    current_user: AuthenticatedUser = Depends(require_permissions(["canteen_ingredient:list", "canteen_ingredient:create"])),
) -> dict[str, Any]:
    items, total = await visible_jobs(current_user, page=page, page_size=page_size)
    return paginated_response(items=items, total=total, page=page, page_size=page_size)


@router.post("/ingredient/analysis-jobs/{job_id}/retry")
async def ingredient_analysis_retry(
    job_id: UUID,
    current_user: AuthenticatedUser = Depends(require_permissions(["canteen_ingredient:list", "canteen_ingredient:create"])),
) -> dict[str, Any]:
    await retry_job(current_user, job_id)
    return success_response(message="已提交重新分析")


@router.get("/ingredient/analysis-jobs/progress")
async def ingredient_analysis_progress(
    job_ids: Annotated[list[UUID], Query(min_length=1, max_length=100)],
    current_user: AuthenticatedUser = Depends(require_permissions(["canteen_ingredient:list", "canteen_ingredient:create"])),
) -> dict[str, Any]:
    return success_response(await job_progress(current_user, job_ids))


@router.get("/ingredient/analysis/{item_id}")
async def ingredient_analysis_detail(
    item_id: UUID,
    profile_id: UUID | None = None,
    current_user: AuthenticatedUser = Depends(require_permissions(["canteen_ingredient:list"])),
) -> dict[str, Any]:
    return success_response(await read_analysis(current_user, item_id, profile_id))


@router.post("/ingredient/analysis/{item_id}")
async def ingredient_analysis_submit(
    item_id: UUID,
    payload: IngredientAnalysisRequest,
    profile_id: UUID | None = None,
    current_user: AuthenticatedUser = Depends(require_permissions(["canteen_ingredient:list"])),
) -> dict[str, Any]:
    return success_response(await submit_analysis(current_user, item_id, profile_id, payload))


@router.post("/ingredient/analysis/{item_id}/confirm-source")
async def ingredient_analysis_confirm(
    item_id: UUID,
    payload: IngredientAnalysisConfirmWrite,
    profile_id: UUID | None = None,
    current_user: AuthenticatedUser = Depends(require_permissions(["canteen_ingredient:list"])),
) -> dict[str, Any]:
    return success_response(await confirm_source(current_user, item_id, profile_id, payload.source_url, payload.food_category))


@router.post("/ingredient")
async def ingredient_create(
    payload: IngredientProfileWrite,
    current_user: AuthenticatedUser = Depends(require_permissions(["canteen_ingredient:create"])),
) -> dict[str, Any]:
    return success_response(await service.ingredient_save(None, payload, current_user))


@router.put("/ingredient/{profile_id}")
async def ingredient_update(
    profile_id: UUID,
    payload: IngredientProfileWrite,
    current_user: AuthenticatedUser = Depends(require_permissions(["canteen_ingredient:update"])),
) -> dict[str, Any]:
    return success_response(await service.ingredient_save(profile_id, payload, current_user))


@router.delete("/ingredient/{profile_id}")
async def ingredient_delete(
    profile_id: UUID,
    current_user: AuthenticatedUser = Depends(require_permissions(["canteen_ingredient:list", "canteen_ingredient:delete"])),
) -> dict[str, Any]:
    await service.ingredient_delete(profile_id, current_user)
    return success_response({"deleted": True})


@router.get("/recipe/list")
async def recipe_list(
    query: RecipeListQuery = Depends(),
    _: AuthenticatedUser = Depends(require_permissions(["canteen_recipe:list"])),
) -> dict[str, Any]:
    result = await service.recipe_list(query)
    return paginated_response(**result)


@router.get("/recipe/{recipe_id}")
async def recipe_detail(
    recipe_id: UUID,
    _: AuthenticatedUser = Depends(require_permissions(["canteen_recipe:detail"])),
) -> dict[str, Any]:
    return success_response(await service.recipe_detail(recipe_id))


@router.post("/recipe")
async def recipe_create(
    payload: RecipeWrite,
    current_user: AuthenticatedUser = Depends(require_permissions(["canteen_recipe:create"])),
) -> dict[str, Any]:
    return success_response(await service.recipe_save(None, payload, current_user))


@router.post("/recipe/batch/confirm")
async def recipe_batch_confirm(
    payload: RecipeBatchConfirmWrite,
    current_user: AuthenticatedUser = Depends(require_permissions(["canteen_recipe:update"])),
) -> dict[str, Any]:
    result = await service.recipe_batch_confirm(payload, current_user)
    return success_response(result, f"已批量确认 {result['confirmed_count']} 个菜谱配方")


@router.put("/recipe/{recipe_id}")
async def recipe_update(
    recipe_id: UUID,
    payload: RecipeWrite,
    current_user: AuthenticatedUser = Depends(require_permissions(["canteen_recipe:update"])),
) -> dict[str, Any]:
    return success_response(await service.recipe_save(recipe_id, payload, current_user))


@router.delete("/recipe/{recipe_id}")
async def recipe_delete(
    recipe_id: UUID,
    current_user: AuthenticatedUser = Depends(require_permissions(["canteen_recipe:delete"])),
) -> dict[str, Any]:
    await service.recipe_delete(recipe_id, current_user)
    return success_response({"deleted": True})


@router.get("/plan/list")
async def plan_list(
    query: PlanListQuery = Depends(),
    current_user: AuthenticatedUser = Depends(require_permissions(["canteen_plan:list"])),
) -> dict[str, Any]:
    result = await service.plan_list(query, current_user)
    return paginated_response(**result)


@router.get("/plan/{plan_id}")
async def plan_detail(
    plan_id: UUID,
    current_user: AuthenticatedUser = Depends(require_permissions(["canteen_plan:detail"])),
) -> dict[str, Any]:
    return success_response(await service.plan_detail(plan_id, current_user))


@router.post("/plan/generate-task")
async def start_generate_plan(
    payload: PlanGenerate, background: BackgroundTasks,
    current_user: AuthenticatedUser = Depends(require_permissions(["canteen_plan:create"])),
    request_id: UUID | None = Header(default=None, alias="X-Canteen-Task-Id"),
):
    return success_response(await planning_tasks.start(background, "generate", payload, current_user, request_id=request_id), "计算任务已开始")


@router.get("/plan/tasks/{task_id}")
async def planning_task_status(
    task_id: UUID,
    current_user: AuthenticatedUser = Depends(require_any_permissions(["canteen_plan:create", "canteen_plan:update"])),
):
    return success_response(await planning_tasks.status(str(task_id), current_user))


@router.post("/plan/{plan_id}/nutrition-optimize-task")
async def start_optimize_plan(
    plan_id: UUID, payload: NutritionOptimizeWrite, background: BackgroundTasks,
    current_user: AuthenticatedUser = Depends(require_permissions(["canteen_plan:update"])),
    request_id: UUID | None = Header(default=None, alias="X-Canteen-Task-Id"),
):
    return success_response(await planning_tasks.start(background, "optimize", payload, current_user, plan_id, request_id=request_id), "计算任务已开始")


@router.post("/plan/generate")
async def generate_plan(
    payload: PlanGenerate,
    current_user: AuthenticatedUser = Depends(require_permissions(["canteen_plan:create"])),
) -> dict[str, Any]:
    return success_response(await service.generate_plan(payload, current_user), "周期菜谱与采购测算已生成")


@router.put("/plan/{plan_id}/procurement")
async def update_procurement(
    plan_id: UUID,
    payload: ProcurementBatchUpdate,
    current_user: AuthenticatedUser = Depends(require_permissions(["canteen_plan:update"])),
) -> dict[str, Any]:
    return success_response(await service.update_procurement(plan_id, payload, current_user))


@router.post("/plan/{plan_id}/daily-procurement")
async def generate_daily_procurement(
    plan_id: UUID,
    payload: DailyProcurementGenerate,
    current_user: AuthenticatedUser = Depends(require_permissions(["canteen_plan:create", "canteen_plan:detail"])),
) -> dict[str, Any]:
    return success_response(await service.generate_daily_procurement(plan_id, payload, current_user), "日采购计划已生成")


@router.put("/plan/{plan_id}/menu")
async def update_plan_menu(
    plan_id: UUID,
    payload: PlanMenuUpdate,
    current_user: AuthenticatedUser = Depends(require_permissions(["canteen_plan:update"])),
) -> dict[str, Any]:
    return success_response(
        await service.update_plan_menu(plan_id, payload, current_user),
        "菜谱、采购计划和营养分析已重新计算",
    )


@router.post("/plan/{plan_id}/nutrition-optimize")
async def optimize_plan_nutrition(
    plan_id: UUID,
    payload: NutritionOptimizeWrite,
    current_user: AuthenticatedUser = Depends(require_permissions(["canteen_plan:update"])),
) -> dict[str, Any]:
    result = await service.optimize_plan_nutrition(plan_id, payload, current_user)
    return success_response(
        result,
        "营养优化已应用" if result["applied"] else result["message"],
    )


@router.post("/plan/{plan_id}/status")
async def transition_plan(
    plan_id: UUID,
    payload: PlanStatusWrite,
    current_user: AuthenticatedUser = Depends(require_permissions(["canteen_plan:confirm"])),
) -> dict[str, Any]:
    return success_response(await service.transition(plan_id, payload.status_code, current_user))


@router.post("/plan/{plan_id}/cancel")
async def cancel_plan(
    plan_id: UUID,
    current_user: AuthenticatedUser = Depends(require_permissions(["canteen_plan:cancel"])),
) -> dict[str, Any]:
    return success_response(await service.cancel_plan(plan_id, current_user), "采购计划已取消")


@router.delete("/plan/{plan_id}")
async def delete_plan(
    plan_id: UUID,
    current_user: AuthenticatedUser = Depends(require_permissions(["canteen_plan:delete"])),
) -> dict[str, Any]:
    await service.delete_plan(plan_id, current_user)
    return success_response({"deleted": True})


@router.post("/plan/{plan_id}/inbound")
async def create_inbound(
    plan_id: UUID,
    payload: CreateInboundWrite,
    current_user: AuthenticatedUser = Depends(
        require_permissions(["canteen_plan:create_inbound", "inventory_inbound:create"])
    ),
) -> dict[str, Any]:
    return success_response(await service.create_inbound(plan_id, payload, current_user), "采购入库草稿已生成")


@router.get("/plan/{plan_id}/export")
async def export_plan(
    plan_id: UUID,
    current_user: AuthenticatedUser = Depends(require_permissions(["canteen_plan:export"])),
) -> Response:
    plan = await service.plan_detail(plan_id, current_user)
    body = build_plan_workbook(plan)
    filename = f"菜谱采购计划_{plan['plan_no']}.xlsx"
    return Response(
        content=body,
        media_type=XLSX_MEDIA_TYPE,
        headers={"Content-Disposition": binary_attachment_disposition(filename, ".xlsx")},
    )


@router.get("/menu-import/template")
async def menu_template(
    _: AuthenticatedUser = Depends(require_permissions(["canteen_plan:import"])),
) -> Response:
    filename = "菜谱导入模板.xlsx"
    return Response(
        content=build_menu_template(),
        media_type=XLSX_MEDIA_TYPE,
        headers={"Content-Disposition": binary_attachment_disposition(filename, ".xlsx")},
    )


@router.post("/menu-import/preview")
async def menu_import_preview(
    file: UploadFile = File(...),
    _: AuthenticatedUser = Depends(require_permissions(["canteen_plan:import"])),
) -> dict[str, Any]:
    content = await file.read()
    rows, errors = parse_menu_workbook(content)
    return success_response({"rows": rows, "errors": errors, "row_count": len(rows), "failed_count": len(errors)})

