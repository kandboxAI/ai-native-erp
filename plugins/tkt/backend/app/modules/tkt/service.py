"""工单状态机、Core 待办事务和 AI 自动检查。"""

from typing import Any
from uuid import UUID

from sqlmodel import select

from app.auth.scope_filters import resolve_write_org_id
from app.auth.schemas import AuthenticatedUser
from app.core.exceptions import AppException
from app.framework.db.models import utc_now, uuid7
from app.framework.db.session import get_session_context
from app.modules.todo import repository as todo_repository
from app.modules.todo import service as todos
from app.modules.todo.automation_models import SysTodoAutomation, SysTodoAutomationEvidence, SysTodoAutomationRun
from app.modules.todo.automation_service import ensure_for_todo
from app.modules.user_profile.repository import repository as user_repository

from . import repository
from .models import TktTicket, TktTicketAssignment, TktTicketComment, TktTicketType
from .schemas import TicketAction, TicketAutomationCheck, TicketCommentCreate, TicketCreate, TicketListQuery, TicketTypeUpdate

BUILTIN_TYPES = [
    {"code": "repair", "name": "维修报修", "description": "设施、设备或场地维修类工单", "automation_policy_key": "auto_complete"},
    {"code": "service_request", "name": "服务请求", "description": "通用服务请求", "automation_policy_key": "human_required"},
    {"code": "inspection_rectification", "name": "巡检整改", "description": "巡检发现问题的整改工单", "automation_policy_key": "auto_complete"},
    {"code": "it_support", "name": "IT 支持", "description": "账号、网络和软件支持", "automation_policy_key": "human_required"},
    {"code": "administrative", "name": "行政事项", "description": "行政事务办理", "automation_policy_key": "human_required"},
]

STATUS_LABELS = {
    "draft": "草稿", "open": "待受理", "assigned": "已分派", "in_progress": "处理中",
    "pending_review": "待验收", "completed": "已完成", "closed": "已关闭",
    "rejected": "已退回", "cancelled": "已取消",
}
PRIORITY_LABELS = {"urgent": "紧急", "high": "高", "normal": "普通", "low": "低"}
TYPE_LABELS = {item["code"]: item["name"] for item in BUILTIN_TYPES}


def _ticket_dict(ticket, assignments=None, events=None, comments=None):
    return {
        "id": ticket.id, "ticket_no": ticket.ticket_no, "org_id": ticket.org_id,
        "ticket_type_code": ticket.ticket_type_code, "ticket_type_name": TYPE_LABELS.get(ticket.ticket_type_code, ticket.ticket_type_code),
        "title": ticket.title, "description": ticket.description, "priority_code": ticket.priority_code,
        "priority_name": PRIORITY_LABELS.get(ticket.priority_code, ticket.priority_code), "category_code": ticket.category_code,
        "source_code": ticket.source_code, "requester_user_id": ticket.requester_user_id,
        "requester_name": ticket.requester_name_snapshot, "requester_department_name": ticket.requester_department_name_snapshot,
        "source_plugin_key": ticket.source_plugin_key, "source_object_type_code": ticket.source_object_type_code,
        "source_object_id": ticket.source_object_id, "related_object_type_code": ticket.related_object_type_code,
        "related_object_id": ticket.related_object_id, "related_object_no_snapshot": ticket.related_object_no_snapshot,
        "related_object_name_snapshot": ticket.related_object_name_snapshot, "location_text": ticket.location_text,
        "contact_name": ticket.contact_name, "contact_phone": ticket.contact_phone, "status_code": ticket.status_code,
        "status_name": STATUS_LABELS.get(ticket.status_code, ticket.status_code), "current_owner_user_id": ticket.current_owner_user_id,
        "due_at": ticket.due_at, "started_at": ticket.started_at, "completed_at": ticket.completed_at,
        "closed_at": ticket.closed_at, "version_no": ticket.version_no, "created_at": ticket.created_at,
        "updated_at": ticket.updated_at, "assignments": assignments or [], "events": events or [],
        "comments": comments or [], "flex_form": ticket.flex_form,
    }


