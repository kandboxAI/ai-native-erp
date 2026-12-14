from datetime import datetime
from uuid import UUID
from fastapi import APIRouter, Depends, Query, Response
from app.auth.dependencies import require_permissions
from app.auth.schemas import AuthenticatedUser
from app.core.response import success_response, paginated_response
from app.db.pagination import PageParams
from .activity_repository import READ_COMMISSION, SUBMIT_SETTLEMENT, EXPORT_SETTLEMENT
from .activity_schemas import WorkLogBody, WorkLogQuery, SettlementBody, SettlementSubmit, SettlementExportQuery
from .activity_service import call

router = APIRouter(tags=["招生老师工作记录与核算"])


@router.get("/api/admission_work_log/teachers")
async def log_teachers(user: AuthenticatedUser = Depends(require_permissions(["admission_work_log:list"]))):
    return success_response(await call("teacher_options", user))


@router.get("/api/admission_work_log/list")
async def logs(params: WorkLogQuery = Depends(), user: AuthenticatedUser = Depends(require_permissions(["admission_work_log:list"]))):
    return paginated_response(**await call("list_logs", params.teacher_id, params, user))


@router.post("/api/admission_work_log/create")
async def create_log(body: WorkLogBody, user: AuthenticatedUser = Depends(require_permissions(["admission_work_log:create"]))):
    return success_response(await call("save_log", None, body, user, write=True))


@router.put("/api/admission_work_log/update/{ident}")
async def update_log(ident: UUID, body: WorkLogBody, user: AuthenticatedUser = Depends(require_permissions(["admission_work_log:update"]))):
    return success_response(await call("save_log", ident, body, user, write=True))


@router.delete("/api/admission_work_log/delete/{ident}")
async def remove_log(ident: UUID, expected_updated_at: datetime = Query(...), user: AuthenticatedUser = Depends(require_permissions(["admission_work_log:delete"]))):
    return success_response(await call("delete_log", ident, expected_updated_at, user, write=True))


@router.post("/api/admission_teacher/{teacher_id}/settlements/preview")
async def preview(teacher_id: UUID, body: SettlementBody, user: AuthenticatedUser = Depends(require_permissions(["admission_settlement:list"]))):
    return success_response(await call("preview", teacher_id, body, user))


@router.post("/api/admission_teacher/{teacher_id}/settlements/save")
async def save(teacher_id: UUID, body: SettlementBody, user: AuthenticatedUser = Depends(require_permissions(["admission_settlement:save"]))):
    return success_response(await call("save_settlement", teacher_id, body, user, write=True))


@router.get("/api/admission_teacher/{teacher_id}/settlements")
async def history(teacher_id: UUID, params: PageParams = Depends(), user: AuthenticatedUser = Depends(require_permissions(["admission_settlement:list"]))):
    return paginated_response(**await call("list_settlements", teacher_id, params, user))


@router.get("/api/admission_teacher/{teacher_id}/settlements/{ident}")
async def detail(teacher_id: UUID, ident: UUID, user: AuthenticatedUser = Depends(require_permissions(["admission_settlement:list"]))):
    return success_response(await call("detail_settlement", teacher_id, ident, user))


@router.post("/api/admission_teacher/{teacher_id}/settlements/{ident}/submit")
async def submit(teacher_id: UUID, ident: UUID, body: SettlementSubmit,
                 user: AuthenticatedUser = Depends(require_permissions([SUBMIT_SETTLEMENT]))):
    return success_response(await call("submit_settlement", teacher_id, ident, body, user, write=True))


@router.get("/api/admission_commission/list")
async def finance_commissions(params: PageParams = Depends(),
                              user: AuthenticatedUser = Depends(require_permissions([READ_COMMISSION]))):
    return paginated_response(**await call("list_finance_commissions", params, user))


@router.get("/api/admission_settlement/export")
async def export_settlements(query: SettlementExportQuery = Depends(),
    user: AuthenticatedUser = Depends(require_permissions([EXPORT_SETTLEMENT, "admission_settlement:list"]))):
    from urllib.parse import quote
    from .settlement_export import export_month
    content = await export_month(query, user)
    name = quote(f"招生核算汇总-{query.month}.xlsx")
    return Response(content, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename=admission-settlements-{query.month}.xlsx; filename*=UTF-8''{name}",
                 "Cache-Control": "no-store"})


from app.modules.operation_log.policy import SensitiveAuditRule, register_sensitive_rule
register_sensitive_rule(SensitiveAuditRule("/api/admission_settlement/export", frozenset({"GET"}),
    "admission", "admission_settlement", "招生核算月度导出", action_code="export", id_keys=()))
