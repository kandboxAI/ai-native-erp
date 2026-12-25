"""项目知识库绑定与共享会话。团队权限由项目设置统一维护。"""
from uuid import UUID

from sqlalchemy import func
from sqlmodel import select

from app.core.exceptions import AppException
from app.framework.db.session import get_session_context
from app.framework.harness_context import is_model_request
from app.modules.knowledge import repository, service, collaboration_repository as chats
from app.modules.knowledge.collaboration_models import KbBaseChatModelCallLog as Call, KbBaseChatSession as Chat
from app.modules.knowledge.models import KbKnowledgeBase as Base

from .knowledge_bindings import OWNER_KEY
from .models import ProjectMember as Member
from .project_access_service import require_project
from .project_task_repository import manages_projects
from .project_team_repository import members, names as account_names


async def project_base(db, project):
    base = await repository.owner_base(db, OWNER_KEY, project.id)
    if base and base.org_id != project.org_id:
        raise AppException("项目与知识库组织不匹配", status_code=409)
    return base


async def annotate_projects(user, rows):
    if not rows or is_model_request():
        return rows
    async with get_session_context() as db:
        # 台账可见不代表可读资料，只向有库权限的成员展示库名。
        visible = chats.visible_bases(user).with_only_columns(Base.id)
        bindings = (await db.exec(select(Base.owner_entity_id, Base.org_id, Base.knowledge_base_name,
            Base.id.in_(visible)).where(Base.owner_key == OWNER_KEY, Base.deleted_at.is_(None),
            Base.owner_entity_id.in_([UUID(str(row["id"])) for row in rows])))).all()
    names = {(str(pid), str(org)): name if allowed else "已关联" for pid, org, name, allowed in bindings}
    for row in rows:
        row["knowledge_base_name"] = names.get((str(row["id"]), str(row["org_id"])))
    return rows


def binding_reason(user, project=None, current=None):
    if is_model_request() or "knowledge" not in user.enabled_plugin_keys:
        return "当前环境未启用知识库，请核对租户插件配置。"
    if not manages_projects(user):
        return "请由具备项目管理和知识库授权管理权限的人员关联知识库。"
    if service.AUTHORIZATION not in user.permissions:
        return "当前账号缺少知识库授权管理权限。"
    if not user.org_id or (project and project.org_id != user.org_id):
        return "请切换到项目所属组织后关联知识库。"
    if project and project.status_code != "active":
        return "仅进行中的项目可关联知识库。"
    if current and (user.user_id not in current or current[user.user_id].role_key != "owner"):
        return "仅项目知识管理员可修改知识库关联。"
    return None


def unbound_state(user, project, current):
    reason = binding_reason(user, project, current)
    return {"can_enable": not reason, "library_message": reason or
            "请在项目设置中开启「关联知识库」，选择已有库或留空新建专属库，然后保存。"}


async def library_message(db, project, user):
    if is_model_request() or "knowledge" not in user.enabled_plugin_keys:
        return binding_reason(user)
    if await project_base(db, project):
        return "项目已关联知识库，当前账号无法访问。请核对库的启用状态、成员授权和组织范围。"
    return "尚未关联项目知识库。" + unbound_state(user, project, await members(db, project))["library_message"]


async def base_options(scope, project_id):
    user = scope.user
    disabled = {"org_id": None, "bases": [], "knowledge_base_id": None}
    if reason := binding_reason(user):
        return {**disabled, "reason": reason}
    if not project_id:
        return {**disabled, "org_id": str(user.org_id)}
    async with get_session_context() as db:
        project = await require_project(db, scope, project_id)
        if reason := binding_reason(user, project, await members(db, project)):
            return {**disabled, "reason": reason}
        config = await service.owner_base_configuration(db, OWNER_KEY, project.id, project.org_id, user)
        return {"org_id": str(user.org_id), **config}


async def enable(db, project, user, base_id=None, *, create=True, review=None, reuse_by_name=True):
    """项目成员独立于库绑定，换库或解除绑定都不删除成员和历史资料。"""
    if is_model_request() or service.AUTHORIZATION not in user.permissions:
        raise AppException("关联知识库需要知识库授权管理权限，请在项目设置操作", status_code=403)
    if project.status_code != "active" or project.org_id != user.org_id:
        raise AppException("请在所属组织管理进行中的项目", status_code=403)
    current = await members(db, project)
    if current and (user.user_id not in current or current[user.user_id].role_key != "owner"):
        raise AppException("仅项目知识管理员可修改知识库关联", status_code=403)
    created_base = None
    if create and not base_id:
        if await project_base(db, project):
            raise AppException("项目已关联知识库，请刷新项目台账", status_code=409)
        created_base = await service.ensure_default_owner_base_in_session(
            db, OWNER_KEY, project.id, project.org_id, project.project_name, user,
            is_review_exempt=True if review is None else review, reuse_by_name=reuse_by_name)
    else:
        await service.set_owner_base_in_session(
            db, OWNER_KEY, project.id, project.org_id, base_id, user, is_review_exempt=review)
        if not base_id:
            return
    if not current:
        db.add(Member(org_id=project.org_id, project_id=project.id, user_id=user.user_id,
                      role_key="owner", created_by=user.user_id, updated_by=user.user_id))
    return created_base


async def overview(scope, project_id):
    user = scope.user
    async with get_session_context() as db:
        project = await require_project(db, scope, project_id)
        current = await members(db, project)
        active = project.status_code == "active" and project.org_id == user.org_id
        actor = current.get(user.user_id)
        base = await project_base(db, project)
        if not base:
            return {"enabled": False, **unbound_state(user, project, current)}
        if not actor:
            raise AppException("请联系项目负责人在项目设置中配置知识权限", status_code=403)
        if not await chats.base(db, user, base.id):
            raise AppException("请核对知识库连接、读取权限和组织范围", status_code=403)
        manage = active and actor.role_key == "owner" and not is_model_request()
        names = await account_names(db, project.org_id, current.keys())
        sessions = await chats.chats(db, user, base.id, None, non_empty=True)
        visible_sessions = sessions[:chats.PAGE_SIZE]
        session_creators = {}
        if not is_model_request():
            creator_ids = {row.created_by for row, _ in visible_sessions if row.created_by}
            missing_ids = creator_ids - set(names)
            session_creators = {**names, **(await repository.audit_user_names(db, missing_ids))}
        stats = (await db.execute(select(Call.created_by, Call.provider, Call.model, func.count(Call.id),
            func.sum(Call.input_tokens), func.sum(Call.output_tokens), func.sum(Call.cache_read_tokens),
            func.sum(Call.cache_write_tokens)).join(Chat, Chat.id == Call.session_id).where(
            Chat.knowledge_base_id == base.id, Call.org_id == project.org_id
        ).group_by(Call.created_by, Call.provider, Call.model))).all() if actor.role_key == "owner" else []
        return {"enabled": True, "base_id": str(base.id), "can_manage": manage,
                "can_write": active and actor.role_key != "reader" and
                bool(await chats.base(db, user, base.id, writing=True)),
                "sessions": [{
                    "id": str(row.id), "title": row.title,
                    "message_count": row.last_event_no,
                    "created_at": row.created_at,
                    "updated_at": row.updated_at,
                    "created_by_name": session_creators.get(row.created_by) if row.created_by else None,
                } for row, _ in visible_sessions],
                "usage": [{"name": names.get(uid, "已退出成员"), "provider": provider, "model": model,
                           "calls": count, "input": inp, "output": out, "cache_read": cr, "cache_write": cw}
                          for uid, provider, model, count, inp, out, cr, cw in stats]}
