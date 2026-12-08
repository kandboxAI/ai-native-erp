"""向公共工作流注册真实课表/课次变更申请；底座不引用教育。"""
from app.modules.workflow.integration.registry import (
    WorkflowBusinessAdapter, register_business_adapter, register_business_hooks,
)
from .schedule_lifecycle_service import BUSINESS_TYPE, WRITE, apply_workflow_event
from .schedule_lifecycle_models import EduScheduleReviewRequest
from .schedule_lifecycle_repository import repository


async def _started(ctx):
    await apply_workflow_event(ctx, 'started')


async def _completed(ctx):
    await apply_workflow_event(ctx, 'completed')


async def _rejected(ctx):
    await apply_workflow_event(ctx, 'rejected')


async def _cancelled(ctx):
    await apply_workflow_event(ctx, 'cancelled')


register_business_hooks(BUSINESS_TYPE, {
    'started': _started, 'completed': _completed, 'rejected': _rejected, 'cancelled': _cancelled,
})
register_business_adapter(WorkflowBusinessAdapter(
    business_type_code=BUSINESS_TYPE, label='课表版本与课次变更审批',
    start_permission=WRITE, record_model=EduScheduleReviewRequest, notifies_result=False,
    detail=repository.workflow_detail,
))
