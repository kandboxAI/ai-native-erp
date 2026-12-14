"""学生离校资产核查接入通用审批流。"""

from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlmodel.ext.asyncio.session import AsyncSession

from app.framework.datetime_local import format_display_datetime
from app.framework.db.models import utc_now
from app.modules.education.workflow_defaults import CLASS_HEAD_TEACHER_RELATION
from app.modules.workflow.integration.registry import (
    BusinessOwnerDef,
    WorkflowBusinessAdapter,
    WorkflowHookContext,
    register_business_adapter,
    register_business_hooks,
)

from .exit_asset_models import EduGradAssetCheck
from .exit_asset_repository import exit_asset_repository as repo
from .exit_asset_service import BUSINESS_TYPE, ExitAssetCheckService


async def _hook_completed(ctx: WorkflowHookContext) -> None:
    row = await repo.by_id(ctx.session, ctx.business_id)
    if row is None:
        return
    row.status_code = "pending_inspection"
    row.homeroom_approved_at = utc_now()
    row.homeroom_approved_by = ctx.current_user.user_id if ctx.current_user else None
    row.updated_at = utc_now()
    row.updated_by = ctx.current_user.user_id if ctx.current_user else None
    ctx.session.add_all(
        [
            row,
            ExitAssetCheckService._action(
                row, "homeroom_approved", ctx.current_user, ctx.comment
            ),
        ]
    )


async def _hook_rejected(ctx: WorkflowHookContext) -> None:
    row = await repo.by_id(ctx.session, ctx.business_id)
    if row is None:
        return
    row.status_code = "homeroom_rejected"
    row.updated_at = utc_now()
    row.updated_by = ctx.current_user.user_id if ctx.current_user else None
    ctx.session.add_all(
        [
            row,
            ExitAssetCheckService._action(
                row, "homeroom_rejected", ctx.current_user, ctx.comment
            ),
        ]
    )


async def _hook_cancelled(ctx: WorkflowHookContext) -> None:
    row = await repo.by_id(ctx.session, ctx.business_id)
    if row is None or row.status_code == "cleared":
        return
    row.status_code = "cancelled"
    row.updated_at = utc_now()
    row.updated_by = ctx.current_user.user_id if ctx.current_user else None
    ctx.session.add(row)


async def _head_teachers(session: AsyncSession, business_id: UUID) -> list[UUID]:
    row = await repo.by_id(session, business_id)
    return await repo.head_teacher_user_ids(session, row.class_id) if row else []


async def _summary(session: AsyncSession, business_id: UUID) -> str | None:
    row = await repo.by_id(session, business_id)
    if row is None:
        return None
    student = await repo.student(session, row.student_id)
    if student is None:
        return "学生离校资产核查"
    return f"{await repo.student_name(session, student)} 离校资产核查"


async def _detail(session: AsyncSession, business_id: UUID) -> dict[str, Any]:
    row = await repo.by_id(session, business_id)
    if row is None:
        return {"fields": [{"label": "提示", "value": "未找到离校资产核查单"}], "tables": []}
    student = await repo.student(session, row.student_id)
    lines = await repo.lines(session, row.id)
    return {
        "fields": [
            {"label": "学生", "value": await repo.student_name(session, student) if student else ""},
            {"label": "学号", "value": student.student_no if student else ""},
            {"label": "班级", "value": row.class_name_snapshot or ""},
            {"label": "住宿", "value": row.dorm_room_snapshot or "走读"},
            {"label": "提交时间", "value": format_display_datetime(row.created_at) or ""},
        ],
        "tables": [
            {
                "title": "待核查项目",
                "columns": ["项目", "数量", "说明"],
                "rows": [
                    [line.item_name_snapshot, f"{line.quantity}{line.unit_name_snapshot}", line.note or ""]
                    for line in lines
                ],
            }
        ],
    }


register_business_hooks(
    BUSINESS_TYPE,
    {
        "completed": _hook_completed,
        "rejected": _hook_rejected,
        "cancelled": _hook_cancelled,
    },
)
register_business_adapter(
    WorkflowBusinessAdapter(
        business_type_code=BUSINESS_TYPE,
        label="学生离校资产核查",
        start_permission="student:update",
        record_model=EduGradAssetCheck,
        summary=_summary,
        detail=_detail,
        variables=lambda session, business_id: _variables(session, business_id),
        business_owners={
            CLASS_HEAD_TEACHER_RELATION: BusinessOwnerDef(
                CLASS_HEAD_TEACHER_RELATION,
                "班主任（离校学生当前班级）",
                _head_teachers,
            )
        },
    )
)


async def _variables(session: AsyncSession, business_id: UUID) -> dict[str, Any]:
    row = await repo.by_id(session, business_id)
    return {"has_dormitory_assignment": row.has_dormitory_assignment} if row else {}
