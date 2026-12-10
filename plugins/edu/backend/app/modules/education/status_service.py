from uuid import UUID
from app.core.exceptions import AppException
from app.framework.db.session import get_session_context
from app.modules.workflow.runtime.service import workflow_runtime_service
from app.modules.workflow.task.service import workflow_task_service
from app.modules.workflow.integration.registry import BusinessOwnerDef, WorkflowBusinessAdapter, register_business_adapter, register_business_hooks
from app.modules.workflow.runtime.assignee_resolver import list_user_ids_with_role
from .models import EduRegistrationChange
from . import status_repository as repository

BUSINESS_TYPE = "registration_change"

STATUS_APPROVAL_ROLES = {
    "student_affairs": "学生科",
    "academic_office": "教务科",
    "finance": "财务科",
    "principal": "校长",
}


async def status_head_teachers(session, business_id):
    from app.modules.student_leave.repository import repository as leaves

    change = await session.get(EduRegistrationChange, business_id)
    class_id = await repository.approval_class_id(session, change) if change else None
    return await leaves.head_teacher_user_ids(session, class_id) if class_id else []


def role_owner(role_no):
    async def resolve(session, business_id):
        change = await session.get(EduRegistrationChange, business_id)
        return await list_user_ids_with_role(session, role_no=role_no, org_id=change.org_id) if change else []
    return resolve


async def detail_adapter(session, business_id):
    row = await repository.get(session, business_id)
    if row is None:
        return {"fields": [], "tables": []}
    data = await repository.item(session, row)
    labels = {"student_name": "学生", "student_no": "学号", "change_type": "类型", "effective_date": "生效日期", "end_date": "结束日期", "reason": "事由", "guardian_name": "监护人", "guardian_mobile": "监护人电话", "transfer_school": "拟转入学校"}
    return {"fields": [{"label": label, "value": data.get(key) or ""} for key, label in labels.items()], "tables": []}


async def summary_adapter(session, business_id):
    row = await repository.get(session, business_id)
    if row is None:
        return None
    data = await repository.item(session, row)
    return f"{data['student_name']} · {data['change_type']}"


def make_hook(event):
    async def handler(ctx):
        change = await repository.hook(ctx.session, ctx, event)
        if event == "completed" and change.change_type_code in {"withdraw", "transfer_out"}:
            from .student_exit_service import student_exit_service
            await student_exit_service.start_in_session(ctx.session, user=ctx.current_user, approved_change=change)
    return handler


register_business_adapter(WorkflowBusinessAdapter(
    business_type_code=BUSINESS_TYPE, label="学籍变更", start_permission="registration_change:create",
    record_model=EduRegistrationChange, detail=detail_adapter, summary=summary_adapter,
    business_owners={
        "class_head_teacher": BusinessOwnerDef("class_head_teacher", "学生所在行政班班主任", status_head_teachers),
        **{key: BusinessOwnerDef(key, f"{label}角色", role_owner(key)) for key, label in STATUS_APPROVAL_ROLES.items()},
    },
))
register_business_hooks(BUSINESS_TYPE, {event: make_hook(event) for event in ("started", "task_completed", "completed", "rejected", "cancelled")})


