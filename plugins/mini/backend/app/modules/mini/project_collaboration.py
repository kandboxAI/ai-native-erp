"""项目负责人管理同组织协作账号，资料与消息沿用知识库权限。"""
from typing import Literal
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import func
from sqlmodel import select

from app.core.exceptions import AppException
from app.framework.db.models import utc_now
from app.framework.db.session import get_session_context
from app.framework.harness_context import is_model_request
from app.modules.knowledge import repository, service, collaboration_repository as chats
from app.modules.knowledge.collaboration_models import KbBaseChatModelCallLog as Call, KbBaseChatSession as Chat
from app.modules.knowledge.models import KbKnowledgeBase as Base
from app.modules.user_profile.models import SysUser

from .knowledge_bindings import OWNER_KEY
from .models import ProjectMember as Member
from .project_task_service import require_project


class MemberChange(BaseModel):
    user_id: UUID
    role_key: Literal["owner", "member", "reader", "remove"]


async def project_base(db, project):
    base = await repository.owner_base(db, OWNER_KEY, project.id)
    if base and base.org_id != project.org_id:
        raise AppException("项目与知识库组织不匹配", status_code=409)
    return base


def accounts(project):
    return select(SysUser).where(SysUser.org_id == project.org_id, SysUser.is_active.is_(True),
                                 SysUser.deleted_at.is_(None))


async def members(db, project):
    rows = await db.exec(select(Member).where(Member.project_id == project.id, Member.org_id == project.org_id,
                                               Member.deleted_at.is_(None)))
    return {row.user_id: row for row in rows}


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


async def base_options(scope, project_id):
    user = scope.user
    disabled = {"org_id": None, "bases": [], "knowledge_base_id": None}
    if is_model_request() or service.AUTHORIZATION not in user.permissions or not user.org_id:
        return disabled
    if not project_id:
        return {**disabled, "org_id": str(user.org_id)}
    async with get_session_context() as db:
        project = await require_project(db, scope, project_id)
        if project.org_id != user.org_id:
            return disabled
        current = await members(db, project)
        if current and (user.user_id not in current or current[user.user_id].role_key != "owner"):
            return disabled
        config = await service.owner_base_configuration(db, OWNER_KEY, project.id, project.org_id, user)
        return {"org_id": str(user.org_id), **config}


async def enable(db, project, user, base_id=None, *, create=True, review=None):
    """项目成员独立于库绑定，换库或解除绑定都不删除成员和历史资料。"""
    if is_model_request() or service.AUTHORIZATION not in user.permissions:
        raise AppException("关联知识库需要知识库授权管理权限，请在项目台账操作", status_code=403)
    if project.status_code != "active" or project.org_id != user.org_id:
        raise AppException("请在所属组织管理进行中的项目", status_code=403)
    current = await members(db, project)
    if current and (user.user_id not in current or current[user.user_id].role_key != "owner"):
        raise AppException("仅项目负责人可修改知识库关联", status_code=403)
    if create and not base_id:
        if await project_base(db, project):
            raise AppException("项目已关联知识库，请刷新项目台账", status_code=409)
        await service.ensure_default_owner_base_in_session(
            db, OWNER_KEY, project.id, project.org_id, project.project_name, user,
            is_review_exempt=True if review is None else review, reuse_by_name=True)
    else:
        await service.set_owner_base_in_session(
            db, OWNER_KEY, project.id, project.org_id, base_id, user, is_review_exempt=review)
        if not base_id:
            return
    if not current:
        db.add(Member(org_id=project.org_id, project_id=project.id, user_id=user.user_id,
                      role_key="owner", created_by=user.user_id, updated_by=user.user_id))


async def configure(scope, project_id, change=None):
    user = scope.user
    if is_model_request():
        raise AppException("请在项目台账中人工管理协作权限", status_code=403)
    async with get_session_context() as db:
        project = await require_project(db, scope, project_id, lock=True)
        if project.status_code != "active" or project.org_id != user.org_id:
            raise AppException("请在所属组织管理进行中的项目", status_code=403)
        if change is None:
            await enable(db, project, user)
            await db.commit()
            return {"project_id": str(project.id)}
        current = await members(db, project)
        if user.user_id not in current or current[user.user_id].role_key != "owner":
            raise AppException("仅项目负责人可管理协作成员", status_code=403)
        elif change.user_id == user.user_id:
            raise AppException("请由另一位负责人调整你的角色", status_code=409)
        row = current.get(change.user_id)
        if change.role_key == "remove":
            if not row:
                raise AppException("成员已移除", status_code=404)
            row.deleted_at, row.deleted_by = utc_now(), user.user_id
        else:
            if not (await db.exec(accounts(project).where(SysUser.id == change.user_id))).first():
                raise AppException("请选择同组织的有效账号", status_code=422)
            if not row:
                row = Member(org_id=project.org_id, project_id=project.id, user_id=change.user_id,
                             created_by=user.user_id, role_key=change.role_key)
            row.role_key = change.role_key
        row.updated_by, row.updated_at = user.user_id, utc_now()
        db.add(row)
        await db.commit()
        return {"project_id": str(project.id)}


