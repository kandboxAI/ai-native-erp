"""统一离校入口，编排审批、最终办结和退宿。"""
from uuid import UUID
from app.core.exceptions import AppException
from app.framework.db.session import get_session_context
from app.modules.workflow.runtime.service import workflow_runtime_service
from . import student_archive_repository as repository
from .dormitory_service import dormitory_service

BUSINESS_TYPE = "student_exit"


def require(user, permission):
    if permission not in user.permissions:
        raise AppException(f"缺少权限：{permission}", status_code=403)


class StudentExitService:
    async def start_in_session(self, session, *, user, payload=None, approved_change=None):
        if user is None:
            raise AppException("离校流程缺少有效操作人", status_code=403)
        if approved_change is not None:
            result = await repository.apply_exit_from_change(session, approved_change, user)
        else:
            require(user, "student:update")
            result = await repository.apply_exit(session, payload, user)
        await workflow_runtime_service.start(
            business_type_code=BUSINESS_TYPE, business_id=UUID(result["id"]),
            org_id=UUID(str(result["org_id"])), current_user=user, session=session,
            variables={"leaving_type": result["leaving_type"]},
            starter_choices=getattr(payload, "starter_choices", None), start_comment="提交学生离校审批",
        )
        return result

    async def apply(self, payload, user):
        require(user, "student:update")
        async with get_session_context() as session, session.begin():
            return await self.start_in_session(session, user=user, payload=payload)

    async def prepare(self, exit_id, user, starter_choices=None):
        """为历史办理中单据发起审批；不补造科室结果或实际业务核查单。"""
        require(user, "student:update")
        async with get_session_context() as session, session.begin():
            row = await repository.exit_for_prepare(session, exit_id, user)
            approval = await repository.exit_approval(session, row)
            if approval is None:
                await workflow_runtime_service.start(
                    business_type_code=BUSINESS_TYPE, business_id=row.id, org_id=row.org_id,
                    variables={"leaving_type": row.leaving_type}, starter_choices=starter_choices,
                    current_user=user, session=session, start_comment="历史离校单接入审批",
                )
            return {"id": str(row.id)}

    async def update(self, exit_id, payload, user):
        require(user, "student:update")
        async with get_session_context() as session, session.begin():
            return await repository.update_exit(session, exit_id, payload, user)

    async def process(self, exit_id, event, user, department=None, note=None, approved=True, is_refund_required=None):
        if event not in {"cancel", "complete"}:
            raise AppException("请在统一审批待办中办理学生离校审批", status_code=409)
        require(user, "student:update" if event == "cancel" else "student:exit:complete")
        async with get_session_context() as session, session.begin():
            result = await repository.process_exit(session, exit_id, event, user)
            if event == "cancel":
                await workflow_runtime_service.cancel_by_business(
                    business_type_code=BUSINESS_TYPE, business_id=exit_id,
                    current_user=user, session=session,
                )
            else:
                await dormitory_service.checkout_on_exit(
                    session, UUID(result["student_id"]), UUID(result["org_id"]), user,
                )
            return result


student_exit_service = StudentExitService()
