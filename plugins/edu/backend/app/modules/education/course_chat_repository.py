"""共享会话查询、范围检查与会话级写入锁。"""

from sqlalchemy import exists, or_
from sqlmodel import select

from app.auth.scope_filters import alive_condition, org_column_scope_condition, scoped_conditions
from app.framework.db.models import utc_now
from app.modules.user_profile.models import SysUser

from .course_chat_models import (
    CourseChatEvent as Event,
    CourseChatMember as Member,
    CourseChatSession as Chat,
    CourseChatSpace as Space,
    CourseChatTurn as Turn,
)
from .models import EduCourse

VIEW = "education:course-chat:view"
MANAGE = "education:course-chat:manage"
RUN = "education:course-chat:run"
ACTIVE = ("running", "stopping")


def member_access(user):
    return exists().where(Member.space_id == Space.id, Member.user_id == user.user_id)


def scoped(statement, model, user, permission):
    if permission == MANAGE:
        return statement.where(*scoped_conditions(model, user, permission))
    condition = org_column_scope_condition(model.org_id, user, permission)
    return statement.where(condition) if condition is not None else statement


async def rows(db, statement):
    return (await db.exec(statement)).all()


async def first(db, statement):
    return (await db.exec(statement)).first()


async def save(db, row):
    db.add(row)
    await db.flush()
    return row


async def options(db, user, keyword):
    courses = scoped(select(EduCourse.id, EduCourse.course_name).where(
        EduCourse.is_active, alive_condition(EduCourse), EduCourse.course_name.icontains(keyword, autoescape=True),
    ), EduCourse, user, MANAGE)
    return await rows(db, courses.order_by(EduCourse.course_name).limit(50))


async def user_options(db, org_id, keyword):
    return await rows(db, select(SysUser.id, SysUser.display_name).where(
        SysUser.org_id == org_id, SysUser.is_active, alive_condition(SysUser),
        SysUser.display_name.icontains(keyword, autoescape=True),
    ).order_by(SysUser.display_name).limit(50))


async def course(db, course_id, user):
    return await first(db, scoped(select(EduCourse).where(
        EduCourse.id == course_id, EduCourse.is_active, alive_condition(EduCourse),
    ).with_for_update(), EduCourse, user, MANAGE))


async def valid_users(db, org_id, ids):
    return set(await rows(db, select(SysUser.id).where(
        SysUser.org_id == org_id, SysUser.id.in_(ids), SysUser.is_active, alive_condition(SysUser),
    )))


async def user_names(db, ids):
    return await rows(db, select(SysUser.id, SysUser.display_name).where(SysUser.id.in_(ids)))


async def space_members(db, space):
    return await rows(db, select(SysUser.id, SysUser.display_name).join(Member, Member.user_id == SysUser.id)
                      .where(Member.space_id == space.id).order_by(SysUser.display_name))


async def space_for_course(db, course_id):
    return await first(db, select(Space).where(Space.course_id == course_id))


async def replace_members(db, space, user_ids, user_id):
    current = await rows(db, select(Member).where(Member.space_id == space.id))
    for member in current:
        if member.user_id not in user_ids:
            await db.delete(member)
    for added in user_ids - {member.user_id for member in current}:
        db.add(Member(space_id=space.id, org_id=space.org_id, user_id=added, created_by=user_id))


async def spaces(db, user):
    return await rows(db, scoped(select(Space).where(member_access(user)), Space, user, VIEW).order_by(Space.name))


async def space(db, space_id, user):
    return await first(db, scoped(select(Space).where(Space.id == space_id, member_access(user)), Space, user, VIEW))


async def chats(db, space_id, before):
    statement = select(Chat).where(Chat.space_id == space_id)
    if before is not None:
        statement = statement.where(Chat.id < before)
    return await rows(db, statement.order_by(Chat.id.desc()).limit(51))


