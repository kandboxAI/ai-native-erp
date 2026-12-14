"""校外请假的家长线上确认与班主任线下凭证。"""

from dataclasses import replace

from app.auth.scope_filters import accessible_org_ids, has_all_organization_access
from app.framework.datetime_local import format_display_datetime
from app.modules.file.service import PHOTO_MAX_BYTES, file_item, register_file_access, register_file_scene, service as files
from app.modules.workflow.integration.registry import WorkflowApprovalEvidence, WorkflowTaskDecision
from app.modules.workflow.runtime.repository import runtime_repository

from app.modules.education.family_notice import guardian_user_ids
from app.modules.education.workflow_defaults import GUARDIAN_CONSENT_NODE, OUTING_HEAD_APPROVAL_NODE, STUDENT_LEAVE_APPROVE_PERMISSION

from .models import EduLeaveRequest
from .repository import repository


EVIDENCE = WorkflowApprovalEvidence(
    scene_code="student_leave_guardian_consent",
    business_type_code=EduLeaveRequest.__tablename__,
    title="家长同意凭证",
    confirmation="我已核实家长同意本次请假及外出时段，并同意本次请假",
    approval_comment="家长线下同意，由班主任提交凭证",
    max_count=3,
    submit_label="提交凭证并同意",
    skip_next_node_id=OUTING_HEAD_APPROVAL_NODE,
)


def _has_org_access(user, org_id, permission):
    return has_all_organization_access(user, permission) or org_id in accessible_org_ids(user)


async def _is_head_teacher(session, leave, user):
    return user.user_id in await repository.head_teacher_user_ids(session, leave.class_id)


async def confirmation_candidates(session, business_id):
    leave = await session.get(EduLeaveRequest, business_id)
    if leave is None:
        return []
    parents = await guardian_user_ids(session, [leave.student_id])
    teachers = await repository.head_teacher_user_ids(session, leave.class_id)
    return list(dict.fromkeys([*parents, *teachers]))


async def confirmation_decision(session, instance, user):
    leave = await session.get(EduLeaveRequest, instance.business_id)
    if (leave is None or leave.wf_instance_id != instance.id or leave.status_code != "submitted"
            or leave.org_id != instance.org_id or leave.leave_scope_code not in {None, "off_campus"}
            or not _has_org_access(user, leave.org_id, "workflow_task:complete")):
        return WorkflowTaskDecision(can_approve=False, can_reject=False)
    if user.user_id in await guardian_user_ids(session, [leave.student_id]):
        return WorkflowTaskDecision()
    if await _is_head_teacher(session, leave, user):
        period = f"{format_display_datetime(leave.from_at)} 至 {format_display_datetime(leave.to_at)}"
        evidence = replace(EVIDENCE, approval_comment=f"{EVIDENCE.approval_comment}（外出时段 {period}）")
        return WorkflowTaskDecision(can_reject=False, evidence=evidence)
    return WorkflowTaskDecision(can_approve=False, can_reject=False)


async def confirmation_task_id(session, leave, user):
    if (leave.status_code != "submitted" or leave.wf_instance_id is None
            or not {"workflow_task:complete", "workflow_task:detail"}.issubset(user.permissions)):
        return None
    for task in await runtime_repository.pending_tasks(session, leave.wf_instance_id):
        if (task.task_key.rsplit("__", 1)[-1] == GUARDIAN_CONSENT_NODE
                and user.user_id in await runtime_repository.candidates(session, task.id)):
            return task.id
    return None


async def _can_read_evidence(session, user, leave_id):
    leave = await session.get(EduLeaveRequest, leave_id)
    if leave is None:
        return False
    if (STUDENT_LEAVE_APPROVE_PERMISSION in user.permissions
            and _has_org_access(user, leave.org_id, STUDENT_LEAVE_APPROVE_PERMISSION)):
        return True
    return (_has_org_access(user, leave.org_id, "student_leave:detail")
            and await _is_head_teacher(session, leave, user))


async def evidence_items(session, leave_id, instance_id, user):
    if instance_id is None or not await _can_read_evidence(session, user, leave_id):
        return []
    rows = await files.list_for_business(session, EVIDENCE.business_type_code, [leave_id], scene_code=EVIDENCE.scene_code)
    return [file_item(row) for row in rows if row.business_sub_id == instance_id]


async def task_evidence_items(session, instance, user):
    return await evidence_items(session, instance.business_id, instance.id, user)


register_file_scene(EVIDENCE.scene_code, kinds={"image"}, max_bytes=PHOTO_MAX_BYTES, max_count=EVIDENCE.max_count)
register_file_access(EVIDENCE.business_type_code, _can_read_evidence)
