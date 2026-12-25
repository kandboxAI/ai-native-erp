"""项目团队是员工授权入口，保留既有独立协作账号。"""
from typing import Literal
from uuid import UUID
from pydantic import BaseModel, Field

from app.core.exceptions import AppException
from app.framework.db.models import utc_now
from app.framework.db.session import get_session_context
from app.framework.harness_context import is_model_request
from app.modules.knowledge.service import AUTHORIZATION

from . import project_team_repository as repo
from .project_access_service import require_project
from .project_task_repository import manages_projects
from .repository import project_member_map

Role = Literal["owner", "member", "reader", "none"]


class Permissions(BaseModel):
    roles: dict[UUID, Role] = Field(default_factory=dict)
    remove_accounts: list[UUID] = Field(default_factory=list)


def can_edit(user, project, grants):
    actor = grants.get(user.user_id)
    return (not is_model_request() and project.org_id == user.org_id and project.status_code == "active"
            and "knowledge" in user.enabled_plugin_keys and bool(actor and actor.role_key == "owner"))


def account_options(user, links):
    return {"accounts": list(links), "own_employee_id": next(
        (employee for employee, account in links.items() if account == user.user_id), None)}


async def options(scope, project_id):
    from .project_collaboration import project_base
    from .scoped_service import project_finance_org_ids, project_payload
    user = scope.user
    if is_model_request():
        raise AppException("请在项目设置中查看成员权限", 403)
    async with get_session_context() as db:
        full = manages_projects(user)
        if not project_id:
            if not user.org_id or not full or AUTHORIZATION not in user.permissions:
                return {}
            links = await repo.accounts(db, user.org_id)
            return account_options(user, links)
        project = await require_project(db, scope, project_id, manage=True)
        roster = (await project_member_map(db, [project.id]))[str(project.id)]
        result = {"manager_employee_id": project.manager_employee_id, **roster}
        if full:
            fields = project.model_dump(include={"id", "org_id", "project_no", "project_name", "manager_employee_id",
                "status_code", "phase_name", "priority_code", "goal", "description", "customer_name", "flex_form",
                "planned_start_date", "planned_end_date", "actual_start_date", "actual_end_date", "pipeline_amount"})
            result["project"] = project_payload(fields, project.org_id in await project_finance_org_ids(scope))
        if project.org_id != user.org_id:
            return result
        team = await repo.team(db, project)
        grants = await repo.members(db, project)
        base = await project_base(db, project)
        editable = can_edit(user, project, grants) and bool(base)
        links = await repo.accounts(db, project.org_id, None if full else team.keys())
        ids = {links[key] for key in team if key in links}
        names = await repo.names(db, project.org_id, grants.keys() - ids) if editable else {}
        return {**result, "can_edit": editable, "linked": bool(base), **account_options(user, links),
                "roles": {str(key): row.knowledge_role_key or
                          (grants[links[key]].role_key if links.get(key) in grants else "none")
                          for key, row in team.items()},
                "extra": [{"id": uid, "name": name, "role_key": grants[uid].role_key}
                          for uid, name in names.items()]}


async def snapshot(db, project):
    return (await repo.team(db, project), await repo.members(db, project), project.manager_employee_id)


async def sync(db, project, user, changes=None, *, before=None, initializing=False):
    await db.flush()
    previous, grants, old_manager = before or ({}, {}, None)
    team = await repo.team(db, project)
    roles = changes.roles if changes else {}
    remove = set(changes.remove_accounts) if changes else set()
    if not roles.keys() <= team.keys():
        raise AppException("团队已变化，请刷新后重新设置权限", 409)
    if is_model_request():
        raise AppException("请在项目设置中人工调整项目授权", 403)
    if initializing and (project.org_id != user.org_id or AUTHORIZATION not in user.permissions):
        raise AppException("无权初始化项目知识权限", 403)
    editable = initializing or can_edit(user, project, grants)
    if (roles or remove) and not editable:
        raise AppException("仅当前项目知识管理员可以调整知识权限", 403)
    account_ids = await repo.accounts(db, project.org_id, team.keys() | previous.keys())
    extra = await repo.extras(db, project)
    linked = set(account_ids.values())
    if not remove <= extra.keys() - linked:
        raise AppException("协作账号已变化，请刷新后重试", 409)
    # 被移除的员工不能通过旧的项目授权继续访问。
    remove.update(account_ids[key] for key in previous.keys() - team.keys() if key in account_ids)
    now = utc_now()
    manager = project.manager_employee_id
    if not editable and manager != old_manager and grants:
        raise AppException("请由项目知识管理员办理负责人交接", 403)
    for key, row in team.items():
        account = account_ids.get(key)
        old = grants.get(account)
        role = roles.get(key)
        if editable:
            if key == manager and (initializing or manager != old_manager):
                role = "owner"
            elif key == old_manager and manager != old_manager and old and old.role_key == "owner":
                role = "member"
            elif role is None and (initializing or key not in previous):
                role = old.role_key if old else "member"
            if initializing and account == user.user_id and manager not in account_ids:
                role = "owner"
        if role is not None:
            if account:
                remove.add(account)
            row.knowledge_role_key = role
            row.updated_at, row.updated_by = now, user.user_id
    for uid in remove & extra.keys():
        row = extra[uid]
        row.deleted_at = row.updated_at = now
        row.deleted_by = row.updated_by = user.user_id
    await db.flush()
    if (initializing or any(g.role_key == "owner" for g in grants.values())) and not any(
            g.role_key == "owner" for g in (await repo.members(db, project)).values()):
        raise AppException("请至少保留一名已绑定有效账号的知识管理员", 409)


async def update(scope, project_id, body):
    from .project_collaboration import project_base
    async with get_session_context() as db:
        project = await require_project(db, scope, project_id, manage=True, lock=True)
        before = await snapshot(db, project)
        if not can_edit(scope.user, project, before[1]) or not await project_base(db, project):
            raise AppException("无权调整当前项目的知识权限", 403)
        await sync(db, project, scope.user, body, before=before)
        await db.commit()
