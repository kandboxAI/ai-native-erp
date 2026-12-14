from __future__ import annotations

from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID

from app.auth.schemas import AuthenticatedUser
from app.auth.scope_filters import ensure_org_access
from app.core.exceptions import AppException
from app.framework.datetime_local import format_display_datetime, local_now, to_local_datetime
from app.framework.db.session import get_session_context
from app.modules.education.student_avatar_repository import student_avatar_urls
from app.modules.workflow.runtime.service import workflow_runtime_service
from app.modules.workflow.task.service import workflow_task_service

from . import integration  # noqa: F401  注册审批回调与业务适配
from .integration import BUSINESS_TYPE, workflow_variables
from .guardian_consent import confirmation_task_id, evidence_items
from .models import EduLeaveRequest
from .repository import repository, touch
from .schemas import StudentLeaveApprovalLog, StudentLeaveItem, StudentLeaveListQuery, StudentLeaveExtensionItem

EDITABLE_STATUSES = {"draft", "rejected"}


def leave_days_of(from_at: datetime, to_at: datetime) -> Decimal:
    """请假天数：覆盖的工作日（周一至周五）天数；全在周末时按自然日。工作日历接入前的近似（R-LEAVE-02）。"""
    start, end = to_local_datetime(from_at).date(), to_local_datetime(to_at).date()
    days = [start + timedelta(days=i) for i in range((end - start).days + 1)]
    workdays = sum(1 for day in days if day.weekday() < 5)
    return Decimal(workdays or len(days))


def _item(row: EduLeaveRequest, info: dict[str, Any], current_task_name: str | None = None) -> StudentLeaveItem:
    return StudentLeaveItem.model_validate(row).model_copy(update={**info, "current_task_name": current_task_name})


