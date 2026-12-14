"""独立学校日期安排接入统一审批，底座不导入教育。"""
from functools import partial
from app.modules.workflow.integration.registry import WorkflowBusinessAdapter,register_business_adapter,register_business_hooks
from .schedule_calendar_adjustment_service import BUSINESS_TYPE,WRITE,workflow_event
from .schedule_calendar_adjustment_models import EduScheduleCalendarAdjustment
from .schedule_calendar_adjustment_repository import repository
register_business_hooks(BUSINESS_TYPE,{event:partial(workflow_event,event=event)
    for event in ('started','completed','rejected','cancelled')})
register_business_adapter(WorkflowBusinessAdapter(business_type_code=BUSINESS_TYPE,label='学期停课与调休审批',
    start_permission=WRITE,record_model=EduScheduleCalendarAdjustment,notifies_result=False,detail=repository.detail))
