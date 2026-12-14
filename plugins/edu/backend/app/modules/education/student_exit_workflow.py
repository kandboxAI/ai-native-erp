"""学生离校仅对接审批结果；节点、负责人和顺序由租户流程定义决定。"""
from app.modules.workflow.integration.registry import (
    WorkflowBusinessAdapter, register_business_adapter, register_business_hooks,
)
from . import student_archive_repository as repository
from .student_archive_models import EduStudentExit

BUSINESS_TYPE = "student_exit"


async def detail(session, business_id):
    return await repository.exit_workflow_detail(session, business_id)


async def summary(session, business_id):
    data = await repository.exit_workflow_detail(session, business_id)
    fields = {item["label"]: item["value"] for item in data["fields"]}
    return f"{fields.get('学生', '')} · 学生离校 · {fields.get('离校类型', '')}"


async def variables(session, business_id):
    row = await repository.exit_record(session, business_id)
    return {"leaving_type": row.leaving_type} if row else {}


def make_hook(event):
    async def handler(ctx):
        await repository.exit_workflow_hook(ctx, event)
    return handler


register_business_adapter(WorkflowBusinessAdapter(
    business_type_code=BUSINESS_TYPE, label="学生离校", start_permission="student:update",
    record_model=EduStudentExit, detail=detail, summary=summary, variables=variables,
))
register_business_hooks(BUSINESS_TYPE, {
    event: make_hook(event) for event in ("started", "task_completed", "completed", "rejected", "cancelled")
})