class StatusService:
    async def guardians(self, user, student_id):
        if "registration_change:list" not in user.permissions:
            raise AppException("缺少权限：registration_change:list", status_code=403)
        async with get_session_context() as session:
            stu = await repository.student(session, student_id, user, "registration_change:list", lock=False)
            return await repository.guardian_options(session, stu)

    async def validate_guardian(self, session, stu, payload):
        guardians = await repository.guardian_options(session, stu)
        selected = next((item for item in guardians if item["full_name"] == payload.guardian_name and
                         item["mobile"] and item["mobile"] == payload.guardian_mobile), None)
        if selected is None:
            raise AppException("请选择该学生当前绑定的监护人；如未绑定或联系电话缺失，请先在监护人页面维护", status_code=400)

    async def students(self, user, keyword):
        from .student_options_repository import student_options
        if "registration_change:list" not in user.permissions:
            raise AppException("缺少权限：registration_change:list", status_code=403)
        async with get_session_context() as session:
            return await student_options(session, user, "registration_change:list", keyword)

    async def list(self, user, **params):
        if "registration_change:list" not in user.permissions:
            raise AppException("缺少权限：registration_change:list", status_code=403)
        async with get_session_context() as session:
            return await repository.list_rows(session, user, **params)

    async def detail(self, application_id, user, permission="registration_change:detail"):
        if permission not in user.permissions:
            raise AppException(f"缺少权限：{permission}", status_code=403)
        async with get_session_context() as session:
            row = await repository.get(session, application_id, user, permission)
            if row is None or not row.flex_form.get("application"):
                raise AppException("申请不存在或无权查看", status_code=404)
            data = await repository.item(session, row, user)
        try:
            timeline = await workflow_task_service.timeline_for_business(BUSINESS_TYPE, application_id, user)
            data["timeline"] = timeline.model_dump(mode="json")
        except AppException as error:
            if error.status_code not in {403, 404}:
                raise
            data["timeline"] = None
        return data

    async def create(self, payload, user):
        if "registration_change:create" not in user.permissions:
            raise AppException("缺少权限：registration_change:create", status_code=403)
        async with get_session_context() as session:
            stu = await repository.student(session, payload.student_id, user, "registration_change:create")
            reg = await repository.active_registration(session, stu)
            await repository.validate_target(session, stu, reg, payload)
            await self.validate_guardian(session, stu, payload)
            data = payload.model_dump(mode="json", exclude={"student_id", "change_type_code", "effective_date", "reason", "starter_choices"})
            row = await repository.add(session, EduRegistrationChange(org_id=stu.org_id, registration_id=reg.id, change_type_code=payload.change_type_code, effective_date=payload.effective_date, reason=payload.reason, status_code="draft", flex_form={**data, "application": True, "execution_status": "pending"}, created_by=user.user_id, updated_by=user.user_id))
            await workflow_runtime_service.start(business_type_code=BUSINESS_TYPE, business_id=row.id, org_id=stu.org_id, variables={"change_type_code": row.change_type_code}, starter_choices=payload.starter_choices, current_user=user, session=session, start_comment="提交学籍变更")
            await session.commit()
            application_id = row.id
        return await self.detail(application_id, user, "registration_change:create")

    async def cancel(self, application_id, user):
        if "registration_change:cancel" not in user.permissions:
            raise AppException("缺少权限：registration_change:cancel", status_code=403)
        async with get_session_context() as session:
            row = await repository.get(session, application_id, user, "registration_change:cancel")
            if row is None or row.created_by != user.user_id:
                raise AppException("只有申请人可以撤回申请", status_code=403)
            if row.status_code != "submitted":
                raise AppException("只有待审批的申请可以撤回", status_code=409)
            await workflow_runtime_service.cancel_by_business(business_type_code=BUSINESS_TYPE, business_id=row.id, current_user=user, session=session)
            await session.commit()
        return await self.detail(application_id, user, "registration_change:cancel")

    async def update(self, application_id, payload, user):
        if "registration_change:update" not in user.permissions:
            raise AppException("缺少权限：registration_change:update", status_code=403)
        async with get_session_context() as session:
            stu = await repository.student(session, payload.student_id, user, "registration_change:update")
            row = await repository.get(session, application_id, user, "registration_change:update", lock=True)
            reg = await repository.active_registration(session, stu)
            if row is None or row.created_by != user.user_id or row.status_code != "rejected" or row.registration_id != reg.id:
                raise AppException("仅原申请人可以修改被驳回的申请，不能更换学生", status_code=409)
            await repository.validate_target(session, stu, reg, payload, row.id)
            await self.validate_guardian(session, stu, payload)
            await repository.update(session, row, payload, user.user_id)
            await session.commit()
        return await self.detail(application_id, user, "registration_change:update")

    async def execute(self, application_id, user):
        if "registration_change:execute" not in user.permissions:
            raise AppException("缺少权限：registration_change:execute", status_code=403)
        async with get_session_context() as session:
            row = await repository.get(session, application_id, user, "registration_change:execute")
            if row is None or row.status_code != "approved" or row.change_type_code not in {"suspend", "resume"}:
                raise AppException("只有已批准的休学、复学申请可以办理", status_code=409)
            info = await repository.item(session, row)
            stu = await repository.student(session, UUID(info["student_id"]), user, "registration_change:execute")
            row = await repository.get(session, application_id, user, "registration_change:execute", lock=True)
            reg = await repository.active_registration(session, stu)
            await repository.execute(session, row, reg, stu, user.user_id, user)
            await session.commit()
        return await self.detail(application_id, user, "registration_change:execute")


service = StatusService()