async def _resolve_users(session, org_id: UUID, ids: set[UUID]):
    rows = await repository.repository.users(session, ids, org_id, for_update=True)
    if len(rows) != len(ids):
        raise AppException("负责人、验收人或协作人必须是该组织内的有效员工", 409)
    return rows


async def _type_config(session, org_id: UUID, code: str):
    custom = await repository.repository.type_row(session, org_id, code)
    if custom:
        return {"code": custom.type_code, "name": custom.type_name, "automation_policy_key": custom.automation_policy_key, "field_schema": custom.field_schema}
    builtin = next((item for item in BUILTIN_TYPES if item["code"] == code), None)
    if builtin is None:
        raise AppException("工单类型不存在或已停用", 409)
    return {**builtin, "field_schema": {}}


async def _publish_todo(session, ticket, *, type_key: str, user_ids: set[UUID], user_id: UUID, policy_code: str, plan_json: dict[str, Any]):
    if not user_ids:
        raise AppException("工单没有可用的待办接收人", 409)
    todo = await todos.publish(
        session, todo_type_key=type_key, source_id=ticket.id, org_id=ticket.org_id,
        dedup_key=f"{type_key}:{ticket.id}:round:{ticket.version_no}", user_ids=user_ids,
        title=f"{('处理' if type_key.endswith('handling') else '验收')}工单 · {ticket.ticket_no}",
        summary=ticket.title, priority_code=ticket.priority_code, due_at=ticket.due_at,
        arrived_at=ticket.updated_at, created_by=user_id, updated_by=user_id,
    )
    await ensure_for_todo(session, todo, checker_key="tkt.ticket_completion", policy_code=policy_code,
                          plan_json=plan_json, created_by=user_id)
    return todo


async def list_tickets(query: TicketListQuery, user: AuthenticatedUser):
    async with get_session_context() as session:
        rows, total = await repository.repository.list(session, query, user)
        return {"items": [_ticket_dict(row) for row in rows], "total": total, "page": query.page, "page_size": query.page_size}


async def options(user: AuthenticatedUser):
    async with get_session_context() as session:
        org_id = user.org_id
        if org_id is None:
            raise AppException("当前账号未绑定组织", 403)
        custom = await repository.repository.type_rows(session, org_id)
        types = [{"code": item["code"], "name": item["name"], "description": item["description"]} for item in BUILTIN_TYPES]
        types.extend({"code": row.type_code, "name": row.type_name, "description": row.description or ""} for row in custom if row.type_code not in TYPE_LABELS)
        assignees = await user_repository.business_assignees(
            session, tenant_id=user.tenant_id, org_id=org_id, limit=100,
        )
        return {
            "statuses": [{"code": code, "name": name} for code, name in STATUS_LABELS.items()],
            "priorities": [{"code": code, "name": name} for code, name in PRIORITY_LABELS.items()],
            "types": types,
            "assignees": [
                {"id": account.id, "name": account.display_name, "department_name": department_name}
                for account, department_name in assignees
            ],
        }


async def detail(ticket_id: UUID, user: AuthenticatedUser):
    async with get_session_context() as session:
        ticket = repository.require_ticket(await repository.repository.get(session, ticket_id, user), "工单不存在或无权查看")
        assignments = await repository.repository.assignment_rows(session, ticket.id)
        events = await repository.repository.events(session, ticket.id)
        comments = await repository.repository.comments(session, ticket.id)
        return _ticket_dict(ticket,
            assignments=[{"id": row.id, "user_id": row.user_id, "role_code": row.role_code, "is_primary": row.is_primary, "assignment_round": row.assignment_round, "user_name": row.user_name_snapshot, "department_name": row.department_name_snapshot, "released_at": row.released_at} for row in assignments],
            events=[{"id": row.id, "event_type_code": row.event_type_code, "from_status_code": row.from_status_code, "to_status_code": row.to_status_code, "note": row.note, "event_source_code": row.event_source_code, "created_at": row.created_at, "actor_user_id": row.actor_user_id, "actor_name": row.actor_name_snapshot} for row in events],
            comments=[{"id": row.id, "content": row.content, "visibility_code": row.visibility_code, "created_at": row.created_at, "author_user_id": row.author_user_id, "author_name": row.author_name_snapshot} for row in comments],
        )


