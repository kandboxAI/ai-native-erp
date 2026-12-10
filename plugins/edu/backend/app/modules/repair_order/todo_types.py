"""设备报修接单、验收待办；不添加新的审批状态。"""
from functools import partial

from app.core.exceptions import AppException
from app.modules.todo import lifecycle_service as lifecycle
from app.modules.todo.registry import TodoType
from app.modules.todo.targets import authorized_web_target
from . import todo_repository as repository
from .models import LogRepairOrder


async def sources(type_key, session, user):
    if not await lifecycle.tables_available(session, LogRepairOrder.__tablename__):
        return lifecycle.empty_sources()
    return repository.source_ids(type_key, user)


async def present(type_key, session, todo, user):
    if not await lifecycle.tables_available(session, LogRepairOrder.__tablename__):
        return None
    row = await repository.visible(session, type_key, user, todo.source_id, todo.org_id)
    if row is None:
        return None
    summary = f"设备：{row.device_name}；工单：{row.order_no}；请{'受理或驳回报修' if type_key == repository.HANDLING else '检查维修结果并验收，不通过可退回维修'}。"
    mode = "&mode=handle" if type_key == repository.HANDLING else ""
    web = await authorized_web_target(session, user, type_key, row.id)
    targets = {"miniapp": f"/pages/repair-detail/index?id={row.id}{mode}"}
    if web:
        targets["web"] = web
    return {"summary": summary, "priority_summary": f"工单：{row.order_no}；待接单或验收。",
            "open_miniapp_directly": True,
            "web_unavailable_reason": "" if web else "当前账号未获授权的管理端业务入口，请联系管理员核对菜单及权限，或从小程序办理。",
            "targets": targets}


async def execute(*_):
    raise AppException("请进入设备报修详情办理", 409)


TODO_TYPES = [TodoType(key, label, partial(present, key), execute, partial(sources, key)) for key, label in (
    (repository.HANDLING, "设备报修待接单"), (repository.ACCEPTANCE, "设备报修待验收"),
)]


async def sync_todos(session, row, user=None):
    await session.flush()
    for type_key, label, active in (
        (repository.HANDLING, "设备报修待接单", row.status_code == "pending"),
        (repository.ACCEPTANCE, "设备报修待验收", row.status_code == "pending_acceptance"),
    ):
        recipients = set()
        if active:
            ids = {row.reporter_user_id} if type_key == repository.ACCEPTANCE else None
            for id, candidate in (await lifecycle.recipient_contexts(session, ids)).items():
                if await repository.visible(session, type_key, candidate, row.id, row.org_id):
                    recipients.add(id)
        cancelled = row.status_code in {"cancelled", "scrapped"} or (
            type_key == repository.ACCEPTANCE and row.status_code == "rejected")
        await lifecycle.sync_source(session, type_key=type_key, row=row, active=active, user_ids=recipients,
            title=f"{label} · {row.order_no}", summary="请进入设备报修详情办理。",
            completion_status="cancelled" if cancelled else "completed",
            actor_id=user.user_id if user else None,
            arrived_at=row.submitted_for_acceptance_at if type_key == repository.ACCEPTANCE else row.created_at)
