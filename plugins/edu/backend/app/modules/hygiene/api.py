from datetime import date
from uuid import UUID
from fastapi import APIRouter, Depends, Query
from app.auth.dependencies import get_current_user, require_permissions
from app.auth.schemas import AuthenticatedUser
from app.core.response import success_response
from .schemas import ReportSave, ReportQuery, AssignmentSave
from .service import service

router = APIRouter(prefix="/api/hygiene", tags=["hygiene"])


@router.get("/teacher/options")
async def teacher_options(user: AuthenticatedUser = Depends(get_current_user)):
    return success_response(await service.options(user, teacher=True))


@router.get("/teacher/students")
async def teacher_students(class_id: UUID, day: date, user: AuthenticatedUser = Depends(get_current_user)):
    return success_response(await service.students(user, class_id, day, teacher=True))


@router.get("/teacher")
async def teacher_list(params: ReportQuery = Query(), user: AuthenticatedUser = Depends(get_current_user)):
    return success_response(await service.list(user, params, teacher=True))


@router.post("/teacher")
async def teacher_create(body: ReportSave, user: AuthenticatedUser = Depends(get_current_user)):
    return success_response(await service.save(user, body, teacher=True))


@router.get("/options")
async def options(user: AuthenticatedUser = Depends(require_permissions(["hygiene:list"]))):
    return success_response(await service.options(user))


@router.get("/assignment/options")
async def assignment_options(user: AuthenticatedUser = Depends(require_permissions(["hygiene:assignment"]))):
    return success_response(await service.options(user, action="assignment"))


@router.put("/assignment")
async def assign(body: AssignmentSave, user: AuthenticatedUser = Depends(require_permissions(["hygiene:assignment"]))):
    return success_response(await service.assign(user, body))


@router.get("/students")
async def students(class_id: UUID, day: date, user: AuthenticatedUser = Depends(require_permissions(["hygiene:list"]))):
    return success_response(await service.students(user, class_id, day))


@router.get("")
async def list_reports(params: ReportQuery = Query(), user: AuthenticatedUser = Depends(require_permissions(["hygiene:list"]))):
    return success_response(await service.list(user, params))


@router.post("")
async def create(body: ReportSave, user: AuthenticatedUser = Depends(require_permissions(["hygiene:create"]))):
    return success_response(await service.save(user, body))


@router.get("/{report_id}")
async def detail(report_id: UUID, user: AuthenticatedUser = Depends(require_permissions(["hygiene:detail"]))):
    return success_response(await service.detail(user, report_id))


@router.put("/{report_id}")
async def update(report_id: UUID, body: ReportSave, user: AuthenticatedUser = Depends(require_permissions(["hygiene:update"]))):
    return success_response(await service.save(user, body, report_id))


@router.delete("/{report_id}")
async def delete(report_id: UUID, expected_version: int = Query(ge=1), user: AuthenticatedUser = Depends(require_permissions(["hygiene:delete"]))):
    return success_response(await service.delete(user, report_id, expected_version))
