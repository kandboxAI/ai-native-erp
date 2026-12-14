"""学生请假接入审批流：状态回调、业务详情、业务负责人（班主任）。"""

from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlmodel.ext.asyncio.session import AsyncSession

from app.framework.datetime_local import format_display_datetime
from app.core.exceptions import AppException
from app.modules.education.workflow_defaults import CLASS_HEAD_TEACHER_RELATION, GUARDIAN_CONSENT_NODE, GUARDIAN_CONSENT_RELATION
from app.modules.workflow.notification import send_notification
from app.modules.workflow.integration.registry import (
    BusinessOwnerDef,
    WorkflowBusinessAdapter,
    WorkflowHookContext,
    register_business_adapter,
    register_business_hooks,
)

from .guardian_consent import confirmation_candidates, confirmation_decision, task_evidence_items
from .models import EduLeaveRequest
from .repository import repository, touch

BUSINESS_TYPE = "student_leave"  # 字典 wf_business_type
STATUS_BY_EVENT = {
    "started": "submitted",
    "task_completed": "submitted",
    "completed": "approved",
    "rejected": "rejected",
    "cancelled": "cancelled",
}


def _hook(event: str):
    async def handler(ctx: WorkflowHookContext) -> None:
        row = await ctx.session.get(EduLeaveRequest, ctx.business_id)
        if row is None:
            return
        row.status_code = STATUS_BY_EVENT[event]
        if event == "started":
            if row.leave_scope_code:
                from app.modules.education.workflow_defaults import default_student_leave_design
                from app.modules.workflow.models import WfInstance, WfDefinitionVersion
                instance = await ctx.session.get(WfInstance, ctx.instance_id)
                version = await ctx.session.get(WfDefinitionVersion, instance.version_id)
                design = (version.spiff_spec_snapshot or {}).get("design") if version else None
                if design != default_student_leave_design().model_dump(mode="json"):
                    raise AppException("请先发布新版学生请假审批模板，再提交申请", 409)
            row.wf_instance_id = ctx.instance_id
        touch(row, ctx.current_user.user_id if ctx.current_user else None)
        ctx.session.add(row)
        if event == "completed":
            from app.modules.education.attendance_repository import sync_leave_records
            await sync_leave_records(ctx.session, row, ctx.current_user.user_id if ctx.current_user else None)
        if event in {"completed", "rejected"}:
            await _notify_result(ctx, row, approved=event == "completed")

    return handler


async def _notify_result(ctx: WorkflowHookContext, row: EduLeaveRequest, *, approved: bool) -> None:
    info = await repository.display_info(ctx.session, row)
    scene_key = "student_leave.approved" if approved else "student_leave.rejected"
    from app.modules.education.family_notice import guardian_user_ids

    actors = {"applicant": [row.applicant_user_id], "guardian": await guardian_user_ids(ctx.session, [row.student_id])}
    if approved:
        actors["homeroom_teacher"] = await repository.head_teacher_user_ids(ctx.session, row.class_id)
    result = "已批准" if approved else "被驳回"
    await send_notification(
        ctx.session,
        scene_key=scene_key,
        actors=actors,
        business_type_code=BUSINESS_TYPE,
        business_id=row.id,
        org_id=row.org_id,
        event_key=f"{scene_key}:{ctx.instance_id}",
        source_module_code="student_affairs",
        created_by=ctx.current_user.user_id if ctx.current_user else None,
        payload={
            "title": f"学生请假{result}",
            "content": f"{info['student_name'] or ''}的请假（{row.request_no}）{result}" + (f"：{ctx.comment}" if ctx.comment else ""),
            "request_no": row.request_no,
            "student_name": info["student_name"],
            "student_id": str(row.student_id),
            "class_id": str(row.class_id) if row.class_id else None,
            "class_name": row.class_name_snapshot or "",
            "status_code": row.status_code,
        },
    )


async def _head_teachers(session: AsyncSession, business_id: UUID) -> list[UUID]:
    """请假学生在请假时所在班级（class_id）的当前班主任。"""
    row = await session.get(EduLeaveRequest, business_id)
    return await repository.head_teacher_user_ids(session, row.class_id) if row else []


async def _guardians(session: AsyncSession, business_id: UUID) -> list[UUID]:
    from app.modules.education.family_notice import guardian_user_ids
    row = await session.get(EduLeaveRequest, business_id)
    return await guardian_user_ids(session, [row.student_id]) if row else []


