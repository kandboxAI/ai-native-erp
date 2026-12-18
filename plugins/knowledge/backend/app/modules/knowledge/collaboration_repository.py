"""协作读写继承共享知识库清单的有效库和成员范围。"""

from sqlmodel import func, select

from app.auth.scope_filters import alive_condition

from .collaboration_models import KbBaseChatMessageLog as Message, KbBaseChatSession as Chat
from .models import KbKnowledgeBase as Base
from .repository import library_base_statement, library_writable_base_condition

PAGE_SIZE = 50


def visible_bases(user, *, writing=False):
    query = library_base_statement(user).limit(None).order_by(None).where(Base.is_active, alive_condition(Base))
    if writing:
        query = query.where(Base.owner_key.is_distinct_from("mini.project") | library_writable_base_condition(user))
    return query


async def base(db, user, base_id, *, lock=False, writing=None):
    need_write = lock if writing is None else writing
    query = visible_bases(user, writing=need_write).where(Base.id == base_id)
    return (await db.exec(query.with_for_update(of=Base) if lock else query)).first()


async def chat(db, user, session_id, *, lock=False):
    visible = visible_bases(user, writing=lock).with_only_columns(Base.id)
    query = select(Chat).where(Chat.id == session_id, Chat.knowledge_base_id.in_(visible))
    return (await db.exec(query.with_for_update(of=Chat) if lock else query)).first()


async def chat_with_base(db, user, session_id):
    """一次可见库校验同时取回会话及其所属知识库，避免 join 阶段重复执行可见库子查询。"""
    visible = visible_bases(user).with_only_columns(Base.id)
    query = (
        select(Chat, Base)
        .join(Base, Base.id == Chat.knowledge_base_id)
        .where(Chat.id == session_id, Chat.knowledge_base_id.in_(visible))
    )
    return (await db.exec(query)).first()


async def chats(db, user, base_id, before, *, non_empty: bool = False, verified_base_name: str | None = None):
    if base_id is not None and verified_base_name is not None:
        query = select(Chat).where(Chat.knowledge_base_id == base_id)
        if non_empty:
            query = query.where(Chat.last_event_no > 0)
        if before is not None:
            query = query.where(Chat.id < before)
        rows = (await db.exec(query.order_by(Chat.id.desc()).limit(PAGE_SIZE + 1))).all()
        return [(row, verified_base_name) for row in rows]
    visible = visible_bases(user).with_only_columns(Base.id)
    query = (
        select(Chat, Base.knowledge_base_name)
        .join(Base, Base.id == Chat.knowledge_base_id)
        .where(Chat.knowledge_base_id.in_(visible))
    )
    if non_empty:
        query = query.where(Chat.last_event_no > 0)
    if base_id is not None:
        query = query.where(Chat.knowledge_base_id == base_id)
    if before is not None:
        query = query.where(Chat.id < before)
    return (await db.exec(query.order_by(Chat.id.desc()).limit(PAGE_SIZE + 1))).all()


async def active_chats_for_bases(db, base_ids, *, per_base_limit: int = PAGE_SIZE):
    """按已鉴权的知识库 ID 列表在数据库侧每库截断拉取非空协作会话，避免全量扫描。"""
    if not base_ids:
        return {}
    ranked = (
        select(
            Chat.id.label("chat_id"),
            func.row_number()
            .over(partition_by=Chat.knowledge_base_id, order_by=Chat.id.desc())
            .label("rn"),
        )
        .where(Chat.knowledge_base_id.in_(base_ids), Chat.last_event_no > 0)
        .subquery()
    )
    rows = (await db.exec(
        select(Chat)
        .join(ranked, ranked.c.chat_id == Chat.id)
        .where(ranked.c.rn <= per_base_limit + 1)
        .order_by(Chat.id.desc())
    )).all()
    grouped: dict = {}
    for row in rows:
        grouped.setdefault(row.knowledge_base_id, []).append(row)
    return {
        base_id: (bucket[:per_base_limit], len(bucket) > per_base_limit)
        for base_id, bucket in grouped.items()
    }


async def base_ids_with_chats(db, user, *, non_empty: bool = True):
    visible = visible_bases(user).with_only_columns(Base.id)
    query = select(Chat.knowledge_base_id).where(Chat.knowledge_base_id.in_(visible))
    if non_empty:
        query = query.where(Chat.last_event_no > 0)
    return set((await db.exec(query.distinct())).all())


async def messages(db, session_id, before, after):
    query = select(Message).where(Message.session_id == session_id)
    if after is not None:
        return (await db.exec(query.where(Message.event_no > after).order_by(Message.event_no).limit(PAGE_SIZE))).all()
    if before is not None:
        query = query.where(Message.event_no < before)
    return list(reversed((await db.exec(query.order_by(Message.event_no.desc()).limit(PAGE_SIZE))).all()))


async def participant_ids(db, session_id):
    first_message = func.min(Message.event_no)
    statement = select(Message.created_by).where(
        Message.session_id == session_id, Message.created_by.is_not(None), Message.author_snapshot != "AI 助手",
    ).group_by(Message.created_by).order_by(first_message)
    return (await db.exec(statement)).all()


async def export_messages(db, session_id):
    statement = select(Message).where(Message.session_id == session_id).order_by(Message.event_no)
    return (await db.exec(statement)).all()


async def previous_chat(db, base_id, user_id, command_no):
    return (await db.exec(select(Chat).where(
        Chat.knowledge_base_id == base_id, Chat.created_by == user_id, Chat.command_no == command_no,
    ))).first()


async def previous_message(db, session_id, user_id, command_no):
    return (await db.exec(select(Message).where(
        Message.session_id == session_id, Message.created_by == user_id, Message.command_no == command_no,
    ))).first()


async def save(db, row):
    db.add(row)
    await db.flush()
    return row


async def save_calls(db, message, calls):
    from sqlalchemy.dialects.postgresql import insert
    from .collaboration_models import KbBaseChatModelCallLog as Call
    # 会话同步可能在服务端提交后断线，重发同一批次不能累计两次。
    rows = [dict(org_id=message.org_id, session_id=message.session_id, message_id=message.id,
                 created_by=message.created_by, **call.model_dump()) for call in calls]
    await db.exec(insert(Call).values(rows).on_conflict_do_nothing(constraint="uk_kb_base_chat_model_call_log_call"))
