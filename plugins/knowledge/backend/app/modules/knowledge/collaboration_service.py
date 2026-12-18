"""共享知识库协作规则；创建和发送复用同一授权边界。"""

import json
import logging

from app.core.exceptions import AppException
from app.framework.datetime_local import local_now
from app.framework.db.session import get_session_context
from app.integrations.redis_client import get_redis
from app.modules.user_profile.avatar_service import service as avatars
from app.modules.user_profile.repository import repository as users

from . import collaboration_repository as repo
from .collaboration_models import KbBaseChatMessageLog as Message, KbBaseChatSession as Chat

logger = logging.getLogger(__name__)
_RUN_KEY_PREFIX = "kb:collab:run"
_RUN_TTL_SECONDS = 120


def require_visible(row):
    if row is None:
        raise AppException("共享知识库或会话不存在，或你没有访问权限", status_code=404)
    return row


def chat_item(row):
    return row.model_dump(mode="json", include={"id", "title"})


def pending_title(command_no):
    return f"共享会话 {command_no.hex[:8]}"


def message_role(row, chat=None) -> str:
    flex = getattr(chat, "flex_form", None)
    if isinstance(flex, dict):
        roles = flex.get("message_roles")
        if isinstance(roles, dict):
            stored = roles.get(str(row.event_no))
            if stored in ("user", "assistant"):
                return stored
    return "assistant" if row.author_snapshot == "AI 助手" else "user"


def message_item(row, chat=None):
    return {
        **row.model_dump(mode="json", include={"id", "event_no", "content", "author_snapshot", "created_at"}),
        "command_no": str(row.command_no),
        "role": message_role(row, chat),
        "event_key": "message", "root_message_id": None,
    }


async def list_chats(user, base_id, before):
    async with get_session_context() as db:
        if base_id is not None:
            verified = require_visible(await repo.base(db, user, base_id))
            rows = await repo.chats(
                db, user, base_id, before, non_empty=True, verified_base_name=verified.knowledge_base_name,
            )
        else:
            rows = await repo.chats(db, user, base_id, before, non_empty=True)
        items = [
            {**chat_item(row), "knowledge_base_id": str(row.knowledge_base_id), "knowledge_base_name": name}
            for row, name in rows[:repo.PAGE_SIZE]
        ]
        return {"items": items, "more": len(rows) > repo.PAGE_SIZE}


async def active_chat_base_ids(user) -> set[str]:
    async with get_session_context() as db:
        return {str(base_id) for base_id in await repo.base_ids_with_chats(db, user, non_empty=True)}


async def create(user, payload):
    def result(row):
        return {
            "project_id": str(base.owner_entity_id) if base.owner_key == "mini.project" else None,
            "name": base.knowledge_base_name,
            **chat_item(row), "owner_auth_user_id": str(user.auth_user_id), "tenant_id": str(user.tenant_id),
        }

    async with get_session_context() as db:
        base = require_visible(await repo.base(db, user, payload.base_id, lock=True))
        row = await repo.previous_chat(db, base.id, user.user_id, payload.command_no)
        if row is not None:
            if payload.title is not None and row.title != payload.title:
                raise AppException("创建编号已用于另一条会话", status_code=409)
            return result(row)
        title = payload.title or pending_title(payload.command_no)
        row = await repo.save(db, Chat(
            knowledge_base_id=base.id, org_id=base.org_id, title=title, command_no=payload.command_no,
            created_by=user.user_id,
        ))
        await db.commit()
        return result(row)


async def read(user, payload):
    async with get_session_context() as db:
        chat = require_visible(await repo.chat(db, user, payload.session_id))
        rows = await repo.messages(db, chat.id, payload.before, payload.after)
        # 仅解析这页可见消息中实际参与者的头像。助手正文没有用户头像。
        authors = {row.created_by: None for row in rows if row.created_by and message_role(row, chat) != "assistant"}
        urls = await avatars.urls_for_users(db, authors)
        return [
            {
                **message_item(row, chat),
                "avatar_url": urls.get(row.created_by) if message_role(row, chat) != "assistant" else None,
            }
            for row in rows
        ]


def require_matching_account(user, payload):
    if payload.owner_auth_user_id != user.auth_user_id or payload.tenant_id != user.tenant_id:
        raise AppException("共享会话与当前登录账号不匹配", status_code=403)


async def chat_participants(db, chat, user):
    ids = list(dict.fromkeys([chat.created_by, *await repo.participant_ids(db, chat.id)]))
    ids = [user_id for user_id in ids if user_id is not None]
    names = await users.display_names(db, ids)
    urls = await avatars.urls_for_users(db, {user_id: None for user_id in names})
    return [
        {"id": str(user_id), "name": names.get(user_id) or "知识库成员",
         "avatar_url": user.avatar_url if user_id == user.user_id else urls.get(user_id)}
        for user_id in ids
    ]


async def participants(user, payload):
    async with get_session_context() as db:
        chat = require_visible(await repo.chat(db, user, payload.session_id))
        return await chat_participants(db, chat, user)


async def join(user, payload):
    async with get_session_context() as db:
        chat, base = require_visible(await repo.chat_with_base(db, user, payload.session_id))
        project = base.owner_key == "mini.project"
        return {"project_id": str(base.owner_entity_id) if project else None,
                "can_chat": not project or bool(await repo.base(db, user, base.id, writing=True)),
                "id": str(chat.id), "title": chat.title, "base_id": str(base.id), "name": base.knowledge_base_name,
                "owner_auth_user_id": str(user.auth_user_id), "tenant_id": str(user.tenant_id)}


