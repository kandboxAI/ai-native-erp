"""教师请假 HTTP 接口，完整路径 ``/api/education/teacher-leaves``。

需求 4：「将教师请假报备与审批流程线上化，并与调课、考勤系统联动」。

权限
----
- 教师侧发起 / 撤回 / 安排代课 → ``education:teacher-leave:apply``；
- 教务科审批与代课推荐 → ``education:teacher-leave:approve``；
- 查看 → ``education:teacher-leave:view``（related 范围下教师只看本人）。
"""

from __future__ import annotations

from datetime import date as _date

from fastapi import APIRouter, Depends, Query

from app.auth.dependencies import require_any_permissions, require_permissions
from app.auth.schemas import AuthenticatedUser
from app.core.exceptions import AppException
from app.core.response import success_response

from .teacher_leave_schemas import (
    SubstituteRecommendQuery,
    TeacherLeaveCreate,
    TeacherLeaveItemsWrite,
    TeacherLeaveQuery,
    TeacherLeaveReview,
)
from .teacher_leave_service import (
    PERM_APPLY,
    PERM_APPROVE,
    PERM_VIEW,
    teacher_leave_service as service,
)
from .teacher_leave_summary_schemas import LeaveSummaryQuery
from .teacher_leave_summary_service import PERM_SUMMARY, PERM_EXPORT, read_summary, export_summary

router = APIRouter(prefix="/teacher-leaves", tags=["education:teacher-leave"])

@router.post("/summary/list")
async def monthly_summary(payload: LeaveSummaryQuery,
    current_user: AuthenticatedUser = Depends(require_permissions([PERM_SUMMARY]))):
    return success_response(await read_summary(payload, current_user))


@router.post("/summary/export")
async def monthly_summary_export(payload: LeaveSummaryQuery,
    current_user: AuthenticatedUser = Depends(require_permissions([PERM_EXPORT]))):
    from fastapi.responses import Response
    from app.framework.export.attachment_headers import binary_attachment_disposition
    from app.framework.export.xlsx_builder import XLSX_MEDIA_TYPE
    return Response(await export_summary(payload, current_user), media_type=XLSX_MEDIA_TYPE,
        headers={"Content-Disposition": binary_attachment_disposition(f"教师请假汇总-{payload.month}.xlsx", ".xlsx")})


@router.get("/options")
async def options(current_user: AuthenticatedUser = Depends(require_permissions([PERM_VIEW]))):
    """下拉选项：请假类型、状态、教师。"""
    return success_response(await service.options(current_user))


@router.post("/list")
async def list_leaves(
    payload: TeacherLeaveQuery,
    current_user: AuthenticatedUser = Depends(require_permissions([PERM_VIEW])),
):
    return success_response(await service.list_leaves(payload, current_user))


@router.get("/{leave_id}")
async def leave_detail(
    leave_id: str,
    current_user: AuthenticatedUser = Depends(require_permissions([PERM_VIEW])),
):
    """请假详情，含逐节受影响课次与代课安排。"""
    return success_response(await service.detail(leave_id, current_user))


@router.post("")
async def create_leave(
    payload: TeacherLeaveCreate,
    current_user: AuthenticatedUser = Depends(require_permissions([PERM_APPLY])),
):
    """发起请假；受影响课次默认按已发布课表自动展开。"""
    return success_response(await service.create(payload, current_user, submit=True))


@router.post("/{leave_id}/resubmit")
async def resubmit_leave(
    leave_id: str,
    payload: TeacherLeaveCreate,
    current_user: AuthenticatedUser = Depends(require_permissions([PERM_APPLY])),
):
    return success_response(await service.create(payload, current_user, leave_id=leave_id))


@router.post("/{leave_id}/items")
async def arrange_items(
    leave_id: str,
    payload: TeacherLeaveItemsWrite,
    current_user: AuthenticatedUser = Depends(
        # 教师为自己请假指定代课；教务科代为安排（审批时要逐节落代课）—— 两者都需要
        require_any_permissions([PERM_APPLY, PERM_APPROVE])
    ),
):
    """安排受影响课次：指定代课教师，或改自习（``self_study``）。"""
    return success_response(await service.arrange_items(leave_id, payload, current_user))


@router.post("/{leave_id}/withdraw")
async def withdraw_leave(
    leave_id: str,
    current_user: AuthenticatedUser = Depends(require_permissions([PERM_APPLY])),
):
    """教师撤回（仅待审批可撤）。"""
    return success_response(await service.withdraw(leave_id, current_user))


@router.post("/{leave_id}/review")
async def review_leave(
    leave_id: str,
    payload: TeacherLeaveReview,
    current_user: AuthenticatedUser = Depends(require_permissions([PERM_APPROVE])),
):
    """教务科单级审批。通过时同事务为每节受影响课次生成调代课单。"""
    return success_response(await service.review(leave_id, payload, current_user))


@router.get("/{leave_id}/recommend")
async def recommend_substitute(
    leave_id: str,
    schedule_entry_id: str = Query(..., description="课表条目"),
    occurrence_date: str = Query(..., description="实际上课日期；YYYY-MM-DD"),
    limit: int | None = Query(default=None, ge=1, le=10000),
    current_user: AuthenticatedUser = Depends(
        # 教师自查（为自己请假找代课）与教务科代为安排都用得上 ⇒ 任一即可。
        require_any_permissions([PERM_APPLY, PERM_APPROVE])
    ),
):
    """代课教师推荐（规则打分，非黑盒）：返回候选 + 每个候选的可解释理由 + 被排除名单。"""
    try:
        day = _date.fromisoformat(occurrence_date)
    except ValueError:
        raise AppException("上课日期格式应为 YYYY-MM-DD") from None
    return success_response(
        await service.recommend(leave_id, schedule_entry_id, day, current_user, limit=limit)
    )


__all__ = ["router"]