class StudentLeaveService:
    async def list(self, params: StudentLeaveListQuery, current_user: AuthenticatedUser) -> dict[str, Any]:
        async with get_session_context() as session:
            rows, total = await repository.list(session, params, current_user)
            avatar_urls = await student_avatar_urls(session, {row.student_id for row, *_ in rows})
            task_names = await repository.pending_task_names(session, [row.wf_instance_id for row, *_ in rows if row.wf_instance_id])
            items = [
                _item(
                    row,
                    {"student_no": student_no, "student_name": student_name, "applicant_name": applicant_name,
                     "student_avatar_url": avatar_urls.get(row.student_id)},
                    task_names.get(row.wf_instance_id) if row.wf_instance_id else None,
                ).model_dump(mode="json")
                for row, student_no, student_name, applicant_name in rows
            ]
            return {"items": items, "total": total, "page": params.page, "page_size": params.page_size}

    async def _visible(self, session, leave_id: UUID, current_user: AuthenticatedUser, action="detail") -> EduLeaveRequest:
        row = await repository.get_scoped(session, leave_id, current_user, action)
        if row is None:
            raise AppException("请假单不存在或无权查看", status_code=404)
        return row

    async def detail(self, leave_id: UUID, current_user: AuthenticatedUser, action="detail") -> StudentLeaveItem:
        async with get_session_context() as session:
            row = await self._visible(session, leave_id, current_user, action)
            info = await repository.display_info(session, row)
            info["student_avatar_url"] = (await student_avatar_urls(session, {row.student_id})).get(row.student_id)
            names = await repository.pending_task_names(session, [row.wf_instance_id] if row.wf_instance_id else [])
            item = _item(row, info, names.get(row.wf_instance_id) if row.wf_instance_id else None)
            from .extension_repository import history
            extensions = await history(session, row.id)
            can_extend = False
            if row.status_code == "approved" and row.returned_at is None and "student_leave:create" in current_user.permissions:
                can_extend = await self.can_apply_extension(session, row, current_user)
            item = item.model_copy(update={
                "can_extend": can_extend and not any(e.status_code in {"draft", "submitted"} for e in extensions),
                "can_check_in": row.leave_scope_code == "off_campus" and row.status_code == "approved"
                    and await repository.is_student_account(session, row.student_id, current_user.user_id),
                "extensions": [StudentLeaveExtensionItem.model_validate(e) for e in extensions],
                "guardian_confirmation_task_id": await confirmation_task_id(session, row, current_user),
                "guardian_consent_files": await evidence_items(session, row.id, row.wf_instance_id, current_user),
            })
        logs = [StudentLeaveApprovalLog(**log) for log in await self._approval_logs(row.id, current_user)]
        return item.model_copy(update={"approval_logs": logs})

    async def can_apply_extension(self, session, leave, user) -> bool:
        student = await repository.get_student(session, leave.student_id)
        if student is None:
            return False
        relations = await repository.applicant_relations(session, user.user_id, student, leave.class_id)
        return bool(relations & {"student", "parent"})

    async def _resolve_applicant_type(
        self, session, current_user: AuthenticatedUser, student, class_id: UUID, requested: str | None
    ) -> str:
        relations = await repository.applicant_relations(session, current_user.user_id, student, class_id)
        if requested:
            if requested in relations:
                return requested
            raise AppException("当前账号与该学生没有对应关系，不能以此身份发起请假", status_code=403)
        for candidate in ("homeroom", "parent", "student"):
            if candidate in relations:
                return candidate
        raise AppException("只有学生本人、监护人或该生所在班级的班主任可以发起请假", status_code=403)

    async def create(self, payload: dict[str, Any], current_user: AuthenticatedUser) -> StudentLeaveItem:
        from_at, to_at = to_local_datetime(payload["from_at"]), to_local_datetime(payload["to_at"])
        if from_at >= to_at:
            raise AppException("结束时间必须晚于开始时间", status_code=400)
        async with get_session_context() as session:
            student = await repository.get_student(session, payload["student_id"])
            if student is None:
                raise AppException("学生不存在", status_code=404)
            ensure_org_access(current_user, student.org_id, "student_leave:create")
            if not await repository.valid_leave_type(session, payload["leave_type_code"]):
                raise AppException("请假类型无效", status_code=400)
            klass = await repository.current_class(session, student.id)
            if klass is None:
                raise AppException("该学生当前没有所在班级，无法请假", status_code=400)
            applicant_type = await self._resolve_applicant_type(
                session, current_user, student, klass.id, payload.get("applicant_type_code")
            )
            if payload.get('can_use_in_portrait') is not None and applicant_type != 'homeroom':
                raise AppException('只有班主任代填时可设置纳入学生画像', 403)
            row = await repository.add(
                session,
                EduLeaveRequest(
                    org_id=student.org_id,
                    request_no=payload.get("request_no") or await repository.next_request_no(session),
                    student_id=student.id,
                    class_id=klass.id,
                    class_name_snapshot=klass.class_name,
                    leave_type_code=payload["leave_type_code"],
                    leave_scope_code=payload.get("leave_scope_code", "off_campus"),
                    from_at=from_at,
                    to_at=to_at,
                    leave_days=leave_days_of(from_at, to_at),
                    reason=payload.get("reason"),
                    applicant_type_code=applicant_type,
                    applicant_user_id=current_user.user_id,
                    status_code="draft",
                    can_use_in_portrait=payload["can_use_in_portrait"] if payload.get("can_use_in_portrait") is not None else True,
                    attachment_file_id=payload.get("attachment_file_id"),
                    created_by=current_user.user_id,
                    updated_by=current_user.user_id,
                ),
            )
            await workflow_runtime_service.start(
                business_type_code=BUSINESS_TYPE,
                business_id=row.id,
                org_id=row.org_id,
                variables=await workflow_variables(session, row.id),
                starter_choices=payload.get("starter_choices"),
                current_user=current_user,
                session=session,
                start_comment="提交请假申请",
            )
            await session.commit()
            leave_id = row.id
        return await self.detail(leave_id, current_user, "create")

    async def update(self, leave_id: UUID, payload: dict[str, Any], current_user: AuthenticatedUser) -> StudentLeaveItem:
        """被驳回的请假：申请人修改后再通过 /api/workflow_task/business/student_leave/{id}/resubmit 重新发起。"""
        if "student_leave:update" not in current_user.permissions:
            raise AppException("缺少权限：student_leave:update", status_code=403)
        async with get_session_context() as session:
            row = await repository.get_scoped(session, leave_id, current_user, "update", for_update=True)
            if row is None or row.applicant_user_id != current_user.user_id:
                raise AppException("请假单不存在或不是本人申请", status_code=404)
            if row.status_code not in EDITABLE_STATUSES:
                raise AppException("只有草稿或已驳回的请假可以修改", status_code=409)
            if payload.get("leave_type_code") and not await repository.valid_leave_type(session, payload["leave_type_code"]):
                raise AppException("请假类型无效", status_code=400)
            inclusion = payload.get('can_use_in_portrait')
            if inclusion is not None and row.can_use_in_portrait != inclusion:
                relations = await repository.applicant_relations(session, current_user.user_id, await repository.get_student(session, row.student_id), row.class_id)
                if 'homeroom' not in relations:
                    raise AppException('只有该生班主任可设置纳入学生画像', 403)
                row.can_use_in_portrait = inclusion
                from app.modules.education.student_portrait_scope_service import invalidate_sources
                await invalidate_sources(session, [row.student_id], row.org_id, current_user.user_id)
            for key in ("leave_type_code", "reason", "attachment_file_id"):
                if key in payload and payload[key] is not None:
                    setattr(row, key, payload[key])
            if payload.get("from_at"):
                row.from_at = to_local_datetime(payload["from_at"])
            if payload.get("to_at"):
                row.to_at = to_local_datetime(payload["to_at"])
            if row.from_at >= row.to_at:
                raise AppException("结束时间必须晚于开始时间", status_code=400)
            row.leave_days = leave_days_of(row.from_at, row.to_at)
            touch(row, current_user.user_id)
            session.add(row)
            await session.commit()
        return await self.detail(leave_id, current_user, "update")

    async def cancel(self, leave_id: UUID, current_user: AuthenticatedUser) -> StudentLeaveItem:
        if "student_leave:cancel" not in current_user.permissions:
            raise AppException("缺少权限：student_leave:cancel", status_code=403)
        async with get_session_context() as session:
            row = await repository.get_scoped(session, leave_id, current_user, "cancel", for_update=True)
            if row is None or row.applicant_user_id != current_user.user_id:
                raise AppException("请假单不存在或不是本人申请", status_code=404)
            if row.status_code not in {"submitted", "draft", "rejected"}:
                raise AppException("当前状态不能撤销", status_code=409)
            cancelled = await workflow_runtime_service.cancel_by_business(
                business_type_code=BUSINESS_TYPE, business_id=row.id, current_user=current_user, session=session
            )
            if not cancelled:
                row.status_code = "cancelled"
                touch(row, current_user.user_id)
                session.add(row)
            await session.commit()
        return await self.detail(leave_id, current_user, "cancel")

    async def mark_returned_in_session(self, session, row, current_user, *, location=None):
        """授权后的请假单在原事务内销假，并关闭核实待办；不单独提交。"""
        if not location and "student_leave:return" not in current_user.permissions:
            raise AppException("缺少销假权限", 403)
        if location:
            from .return_service import validate_check_in
            await validate_check_in(session, row, current_user, location)
            if row.status_code == "returned":
                from .return_followup import sync
                await sync(session, row, current_user.user_id)
                return
        if row.status_code != "approved":
            raise AppException("只有已批准的请假可以销假", status_code=409)
        row.status_code = "returned"
        row.returned_at = local_now()
        touch(row, current_user.user_id)
        session.add(row)
        from app.modules.education.attendance_repository import sync_leave_records
        await sync_leave_records(session, row, current_user.user_id)
        from .return_followup import sync
        await sync(session, row, current_user.user_id)

    async def mark_returned(self, leave_id: UUID, current_user: AuthenticatedUser, *, location=None) -> StudentLeaveItem:
        """老师销假、学生定位打卡共用同一事务逻辑。"""
        async with get_session_context() as session:
            action = "detail" if location else "return"
            row = await repository.get_scoped(session, leave_id, current_user, action, for_update=True)
            if row is None:
                raise AppException("请假单不存在或无权操作", status_code=404)
            await self.mark_returned_in_session(session, row, current_user, location=location)
            await session.commit()
        return await self.detail(leave_id, current_user, action)

    async def selectable_students(self, current_user: AuthenticatedUser, keyword: str | None, limit: int) -> list[dict[str, Any]]:
        async with get_session_context() as session:
            return await repository.selectable_students(
                session,
                current_user,
                keyword=keyword,
                limit=limit,
            )

    async def _approval_logs(self, leave_id: UUID, current_user: AuthenticatedUser) -> list[dict[str, str]]:
        try:
            timeline = await workflow_task_service.timeline_for_business(BUSINESS_TYPE, leave_id, current_user)
        except AppException:
            return []
        return [
            {
                "at": format_display_datetime(item.occurred_at) or "",
                "actor": item.actor_name or item.assignee_label or "",
                "action": item.action_label,
                "note": item.comment or "",
            }
            for item in timeline.items
        ]


service = StudentLeaveService()
