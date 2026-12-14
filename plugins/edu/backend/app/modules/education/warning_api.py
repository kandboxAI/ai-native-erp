"""预警帮扶接口；PC 和手机共用同一授权及业务契约。"""
from uuid import UUID
from fastapi import APIRouter, Depends

from app.auth.dependencies import require_any_permissions, require_permissions
from app.auth.schemas import AuthenticatedUser
from app.core.response import success_response
from .warning_schemas import HelpPlanSave, WarningAction, WarningQuery, WarningRuleSave
from .warning_service import warning_service

router = APIRouter(tags=["学业预警与帮扶"])


@router.get("/warnings")
async def warnings(params: WarningQuery = Depends(), user: AuthenticatedUser = Depends(require_permissions(["student_warning:list"]))):
    return success_response(await warning_service.list(user, params))


@router.get("/warnings/options")
async def warning_options(user: AuthenticatedUser = Depends(require_permissions(["student_warning:list"]))):
    return success_response(await warning_service.options(user))


@router.get("/warnings/{ticket_id}")
async def warning_detail(ticket_id: UUID, user: AuthenticatedUser = Depends(require_permissions(["student_warning:list"]))):
    return success_response(await warning_service.detail(ticket_id, user))


@router.put("/warnings/{ticket_id}/plan")
async def save_plan(ticket_id: UUID, payload: HelpPlanSave, user: AuthenticatedUser = Depends(require_permissions(["student_warning:handle"]))):
    return success_response(await warning_service.save_plan(ticket_id, payload, user))


@router.post("/warnings/action")
async def warning_action(payload: WarningAction, user: AuthenticatedUser = Depends(require_any_permissions([
    "student_warning:handle", "student_warning:assign", "student_warning:review",
]))):
    return success_response(await warning_service.act(payload, user))


@router.get("/warning-rules")
async def warning_rules(user: AuthenticatedUser = Depends(require_permissions(["student_warning:list"]))):
    return success_response(await warning_service.rules(user))


@router.post("/warning-rules")
async def save_warning_rule(payload: WarningRuleSave, user: AuthenticatedUser = Depends(require_permissions(["student_warning:rule"]))):
    return success_response(await warning_service.save_rule(payload, user))