async def create(body: TicketCreate, user: AuthenticatedUser):
    async with get_session_context() as session:
        org_id = resolve_write_org_id(user, body.org_id, "ticket:create")
        requester_id = body.requester_user_id or user.user_id
        owner_id = body.owner_user_id
        reviewer_id = body.reviewer_user_id or requester_id
        user_ids = {requester_id, owner_id, reviewer_id, *body.collaborator_user_ids}
        users = await _resolve_users(session, org_id, user_ids)
        config = await _type_config(session, org_id, body.ticket_type_code)
        now = utc_now()
        ticket = TktTicket(
            org_id=org_id, ticket_no=f"TKT-{now:%Y%m%d}-{str(uuid7())[:8].upper()}", ticket_type_code=body.ticket_type_code,
            title=body.title, description=body.description, priority_code=body.priority_code, category_code=body.category_code,
            source_code=body.source_code, requester_user_id=requester_id, requester_name_snapshot=users[requester_id].display_name,
            source_plugin_key=body.source_plugin_key, source_object_type_code=body.source_object_type_code, source_object_id=body.source_object_id,
            related_object_type_code=body.related_object_type_code, related_object_id=body.related_object_id,
            related_object_no_snapshot=body.related_object_no_snapshot, related_object_name_snapshot=body.related_object_name_snapshot,
            location_text=body.location_text, contact_name=body.contact_name or users[requester_id].display_name, contact_phone=body.contact_phone,
            status_code="assigned", current_owner_user_id=owner_id, due_at=body.due_at, version_no=1,
            created_by=user.user_id, updated_by=user.user_id, flex_form=body.flex_form,
        )
        session.add(ticket)
        await session.flush()
        for member_id, role, primary in [(owner_id, "owner", True), (reviewer_id, "reviewer", True), *[(item, "collaborator", False) for item in body.collaborator_user_ids if item not in {owner_id, reviewer_id}]]:
            account = users[member_id]
            session.add(TktTicketAssignment(org_id=org_id, ticket_id=ticket.id, user_id=member_id, role_code=role, is_primary=primary, assignment_round=1, user_name_snapshot=account.display_name, created_by=user.user_id, updated_by=user.user_id))
        repository.repository.add_event(session, ticket, event_type_code="created", user_id=user.user_id, to_status="assigned", note="创建工单")
        repository.repository.add_event(session, ticket, event_type_code="assigned", user_id=user.user_id, to_status="assigned", note=f"负责人：{users[owner_id].display_name}")
        plan = {"ticket_id": str(ticket.id), "required_statuses": ["pending_review", "completed", "closed"], "evidence": ["ticket_status", "ticket_events"]}
        await _publish_todo(session, ticket, type_key="ticket.handling", user_ids={owner_id, *body.collaborator_user_ids}, user_id=user.user_id, policy_code=str(config.get("automation_policy_key", "human_required")), plan_json=plan)
        await _publish_todo(session, ticket, type_key="ticket.review", user_ids={reviewer_id}, user_id=user.user_id, policy_code="human_required", plan_json={**plan, "required_statuses": ["completed", "closed"]})
        return _ticket_dict(ticket)