async def chat(db, session_id, user, *, lock=False, runner=False):
    access = Space.runner_user_id == user.user_id if runner else member_access(user)
    statement = scoped(select(Chat).join(Space).where(Chat.id == session_id, access), Chat, user, RUN if runner else VIEW)
    return await first(db, statement.with_for_update(of=Chat) if lock else statement)


async def claimable_chat(db, user):
    active = exists().where(Turn.session_id == Chat.id, Turn.status_code.in_(ACTIVE))
    expired = exists().where(Turn.session_id == Chat.id, Turn.status_code.in_(ACTIVE),
                             Turn.lease_expires_at <= utc_now())
    queued = exists().where(Turn.session_id == Chat.id, Turn.status_code == "queued")
    return await first(db, scoped(select(Chat).join(Space).where(
        Space.runner_user_id == user.user_id, or_(expired, queued & ~active),
    ), Chat, user, RUN).order_by(Chat.id).with_for_update(of=Chat, skip_locked=True).limit(1))


async def active_turn(db, chat):
    return await first(db, select(Turn).where(Turn.session_id == chat.id, Turn.status_code.in_(ACTIVE)))


async def next_turn(db, chat):
    return await first(db, select(Turn).where(Turn.session_id == chat.id, Turn.status_code == "queued")
                       .order_by(Turn.created_at, Turn.id).limit(1))


async def turn(db, chat, turn_id):
    return await first(db, select(Turn).where(Turn.id == turn_id, Turn.session_id == chat.id))


async def turn_by_id(db, turn_id):
    return await db.get(Turn, turn_id)


async def turn_for_source(db, source_message_id):
    return await first(db, select(Turn).where(Turn.source_message_id == source_message_id))


async def chat_for_support(db, session_id, org_id):
    return await first(db, select(Chat).where(Chat.id == session_id, Chat.org_id == org_id).with_for_update())


async def event(db, chat, message_id):
    return await first(db, select(Event).where(Event.id == message_id, Event.session_id == chat.id))


async def command(db, chat, user, command_no):
    return await first(db, select(Event).where(
        Event.session_id == chat.id, Event.created_by == user.user_id, Event.command_no == command_no,
    ))


async def turn_event(db, turn, event_key):
    return await first(db, select(Event).where(Event.session_id == turn.session_id,
                                              Event.turn_id == turn.id, Event.event_key == event_key))


async def event_page(db, chat, after, before):
    statement = select(Event).where(Event.session_id == chat.id)
    if before is not None:
        page = await rows(db, statement.where(Event.event_no < before).order_by(Event.event_no.desc()).limit(100))
        return list(reversed(page))
    if after is None:
        page = await rows(db, statement.order_by(Event.event_no.desc()).limit(100))
        return list(reversed(page))
    return await rows(db, statement.where(Event.event_no > after).order_by(Event.event_no).limit(100))


async def my_turns(db, events, user):
    ids = {event.turn_id for event in events if event.turn_id is not None}
    if not ids:
        return set()
    return set(await rows(db, select(Turn.id).where(Turn.id.in_(ids), Turn.created_by == user.user_id)))


async def context_events(db, chat, source):
    # 执行上下文固定在提问时，只读同一讨论串内可见的正文。
    statement = select(Event).where(
        Event.session_id == chat.id, Event.event_no <= source.event_no,
        Event.event_key.in_(("message", "answer", "support")),
    )
    if source.root_message_id is not None:
        statement = statement.where(or_(Event.id == source.root_message_id, Event.root_message_id == source.root_message_id))
    else:
        statement = statement.where(Event.root_message_id.is_(None))
    return list(reversed(await rows(db, statement.order_by(Event.event_no.desc()).limit(12))))


async def append(db, chat, event_key, *, author, user_id, **fields):
    # 调用方持有会话行锁，先写入的事务先拿到序号；回滚不会留下空洞。
    chat.last_event_no += 1
    return await save(db, Event(
        org_id=chat.org_id, session_id=chat.id, event_no=chat.last_event_no, event_key=event_key,
        author_snapshot=author, created_by=user_id, **fields,
    ))