async def overview(scope, project_id):
    user = scope.user
    async with get_session_context() as db:
        project = await require_project(db, scope, project_id)
        current = await members(db, project)
        active = project.status_code == "active" and project.org_id == user.org_id
        actor = current.get(user.user_id)
        base = await project_base(db, project)
        if not base:
            can_manage = not current or (actor is not None and actor.role_key == "owner")
            return {"enabled": False, "can_enable": active and can_manage and service.AUTHORIZATION in user.permissions}
        if not actor:
            raise AppException("请联系项目负责人加入协作", status_code=403)
        if not await chats.base(db, user, base.id):
            raise AppException("请核对知识库连接、读取权限和组织范围", status_code=403)
        manage = active and actor.role_key == "owner" and not is_model_request()
        query = accounts(project)
        if not manage:
            query = query.where(SysUser.id.in_(current))
        people = (await db.exec(query.order_by(SysUser.display_name))).all()
        names = {row.id: row.display_name for row in people}
        sessions = await chats.chats(db, user, base.id, None, non_empty=True)
        visible_sessions = sessions[:chats.PAGE_SIZE]
        session_creators = {}
        if not is_model_request():
            creator_ids = {row.created_by for row, _ in visible_sessions if row.created_by}
            missing_ids = creator_ids - set(names)
            session_creators = {**names, **(await repository.audit_user_names(db, missing_ids))}
        docs = await repository.management_documents(db, user, base.id, limit=20)
        # 优先正式版。无正式版时仅返回本人上传的原件标识，下载仍由附件服务鉴权。
        published = await repository.published_contents(db, [doc.id for doc, _, _ in docs])
        unpublished = [doc.id for doc, _, _ in docs if doc.id not in published]
        latest = await repository.latest_versions_for_documents(db, unpublished)
        documents = []
        for doc, _, _ in docs:
            version = published.get(doc.id)
            if doc.has_external_changes or (version and (
                version.org_id != doc.org_id or version.weknora_knowledge_no != doc.weknora_knowledge_no
            )):
                version = None
            own = latest.get(doc.id)
            own_file = own.file_id if own and own.created_by == user.user_id and own.org_id == doc.org_id else None
            documents.append({
                "id": str(doc.id), "name": doc.document_name,
                "version_no": version.version_no if version else None,
                "kind": version.source_kind_key if version else None,
                "has_file": bool(own_file or (version and version.file_id)),
                "own_file_id": str(own_file) if own_file else None,
                "created_at": doc.created_at,
            })
        stats = (await db.execute(select(Call.created_by, Call.provider, Call.model, func.count(Call.id),
            func.sum(Call.input_tokens), func.sum(Call.output_tokens), func.sum(Call.cache_read_tokens),
            func.sum(Call.cache_write_tokens)).join(Chat, Chat.id == Call.session_id).where(
            Chat.knowledge_base_id == base.id, Call.org_id == project.org_id
        ).group_by(Call.created_by, Call.provider, Call.model))).all() if actor.role_key == "owner" else []
        return {"enabled": True, "base_id": str(base.id), "can_manage": manage,
                "can_write": active and actor.role_key != "reader" and
                bool(await chats.base(db, user, base.id, writing=True)),
                "members": [{"id": str(uid), "name": names.get(uid, "已停用账号"), "role_key": row.role_key,
                             "self": uid == user.user_id} for uid, row in current.items()],
                "options": [{"id": str(uid), "name": name} for uid, name in names.items() if uid not in current],
                "sessions": [{
                    "id": str(row.id), "title": row.title,
                    "message_count": row.last_event_no,
                    "created_at": row.created_at,
                    "updated_at": row.updated_at,
                    "created_by_name": session_creators.get(row.created_by) if row.created_by else None,
                } for row, _ in visible_sessions],
                "documents": documents,
                "usage": [{"name": names.get(uid, "已退出成员"), "provider": provider, "model": model,
                           "calls": count, "input": inp, "output": out, "cache_read": cr, "cache_write": cw}
                          for uid, provider, model, count, inp, out, cr, cw in stats]}
