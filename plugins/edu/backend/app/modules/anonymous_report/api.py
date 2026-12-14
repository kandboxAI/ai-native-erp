from uuid import UUID
from fastapi import APIRouter, Depends, Query
from app.auth.dependencies import get_current_user, require_permissions
from app.auth.schemas import AuthenticatedUser
from app.core.response import success_response
from .schemas import ReportCreate, ReportQuery, ReportProcess
from .service import service

router = APIRouter(prefix="/api/anonymous_report", tags=["anonymous_report"])


@router.post("/student")
async def create(body: ReportCreate, user: AuthenticatedUser = Depends(require_permissions(['anonymous_report:submit']))):
    return success_response(await service.call("create", user, body, write=True))


@router.get("/student")
async def mine(params: ReportQuery = Query(), user: AuthenticatedUser = Depends(require_permissions(['anonymous_report:submit']))):
    return success_response(await service.call("list_reports", user, params, student=True))


@router.get("/student/{report_id}")
async def mine_detail(report_id: UUID, user: AuthenticatedUser = Depends(require_permissions(['anonymous_report:submit']))):
    return success_response(await service.call("detail", user, report_id, student=True))


@router.get("")
async def list_reports(params: ReportQuery = Query(), user: AuthenticatedUser = Depends(require_permissions(["anonymous_report:list"]))):
    return success_response(await service.call("list_reports", user, params))


@router.get("/{report_id}")
async def detail(report_id: UUID, user: AuthenticatedUser = Depends(require_permissions(["anonymous_report:detail"]))):
    return success_response(await service.call("detail", user, report_id))


@router.post("/{report_id}/process")
async def process(report_id: UUID, body: ReportProcess, user: AuthenticatedUser = Depends(require_permissions(["anonymous_report:process"]))):
    return success_response(await service.call("process", user, report_id, body, write=True))
