"""整版课表发布对接公共独立审批。"""
from functools import partial
from app.modules.workflow.integration.registry import (WorkflowBusinessAdapter,
    register_business_adapter, register_business_hooks)
from .schedule_release_service import BUSINESS_TYPE, WRITE, workflow_event
from .schedule_lifecycle_models import EduScheduleRelease
from .schedule_release_repository import repository
register_business_hooks(BUSINESS_TYPE,{event:partial(workflow_event,event=event)
    for event in ('started','completed','rejected','cancelled')})
register_business_adapter(WorkflowBusinessAdapter(business_type_code=BUSINESS_TYPE,
    label='课表发布审批',start_permission=WRITE,record_model=EduScheduleRelease,
    notifies_result=False,detail=repository.release_detail))
