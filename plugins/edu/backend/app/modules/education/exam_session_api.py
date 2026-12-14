"""排考 HTTP 接口，完整路径 ``/api/education/exam-sessions``。

需求 3：「与排课系统联动排考，将考试时间段按一节课排入课表并自动生成成绩单。」

权限
----
- 查看 → ``education:exam-schedule:view``；
- 排考（手工排定 / 一键排考 / 改状态 / 删除）→ ``education:exam-schedule:manage``。
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends

from app.auth.dependencies import require_permissions
from app.auth.schemas import AuthenticatedUser
from app.core.response import success_response

from .exam_session_schemas import (
    ExamSessionAutoPlan,
    ExamSessionQuery,
    ExamSessionStatusWrite,
    ExamSessionWrite,
)
from .exam_session_service import (
    PERM_MANAGE,
    PERM_VIEW,
    exam_schedule_service as service,
)

router = APIRouter(prefix="/exam-sessions", tags=["education:exam-schedule"])


@router.get("/options")
async def options(current_user: AuthenticatedUser = Depends(require_permissions([PERM_VIEW])), exam_id: UUID | None = None):
    """下拉选项：考试、节次、考场、监考教师、状态。"""
    return success_response(await service.options(current_user, exam_id))


@router.post("/list")
async def list_sessions(
    payload: ExamSessionQuery,
    current_user: AuthenticatedUser = Depends(require_permissions([PERM_VIEW])),
):
    return success_response(await service.list_sessions(payload, current_user))


@router.get("/{session_id}")
async def session_detail(
    session_id: str,
    current_user: AuthenticatedUser = Depends(require_permissions([PERM_VIEW])),
):
    return success_response(await service.detail(session_id, current_user))


@router.post("")
async def save_session(
    payload: ExamSessionWrite,
    current_user: AuthenticatedUser = Depends(require_permissions([PERM_MANAGE])),
):
    """手工排定一场考试（同一开课计划重复提交视为修改）。"""
    return success_response(await service.save_session(payload, current_user))


@router.post("/auto-plan")
async def auto_plan(
    payload: ExamSessionAutoPlan,
    current_user: AuthenticatedUser = Depends(require_permissions([PERM_MANAGE])),
):
    """一键排考：按一节课把考试铺进时间窗，自动生成成绩单并通知监考教师。"""
    return success_response(await service.auto_plan(payload, current_user))


@router.post("/{session_id}/status")
async def change_status(
    session_id: str,
    payload: ExamSessionStatusWrite,
    current_user: AuthenticatedUser = Depends(require_permissions([PERM_MANAGE])),
):
    """推进场次状态（草稿→已排定→进行中→已结束）。"""
    return success_response(await service.change_status(session_id, payload, current_user))


@router.delete("/{session_id}")
async def delete_session(
    session_id: str,
    current_user: AuthenticatedUser = Depends(require_permissions([PERM_MANAGE])),
):
    return success_response(await service.delete_session(session_id, current_user))


__all__ = ["router"]