async def _transition(session, ticket, action: str, note: str | None, user: AuthenticatedUser, *, source: str = "user"):
    old = ticket.status_code
    transitions = {"accept": {"assigned": "in_progress", "open": "in_progress"}, "start": {"assigned": "in_progress", "open": "in_progress"}, "submit": {"in_progress": "pending_review"}, "approve": {"pending_review": "completed"}, "reject": {"pending_review": "in_progress"}, "cancel": {"open": "cancelled", "assigned": "cancelled", "in_progress": "cancelled"}, "reopen": {"completed": "in_progress", "closed": "in_progress"}}
    new = transitions.get(action, {}).get(old)
    if new is None:
        raise AppException(f"当前状态“{STATUS_LABELS.get(old, old)}”不能执行“{action}”", 409)
    ticket.status_code = new
    ticket.version_no += 1
    ticket.updated_at = utc_now()
    ticket.updated_by = user.user_id
    if new == "in_progress" and ticket.started_at is None:
        ticket.started_at = utc_now()
    if new == "completed":
        ticket.completed_at = utc_now()
    if new == "cancelled":
        ticket.cancelled_at = utc_now()
        ticket.cancelled_by = user.user_id
    if new == "closed":
        ticket.closed_at = utc_now()
    session.add(ticket)
    event_code = {"submit": "submitted", "approve": "reviewed", "reject": "reopened", "cancel": "cancelled", "reopen": "reopened"}.get(action, action)
    repository.repository.add_event(session, ticket, event_type_code=event_code, user_id=user.user_id, from_status=old, to_status=new, note=note, source=source)
    if new == "pending_review":
        pending = await todo_repository.pending_for_type(session, "ticket.handling")
        todo = pending.get(ticket.id, (None, {}))[0]
        if todo:
            await todos.finish(session, todo, status_code="completed", user_id=user.user_id, completion_source_code="business_event")
    if new in {"completed", "cancelled"}:
        pending = await todo_repository.pending_for_type(session, "ticket.handling")
        todo = pending.get(ticket.id, (None, {}))[0]
        if todo:
            await todos.finish(session, todo, status_code="completed" if new == "completed" else "cancelled", user_id=user.user_id, completion_source_code="business_event")
        if new == "completed":
            pending = await todo_repository.pending_for_type(session, "ticket.review")
            todo = pending.get(ticket.id, (None, {}))[0]
            if todo:
                await todos.finish(session, todo, status_code="completed", user_id=user.user_id, completion_source_code="business_event")
    return ticket


async def action(ticket_id: UUID, body: TicketAction, user: AuthenticatedUser):
    async with get_session_context() as session:
        ticket = repository.require_ticket(await repository.repository.get(session, ticket_id, user, for_update=True))
        roles = {"reviewer"} if body.action in {"approve", "reject"} else {"owner", "collaborator"}
        permission = "ticket:review" if body.action in {"approve", "reject"} else "ticket:handle"
        if permission not in user.permissions and not await repository.repository.has_assignment(session, ticket.id, user.user_id, roles):
            raise AppException("当前账号不是该工单的办理人", 403)
        if body.version_no is not None and body.version_no != ticket.version_no:
            raise AppException("工单已被其他人员更新，请刷新后重试", 409)
        ticket = await _transition(session, ticket, body.action, body.note, user)
        return _ticket_dict(ticket)


async def add_comment(ticket_id: UUID, body: TicketCommentCreate, user: AuthenticatedUser):
    async with get_session_context() as session:
        ticket = repository.require_ticket(await repository.repository.get(session, ticket_id, user, for_update=True))
        row = TktTicketComment(org_id=ticket.org_id, ticket_id=ticket.id, author_user_id=user.user_id, author_name_snapshot=(user.display_name or "当前用户"), visibility_code=body.visibility_code, content=body.content, created_by=user.user_id)
        session.add(row)
        await session.flush()
        return {"id": row.id, "ticket_id": row.ticket_id, "content": row.content, "author_name": row.author_name_snapshot, "created_at": row.created_at}


async def execute_todo(todo_id: UUID, action_key: str, user: AuthenticatedUser, note: str | None = None):
    async with get_session_context() as session:
        pair = await todo_repository.assigned(session, todo_id, user.user_id, lock=True)
        if pair is None:
            raise AppException("待办不存在或当前账号无权办理", 409)
        todo, _ = pair
        ticket = repository.require_ticket(await repository.repository.get(session, todo.source_id, user, for_update=True))
        mapping = {"accept": "accept", "start": "start", "complete": "submit", "submit": "submit", "approve": "approve", "reject": "reject"}
        action_code = mapping.get(action_key)
        if action_code is None:
            raise AppException("当前待办操作不可用", 409)
        return _ticket_dict(await _transition(session, ticket, action_code, note, user))


