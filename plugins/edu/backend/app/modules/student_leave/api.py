"""学生请假接口：/api/student_leave。审批在 /api/workflow_task 中办理。"""

from __future__ import annotations

from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends

from app.auth.dependencies import require_permissions
from app.auth.schemas import AuthenticatedUser
from app.core.response import paginated_response, success_response

from .schemas import GateScan, ReturnCheckIn, ReturnCheckInSetting, StudentLeaveCreate, StudentLeaveListQuery, StudentLeaveUpdate
from .service import service
from .schemas import StudentLeaveExtensionCreate
from .extension_service import apply_extension

router = APIRouter(prefix="/api/student_leave", tags=["student_leave"])

RETURN_SETTING_PERMISSIONS = ["student_leave:list", "system_setting:update", "md_location:list"]


@router.get("/return-check-in-settings")
async def return_check_in_settings(user: AuthenticatedUser = Depends(require_permissions(RETURN_SETTING_PERMISSIONS))):
    from .return_service import get_check_in_setting
    return success_response(await get_check_in_setting(user))


@router.put("/return-check-in-settings")
async def update_return_check_in_settings(
    body: ReturnCheckInSetting,
    user: AuthenticatedUser = Depends(require_permissions(RETURN_SETTING_PERMISSIONS)),
):
    from .return_service import save_check_in_setting
    await save_check_in_setting(body, user)
    return success_response(body.model_dump(mode="json"))


@router.post("/gate/verify")
async def verify_gate(body: GateScan, user: AuthenticatedUser = Depends(require_permissions(["student_leave:gate_verify"]))):
    from .gate_service import verify
    return success_response(await verify(body.token, user))


@router.post("/{leave_id}/gate-pass")
async def issue_gate_pass(leave_id: UUID, user: AuthenticatedUser = Depends(require_permissions(["student_leave:detail"]))):
    from .gate_service import issue
    return success_response(await issue(leave_id, user))


@router.post("/{leave_id}/check-in")
async def check_in(leave_id: UUID, body: ReturnCheckIn,
                   user: AuthenticatedUser = Depends(require_permissions(["student_leave:detail"]))):
    item = await service.mark_returned(leave_id, user, location=body)
    return success_response(item.model_dump(mode="json"))


@router.post("/{leave_id}/extensions")
async def extend_leave(leave_id: UUID, body: StudentLeaveExtensionCreate,
                       current_user: AuthenticatedUser = Depends(require_permissions(["student_leave:create", "student_leave:detail"]))):
    result = await apply_extension(leave_id, body, current_user)
    return success_response(result.model_dump(mode="json"))


@router.get("/list", summary="学生请假列表")
async def list_leaves(
    params: StudentLeaveListQuery = Depends(),
    current_user: AuthenticatedUser = Depends(require_permissions(["student_leave:list"])),
) -> dict[str, Any]:
    """查询当前账号可见的学生请假记录，含姓名、起止时间和状态，可用于核对今日在假人数。"""
    return paginated_response(**await service.list(params, current_user))


@router.get("/students")
async def selectable_students(
    keyword: str | None = None,
    limit: int = 50,
    current_user: AuthenticatedUser = Depends(require_permissions(["student_leave:create"])),
) -> dict[str, Any]:
    """发起请假时可选的学生（本人、监护的孩子、当前所带班级的学生；代请假权限不扩大范围）。"""
    return success_response(await service.selectable_students(current_user, keyword, limit))


@router.get("/detail/{leave_id}", summary="学生请假详情")
async def leave_detail(
    leave_id: UUID,
    current_user: AuthenticatedUser = Depends(require_permissions(["student_leave:detail"])),
) -> dict[str, Any]:
    return success_response((await service.detail(leave_id, current_user)).model_dump(mode="json"))


@router.post("/create")
async def create_leave(
    body: StudentLeaveCreate,
    current_user: AuthenticatedUser = Depends(require_permissions(["student_leave:create"])),
) -> dict[str, Any]:
    item = await service.create(body.model_dump(exclude_none=True), current_user)
    return success_response(item.model_dump(mode="json"))


@router.put("/update/{leave_id}")
async def update_leave(
    leave_id: UUID,
    body: StudentLeaveUpdate,
    current_user: AuthenticatedUser = Depends(require_permissions(["student_leave:update"])),
) -> dict[str, Any]:
    item = await service.update(leave_id, body.model_dump(exclude_unset=True), current_user)
    return success_response(item.model_dump(mode="json"))


@router.post("/cancel/{leave_id}")
async def cancel_leave(
    leave_id: UUID,
    current_user: AuthenticatedUser = Depends(require_permissions(["student_leave:cancel"])),
) -> dict[str, Any]:
    return success_response((await service.cancel(leave_id, current_user)).model_dump(mode="json"))


@router.post("/return/{leave_id}")
async def return_leave(
    leave_id: UUID,
    current_user: AuthenticatedUser = Depends(require_permissions(["student_leave:return"])),
) -> dict[str, Any]:
    return success_response((await service.mark_returned(leave_id, current_user)).model_dump(mode="json"))
