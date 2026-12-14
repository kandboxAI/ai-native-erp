from uuid import UUID
from fastapi import APIRouter, Depends, Query
from app.auth.dependencies import require_permissions
from app.auth.schemas import AuthenticatedUser
from app.core.response import success_response
from app.db.pagination import PageParams
from . import management_service as service
from .management_schemas import AssignmentCreate, EmployeeCreate

router = APIRouter(prefix="/api/hr", tags=["员工任职"])


@router.get("/setup")
async def setup(user: AuthenticatedUser = Depends(require_permissions(["hr_employee:list"]))):
    return success_response(await service.setup(user))


@router.get("/employees")
async def employees(params: PageParams = Depends(), user: AuthenticatedUser = Depends(require_permissions(["hr_employee:list"]))):
    return success_response(await service.employees(user, params))


@router.get("/people")
async def people(query: str = Query(default="", max_length=128), user: AuthenticatedUser = Depends(require_permissions(["hr_employee:create"]))):
    return success_response(await service.people(user, query))


@router.post("/employees")
async def hire(payload: EmployeeCreate, user: AuthenticatedUser = Depends(require_permissions(["hr_employee:create"]))):
    return success_response(await service.hire(user, payload))


@router.get("/employees/{employee_id}/assignments")
async def assignments(employee_id: UUID, user: AuthenticatedUser = Depends(require_permissions(["hr_position_assignment:list"]))):
    return success_response(await service.employee_assignments(user, employee_id))


@router.get("/positions")
async def positions(org_id: UUID, user: AuthenticatedUser = Depends(require_permissions(["hr_position_assignment:create"]))):
    return success_response(await service.position_options(user, org_id))


@router.post("/assignments")
async def assign(payload: AssignmentCreate, user: AuthenticatedUser = Depends(require_permissions(["hr_position_assignment:create"]))):
    return success_response(await service.assign(user, payload))


@router.post("/assignments/{item_id}/end")
async def end(item_id: UUID, user: AuthenticatedUser = Depends(require_permissions(["hr_position_assignment:update"]))):
    return success_response(await service.end(user, item_id))


@router.get("/users/{user_id}/employees")
async def user_employees(user_id: UUID, user: AuthenticatedUser = Depends(require_permissions(["hr_employee:list"]))):
    return success_response(await service.user_employees(user, user_id))
