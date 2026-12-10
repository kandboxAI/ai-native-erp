from app.core.exceptions import AppException
from app.auth.scope_filters import ensure_org_access
from app.framework.datetime_local import format_display_datetime
from app.modules.workflow.integration.registry import (
    BusinessOwnerDef, WorkflowBusinessAdapter, register_business_adapter, register_business_hooks,
)
from . import extension_repository as repository
from .extension_service import BUSINESS_TYPE
from .models import EduLeaveExtension
from .repository import repository as leaves, touch


async def head_teachers(session, business_id):
    extension = await repository.get_extension(session, business_id)
    leave = await repository.parent(session, extension.leave_id) if extension else None
    return await leaves.head_teacher_user_ids(session, leave.class_id) if leave else []


async def access(session, business_id, user):
    extension = await repository.get_extension(session, business_id)
    return bool(extension and "student_leave:detail" in user.permissions and
                await leaves.get_scoped(session, extension.leave_id, user, "detail"))


async def summary(session, business_id):
    extension = await repository.get_extension(session, business_id)
    if extension is None:
        return None
    leave = await repository.parent(session, extension.leave_id)
    info = await leaves.display_info(session, leave)
    return f"{info['student_name'] or ''} · 续假（{leave.request_no}）"


async def detail(session, business_id):
    extension = await repository.get_extension(session, business_id)
    if extension is None:
        return {"fields": [], "tables": []}
    leave = await repository.parent(session, extension.leave_id)
    info = await leaves.display_info(session, leave)
    return {"fields": [
        {"label": "学生", "value": info["student_name"]},
        {"label": "原请假单", "value": leave.request_no},
        {"label": "原批准结束时间", "value": format_display_datetime(extension.previous_to_at)},
        {"label": "申请延长至", "value": format_display_datetime(extension.to_at)},
        {"label": "逾期续假", "value": "是" if extension.created_at > extension.previous_to_at else "否"},
        {"label": "续假原因", "value": extension.reason},
    ], "tables": []}


def hook(event):
    async def handle(ctx):
        extension = await repository.get_extension(ctx.session, ctx.business_id)
        if extension is None:
            raise AppException("续假申请不存在", 404)
        leave = await repository.parent(ctx.session, extension.leave_id, lock=True)
        actor_id = ctx.current_user.user_id if ctx.current_user else None
        if event in {"started", "completed"}:
            if leave.status_code != "approved" or leave.returned_at is not None:
                raise AppException("原请假已销假或不再有效，不能续假", 409)
            if leave.to_at != extension.previous_to_at or extension.to_at <= leave.to_at:
                raise AppException("原请假结束时间已变化，请重新申请续假", 409)
        if event == "started":
            if ctx.current_user is None:
                raise AppException("续假申请人不存在", 403)
            ensure_org_access(ctx.current_user, leave.org_id, "student_leave:create")
            from .extension_service import require_extension_applicant
            await require_extension_applicant(ctx.session, leave, ctx.current_user)
            if extension.applicant_user_id != ctx.current_user.user_id:
                raise AppException("只能提交本人的续假申请", 403)
            if any(row.id != extension.id and row.status_code in {"draft", "submitted"}
                   for row in await repository.history(ctx.session, leave.id)):
                raise AppException("原请假已有待审批续假", 409)
            if extension.status_code not in {"draft", "rejected", "cancelled"}:
                raise AppException("续假已提交，请勿重复发起", 409)
            extension.wf_instance_id = ctx.instance_id
        elif extension.wf_instance_id != ctx.instance_id:
            raise AppException("续假审批实例已变化", 409)
        extension.status_code = {
            "started": "submitted", "task_completed": "submitted", "completed": "approved",
            "rejected": "rejected", "cancelled": "cancelled",
        }[event]
        touch(extension, actor_id)
        await repository.add(ctx.session, extension)
        if event == "completed":
            # 先同步已批准的有效时段，所有原来按原单取数的考勤/查寝继续使用同一张单。
            from .service import leave_days_of
            from app.modules.education.attendance_repository import sync_leave_records
            leave.to_at = extension.to_at
            leave.leave_days = leave_days_of(leave.from_at, leave.to_at)
            touch(leave, actor_id)
            await repository.add(ctx.session, leave)
            from .return_service import reset_cycle
            await reset_cycle(ctx.session, leave, actor_id)
            await sync_leave_records(ctx.session, leave, actor_id)
    return handle


async def avatar(session, business_id):
    from .integration import _avatar
    extension = await repository.get_extension(session, business_id)
    return await _avatar(session, extension.leave_id) if extension else None


register_business_hooks(BUSINESS_TYPE, {event: hook(event) for event in (
    "started", "task_completed", "completed", "rejected", "cancelled",
)})
register_business_adapter(WorkflowBusinessAdapter(
    business_type_code=BUSINESS_TYPE, label="学生续假", start_permission="student_leave:create",
    record_model=EduLeaveExtension, summary=summary, detail=detail, detail_access=access, avatar=avatar,
    business_owners={"class_head_teacher": BusinessOwnerDef("class_head_teacher", "班主任", head_teachers)},
))