async def run_auto_check(ticket_id: UUID, body: TicketAutomationCheck, user: AuthenticatedUser):
    async with get_session_context() as session:
        ticket = repository.require_ticket(await repository.repository.get(session, ticket_id, user, for_update=True))
        type_key = body.todo_type_key or ("ticket.review" if ticket.status_code == "pending_review" else "ticket.handling")
        pending = await todo_repository.pending_for_type(session, type_key)
        todo = pending.get(ticket.id, (None, {}))[0]
        if todo is None:
            raise AppException("当前工单没有可检查的待办", 409)
        automation = (await session.exec(select(SysTodoAutomation).where(SysTodoAutomation.todo_id == todo.id).with_for_update())).first()
        if automation is None:
            automation = await ensure_for_todo(session, todo, checker_key="tkt.ticket_completion", policy_code="human_required", plan_json={"ticket_id": str(ticket.id)}, created_by=user.user_id)
        run = SysTodoAutomationRun(org_id=ticket.org_id, automation_id=automation.id, trigger_code=body.trigger_code, status_code="running", created_by=user.user_id)
        session.add(run)
        await session.flush()
        complete = ticket.status_code in ({"pending_review", "completed", "closed"} if type_key == "ticket.handling" else {"completed", "closed"})
        run.status_code = "passed" if complete else "inconclusive"
        run.decision_code = "complete" if complete else "needs_human"
        run.confidence = 0.98 if complete else 0.42
        run.model_key = "rules+tkt.ticket_completion"
        run.prompt_version = "tkt-ticket-completion-v1"
        run.finished_at = utc_now()
        run.result_summary = "已发现结构化业务完成证据" if complete else "工单仍处于处理中，证据不足以自动完成"
        evidence = SysTodoAutomationEvidence(org_id=ticket.org_id, run_id=run.id, evidence_type_code="ticket_status_and_events", source_plugin_key="tkt", source_type_code="tkt_ticket", source_id=ticket.id, content_snapshot=f"status={ticket.status_code}; version={ticket.version_no}", evidence_hash=str(ticket.version_no), is_sufficient=complete, created_by=user.user_id)
        session.add(evidence)
        auto_completed = False
        if complete and automation.policy_code == "auto_complete":
            await todos.finish(session, todo, status_code="completed", user_id=None, completion_source_code="ai_check", completion_check_run_id=run.id)
            repository.repository.add_event(session, ticket, event_type_code="auto_verified", user_id=None, note="AI 自动检查确认待办完成", source="ai_check", payload={"todo_id": str(todo.id), "run_id": str(run.id)})
            auto_completed = True
        return {"ticket_id": ticket.id, "todo_id": todo.id, "run_id": run.id, "status_code": run.status_code, "decision_code": run.decision_code, "confidence": run.confidence, "auto_completed": auto_completed, "summary": run.result_summary}


async def list_types(user: AuthenticatedUser):
    async with get_session_context() as session:
        org_id = resolve_write_org_id(user, user.org_id, "ticket:type:manage")
        custom = await repository.repository.type_rows(session, org_id)
        result = [{**item, "source": "builtin"} for item in BUILTIN_TYPES]
        result.extend({"code": row.type_code, "name": row.type_name, "description": row.description or "", "automation_policy_key": row.automation_policy_key, "source": "tenant"} for row in custom if row.type_code not in TYPE_LABELS)
        return result


async def save_type(body: TicketTypeUpdate, user: AuthenticatedUser):
    async with get_session_context() as session:
        org_id = resolve_write_org_id(user, user.org_id, "ticket:type:manage")
        row = await repository.repository.type_row(session, org_id, body.type_code)
        if row is None:
            row = TktTicketType(org_id=org_id, type_code=body.type_code, type_name=body.type_name, created_by=user.user_id, updated_by=user.user_id)
        row.type_name, row.description, row.automation_policy_key, row.field_schema, row.updated_by = body.type_name, body.description, body.automation_policy_key, body.field_schema, user.user_id
        session.add(row)
        await session.flush()
        return {"code": row.type_code, "name": row.type_name, "description": row.description or "", "automation_policy_key": row.automation_policy_key, "source": "tenant"}