async def _summary(session: AsyncSession, business_id: UUID) -> str | None:
    row = await session.get(EduLeaveRequest, business_id)
    if row is None:
        return None
    info = await repository.display_info(session, row)
    leave_types = await repository.dict_labels(session, "edu_leave_type")
    return f"{info['student_name'] or ''} {leave_types.get(row.leave_type_code, row.leave_type_code)}（{row.request_no}）"


async def _avatar(session: AsyncSession, business_id: UUID) -> str | None:
    from app.modules.education.student_avatar_repository import student_avatar_urls
    row = await session.get(EduLeaveRequest, business_id)
    return (await student_avatar_urls(session, {row.student_id})).get(row.student_id) if row else None


async def _todo_summary(session: AsyncSession, business_id: UUID) -> str | None:
    row = await session.get(EduLeaveRequest, business_id)
    if row is None:
        return None
    return (f"{row.class_name_snapshot or '班级未记录'} · "
            f"{format_display_datetime(row.from_at)} ~ {format_display_datetime(row.to_at)} · "
            f"请假理由：{row.reason or '未填写'}")


async def _detail(session: AsyncSession, business_id: UUID) -> dict[str, Any]:
    row = await session.get(EduLeaveRequest, business_id)
    if row is None:
        return {"fields": [{"label": "提示", "value": "未找到对应的学生请假单"}], "tables": []}
    info = await repository.display_info(session, row)
    leave_types = await repository.dict_labels(session, "edu_leave_type")
    applicant_types = await repository.dict_labels(session, "edu_leave_applicant_type")
    statuses = await repository.dict_labels(session, "edu_leave_status")
    return {
        "fields": [
            {"label": "单号", "value": row.request_no},
            {"label": "学生", "value": f"{info['student_name'] or ''} / {info['student_no'] or ''}"},
            {"label": "班级", "value": row.class_name_snapshot or ""},
            {"label": "类型", "value": leave_types.get(row.leave_type_code, row.leave_type_code)},
            {"label": "请假范围", "value": {"on_campus": "校内请假", "off_campus": "外出请假"}.get(row.leave_scope_code, "—")},
            {"label": "时段", "value": f"{format_display_datetime(row.from_at)} ~ {format_display_datetime(row.to_at)}"},
            {"label": "天数", "value": f"{float(row.leave_days):g}"},
            {"label": "事由", "value": row.reason or ""},
            {"label": "申请人", "value": f"{info['applicant_name'] or ''}（{applicant_types.get(row.applicant_type_code, row.applicant_type_code)}）"},
            {"label": "提交时间", "value": format_display_datetime(row.created_at) or ""},
            {"label": "状态", "value": statuses.get(row.status_code, row.status_code)},
        ],
        "tables": [],
    }


async def workflow_variables(session: AsyncSession, business_id: UUID) -> dict[str, Any]:
    row = await session.get(EduLeaveRequest, business_id)
    if row is None:
        return {}
    return {
        "applicant_type_code": row.applicant_type_code,
        "leave_scope_code": row.leave_scope_code or "off_campus",
        "leave_days": float(row.leave_days),
        "request_no": row.request_no,
    }


register_business_hooks(BUSINESS_TYPE, {event: _hook(event) for event in STATUS_BY_EVENT})
from .analysis import prepare as analysis_prepare, analyze as analysis_run, access as analysis_access

register_business_adapter(
    WorkflowBusinessAdapter(
        business_type_code=BUSINESS_TYPE,
        label="学生请假",
        start_permission="student_leave:create",
        record_model=EduLeaveRequest,
        summary=_summary,
        avatar=_avatar,
        todo_summary=_todo_summary,
        detail=_detail,
        variables=workflow_variables,
        notifies_result=True,
        analysis_prepare=analysis_prepare,
        analysis_run=analysis_run,
        analysis_access=analysis_access,
        allow_quick_approve=True,
        allow_direct_start=False,
        task_decisions={GUARDIAN_CONSENT_NODE: confirmation_decision},
        approval_evidence_items=task_evidence_items,
        business_owners={
            CLASS_HEAD_TEACHER_RELATION: BusinessOwnerDef(CLASS_HEAD_TEACHER_RELATION, "班主任（请假学生所在班级）", _head_teachers),
            "student_leave_guardian": BusinessOwnerDef("student_leave_guardian", "请假学生的有效监护人", _guardians),
            GUARDIAN_CONSENT_RELATION: BusinessOwnerDef(GUARDIAN_CONSENT_RELATION, "家长或本班班主任", confirmation_candidates),
        },
    )
)

from . import extension_integration  # noqa: E402,F401
