from datetime import date
from uuid import UUID
from fastapi import APIRouter, Depends, Query
from app.auth.dependencies import get_current_user, require_any_permissions, require_permissions
from app.auth.schemas import AuthenticatedUser
from app.core.response import success_response
from .schemas import HazardCreate, HazardQuery, IncidentCreate, IncidentProcess, IncidentQuery
from .service import hazard_service, service

router = APIRouter(prefix="/api/safety_incident", tags=["safety_incident"])


@router.get("/options")
async def options(user: AuthenticatedUser = Depends(require_permissions(["safety_incident:list"]))):
    return success_response(await service.read("options", user))


@router.get("/students")
async def students(class_id: UUID, day: date, user: AuthenticatedUser = Depends(require_permissions(["safety_incident:list"]))):
    return success_response(await service.read("students", user, class_id, day))


@router.get("")
async def list_incidents(params: IncidentQuery = Query(), user: AuthenticatedUser = Depends(require_permissions(["safety_incident:list"]))):
    return success_response(await service.read("list_incidents", user, params))


@router.post("")
async def create(body: IncidentCreate, user: AuthenticatedUser = Depends(require_permissions(["safety_incident:create"]))):
    return success_response(await service.create(body, user))


@router.get("/{incident_id}")
async def detail(incident_id: UUID, user: AuthenticatedUser = Depends(require_permissions(["safety_incident:detail"]))):
    return success_response(await service.read("detail", user, incident_id, action="detail"))


@router.post("/{incident_id}/notify-parent")
async def notify_parent(incident_id: UUID, payload: dict, user: AuthenticatedUser = Depends(get_current_user)):
    return success_response(await service.notify_parent(incident_id, str(payload.get("note") or ""), user))


@router.post("/{incident_id}/process")
async def process(incident_id: UUID, body: IncidentProcess, user: AuthenticatedUser = Depends(get_current_user)):
    return success_response(await service.process(incident_id, body, user))


hazard_router = APIRouter(prefix="/api/student_hazard", tags=["student_hazard"])


@hazard_router.get("/options")
async def hazard_options(user: AuthenticatedUser = Depends(require_permissions(["student_hazard:list"]))):
    return success_response(await hazard_service.read("options", user))


@hazard_router.get("/students")
async def hazard_students(class_id: UUID, day: date, user: AuthenticatedUser = Depends(require_permissions(["student_hazard:list"]))):
    return success_response(await hazard_service.read("students", user, class_id, day))


@hazard_router.get("")
async def list_hazards(params: HazardQuery = Query(), user: AuthenticatedUser = Depends(require_permissions(["student_hazard:list"]))):
    return success_response(await hazard_service.read("list_incidents", user, params))


@hazard_router.post("")
async def create_hazard(body: HazardCreate, user: AuthenticatedUser = Depends(require_permissions(["student_hazard:create"]))):
    return success_response(await hazard_service.create(body, user))


@hazard_router.get("/{incident_id}")
async def hazard_detail(incident_id: UUID, user: AuthenticatedUser = Depends(require_permissions(["student_hazard:detail"]))):
    return success_response(await hazard_service.read("detail", user, incident_id, action="detail"))


@hazard_router.post("/{incident_id}/process")
async def process_hazard(
    incident_id: UUID,
    body: IncidentProcess,
    user: AuthenticatedUser = Depends(require_any_permissions(["student_hazard:process", "student_hazard:accept"])),
):
    return success_response(await hazard_service.process(incident_id, body, user))