async def local_author(user, payload):
    require_matching_account(user, payload)
    async with get_session_context() as db:
        chat = require_visible(await repo.chat(db, user, payload.session_id))
        if chat.created_by != user.user_id:
            raise AppException("当前账号不是本地共享会话的创建者", status_code=403)
        author = {"name": user.display_name or "知识库成员", "avatar_url": user.avatar_url}
        if not payload.include_participants:
            return author
        return {**author, "participants": await chat_participants(db, chat, user)}


_TITLE_SOURCE_RANK = {
    None: 0,
    "first_message": 1,
    "fallback": 1,
    "provider": 2,
    "user": 3,
}


async def sync(user, payload):
    require_matching_account(user, payload)
    return await send(user, payload, automatic=True, assistant=payload.author == "assistant")


async def update_title(user, payload):
    require_matching_account(user, payload)
    title = " ".join(payload.title.split())[:128]
    async with get_session_context() as db:
        chat = require_visible(await repo.chat(db, user, payload.session_id, lock=True))
        if not title:
            return chat_item(chat)
        flex = dict(chat.flex_form or {})
        current_source = flex.get("title_source")
        current_rank = _TITLE_SOURCE_RANK.get(current_source, 0)
        incoming_rank = _TITLE_SOURCE_RANK.get(payload.source_kind, 0)
        is_creator = chat.created_by == user.user_id
        # 高优先级来源（如 AI 生成标题、人工重命名）可覆盖占位/首句截断；
        # 同级更新仅允许会话创建者（或明确人工重命名）覆盖，避免后续协作者本地会话误改原会话标题。
        allow = (
            incoming_rank > current_rank
            or (incoming_rank == current_rank and payload.source_kind == "user")
            or (incoming_rank == current_rank and payload.source_kind == "provider" and is_creator)
        )
        if allow and (chat.title != title or current_source != payload.source_kind):
            chat.title = title
            chat.updated_by = user.user_id
            flex["title_source"] = payload.source_kind
            chat.flex_form = flex
            await db.commit()
        return chat_item(chat)


async def send(user, payload, *, automatic=False, assistant=False):
    async with get_session_context() as db:
        chat = require_visible(await repo.chat(db, user, payload.session_id, lock=True))
        old = await repo.previous_message(db, chat.id, user.user_id, payload.command_no)
        if old is not None:
            if old.content != payload.content:
                raise AppException("发送编号已用于其他消息", status_code=409)
            return message_item(old, chat)
        # 同一会话持有行锁时分配序号，消息持久化和序号更新一起提交。
        flex = dict(chat.flex_form or {})
        if automatic and not assistant and chat.title == pending_title(chat.command_no):
            chat.title = " ".join(payload.content.split())[:80] or chat.title
            flex["title_source"] = "first_message"
        chat.last_event_no += 1
        chat.updated_by = user.user_id
        role = "assistant" if assistant else "user"
        roles = dict(flex.get("message_roles") or {})
        roles[str(chat.last_event_no)] = role
        flex["message_roles"] = roles
        chat.flex_form = flex
        message = await repo.save(db, Message(
            org_id=chat.org_id, session_id=chat.id, command_no=payload.command_no, event_no=chat.last_event_no,
            author_snapshot="AI 助手" if assistant else user.display_name or "知识库成员",
            content=payload.content, created_by=user.user_id,
        ))
        await db.commit()
        return message_item(message, chat)


def _run_redis_key(user, session_id) -> str:
    return f"{_RUN_KEY_PREFIX}:{user.tenant_id}:{session_id}"


async def run_status(user, payload):
    async with get_session_context() as db:
        chat = require_visible(await repo.chat(db, user, payload.session_id, lock=payload.action in ("start", "heartbeat")))
    key = _run_redis_key(user, chat.id)
    try:
        redis = get_redis()
        if payload.action in ("start", "heartbeat"):
            entry = {
                "user_id": str(user.user_id),
                "auth_user_id": str(user.auth_user_id),
                "name": user.display_name or "知识库成员",
                "started_at": local_now().isoformat(),
            }
            await redis.setex(key, _RUN_TTL_SECONDS, json.dumps(entry, ensure_ascii=False))
            return {"active": {
                "user_id": entry["user_id"],
                "name": entry["name"],
                "started_at": entry["started_at"],
                "is_self": True,
            }}
        raw = await redis.get(key)
        current = json.loads(raw) if raw else None
        if payload.action == "stop":
            if isinstance(current, dict) and current.get("auth_user_id") == str(user.auth_user_id):
                await redis.delete(key)
                return {"active": None}
        if not isinstance(current, dict):
            return {"active": None}
        return {"active": {
            "user_id": current.get("user_id"),
            "name": current.get("name") or "知识库成员",
            "started_at": current.get("started_at"),
            "is_self": current.get("auth_user_id") == str(user.auth_user_id),
        }}
    except Exception:
        logger.warning("共享会话运行状态 Redis 访问失败: session_id=%s action=%s", chat.id, payload.action)
        return {"active": None}


async def sync_usage(user, payload):
    require_matching_account(user, payload)
    async with get_session_context() as db:
        chat = require_visible(await repo.chat(db, user, payload.session_id, lock=True))
        message = require_visible(await repo.previous_message(db, chat.id, user.user_id, payload.command_no))
        await repo.save_calls(db, message, payload.calls)
        await db.commit()
        return {"command_no": str(payload.command_no)}
