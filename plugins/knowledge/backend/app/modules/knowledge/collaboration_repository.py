"""协作读写继承共享知识库清单的有效库和成员范围。"""

from sqlmodel import func, select

from app.auth.scope_filters import alive_condition

from .collaboration_models import KbBaseChatMessageLog as Message, KbBaseChatSession as Chat
from .models import KbKnowledgeBase as Base
from .repository import library_base_statement

PAGE_SIZE = 50


def visible_bases(user):
    return library_base_statement(user).limit(None).order_by(None).where(Base.is_active, alive_condition(Base))


async def base(db, user, base_id, *, lock=False):
    query = visible_bases(user).where(Base.id == base_id)
    return (await db.exec(query.with_for_update(of=Base) if lock else query)).first()


async def chat(db, user, session_id, *, lock=False):
    visible = visible_bases(user).with_only_columns(Base.id)
    query = select(Chat).where(Chat.id == session_id, Chat.knowledge_base_id.in_(visible))
    return (await db.exec(query.with_for_update(of=Chat) if lock else query)).first()


async def chats(db, user, base_id, before, *, non_empty: bool = False):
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
