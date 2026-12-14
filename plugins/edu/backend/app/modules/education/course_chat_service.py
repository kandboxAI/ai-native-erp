"""课程协作规则与事务。ERP 保存共享状态，专用执行端只领取和回报。"""

import asyncio
from datetime import timedelta
import json
from uuid import UUID

from app.core.exceptions import AppException
from app.framework.db.ids import uuid7
from app.framework.db.models import utc_now
from app.framework.db.session import get_session_context
from app.framework.db.tenant import use_tenant_schema
from app.framework.harness_context import is_model_request
from app.modules.file.service import register_file_access, register_file_scene, service as files

from . import course_chat_repository as repo
from .course_chat_models import CourseChatSession as Chat, CourseChatSpace as Space, CourseChatTurn as Turn

LEASE = timedelta(seconds=45)
FILE_SCENE = "edu_course_chat_document"
FILE_BUSINESS_TYPE = "edu_res_chat_turn"
WORD_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
FEEDBACK_SOURCE = "erp-source:edu-course-chat:"
register_file_scene(FILE_SCENE, kinds=set(), max_bytes=5 * 1024 * 1024, extra_content_types={WORD_TYPE: "docx"})


def require(user, permission):
    if "edu" not in user.enabled_plugin_keys or is_model_request() or permission not in user.permissions:
        raise AppException("无权操作课程协作", status_code=403)


def found(row, message="共享会话不存在或无权访问"):
    if row is None:
        raise AppException(message, status_code=404)
    return row


def name(user):
    return user.display_name or "课程成员"


def chat_item(row):
    return row.model_dump(mode="json", include={"id", "title", "last_event_no", "space_id"})


def event_item(row):
    return row.model_dump(mode="json", include={
        "id", "event_no", "event_key", "root_message_id", "turn_id", "file_id", "content", "author_snapshot", "created_at",
    })


async def course_options(user, keyword):
    async with get_session_context() as db:
        return [{"id": key, "name": title} for key, title in await repo.options(db, user, keyword)]


async def configuration(user, course_id, keyword):
    async with get_session_context() as db:
        course = found(await repo.course(db, course_id, user), "课程不存在或不在管理范围内")
        space = await repo.space_for_course(db, course.id)
        users = await repo.user_options(db, course.org_id, keyword)
        selected = await repo.space_members(db, space) if space is not None else []
        options = dict([*selected, *users])
        if space is not None:
            options.update(await repo.user_names(db, [space.runner_user_id]))
        return {
            "space": None if space is None else {
                "name": space.name, "runner_user_id": space.runner_user_id, "member_ids": [key for key, _ in selected],
            },
            "users": [{"id": key, "name": title} for key, title in options.items()],
        }


async def save_space(user, course_id, payload):
    if payload.runner_user_id in payload.member_ids:
        raise AppException("请使用独立于教师成员的执行账号", status_code=422)
    async with get_session_context() as db:
        course = found(await repo.course(db, course_id, user), "课程不存在或不在管理范围内")
        assigned = payload.member_ids | {payload.runner_user_id}
        if await repo.valid_users(db, course.org_id, assigned) != assigned:
            raise AppException("请选用课程所属组织内的有效账号", status_code=422)
        space = await repo.space_for_course(db, course.id)
        if space is None:
            space = await repo.save(db, Space(course_id=course.id, org_id=course.org_id, name=payload.name,
                                              runner_user_id=payload.runner_user_id, created_by=user.user_id))
        space.name = payload.name
        space.runner_user_id = payload.runner_user_id
        space.updated_by = user.user_id
        await repo.replace_members(db, space, payload.member_ids, user.user_id)
        await db.commit()
        return {"id": space.id}


async def list_spaces(user):
    async with get_session_context() as db:
        return [{"id": space.id, "name": space.name} for space in await repo.spaces(db, user)]


async def list_chats(user, space_id, before):
    async with get_session_context() as db:
        space = found(await repo.space(db, space_id, user))
        chats = await repo.chats(db, space.id, before)
        return {"items": [chat_item(row) for row in chats[:50]], "more": len(chats) > 50}


async def create_chat(user, space_id, payload):
    async with get_session_context() as db:
        space = found(await repo.space(db, space_id, user))
        chat = await repo.save(db, Chat(space_id=space.id, org_id=space.org_id, title=payload.title, created_by=user.user_id))
        await db.commit()
        return chat_item(chat)


async def send(user, session_id, payload):
    async with get_session_context() as db:
        chat = found(await repo.chat(db, session_id, user, lock=True))
        old = await repo.command(db, chat, user, payload.command_no)
        if old is not None:
            linked = await repo.turn_for_source(db, old.id)
            if (old.content != payload.content or old.root_message_id != payload.root_message_id
                    or bool(linked) != payload.requires_ai or bool(linked and linked.wants_document) != payload.wants_document):
                raise AppException("此发送编号已用于其他消息", status_code=409)
            return event_item(old)
        if payload.wants_document and not payload.requires_ai:
            raise AppException("生成 Word 时请同时勾选请求 AI", status_code=422)
        if payload.root_message_id is not None:
            root = found(await repo.event(db, chat, payload.root_message_id), "讨论串不存在")
            if root.event_key != "message" or root.root_message_id is not None:
                raise AppException("请从主会话中的教师消息发起讨论", status_code=422)
        message = await repo.append(db, chat, "message", author=name(user), user_id=user.user_id, content=payload.content,
                                    command_no=payload.command_no, root_message_id=payload.root_message_id)
        if payload.requires_ai:
            turn = await repo.save(db, Turn(session_id=chat.id, org_id=chat.org_id, source_message_id=message.id,
                                            wants_document=payload.wants_document, status_code="queued", created_by=user.user_id))
            await status_event(db, chat, turn, "queued", "AI 已排队", root=message.root_message_id)
        await db.commit()
        return event_item(message)


async def status_event(db, chat, turn, key, content, *, root=None, user=None):
    return await repo.append(db, chat, key, author="AI 助手" if user is None else name(user),
                             user_id=turn.runner_user_id if user is None else user.user_id,
                             turn_id=turn.id, root_message_id=root, content=content)


async def expire_turn(db, chat, turn):
    if turn is None or turn.lease_expires_at > utc_now():
        return
    turn.status_code = "expired"
    source = await repo.event(db, chat, turn.source_message_id)
    await status_event(db, chat, turn, "expired", "执行端失联，本轮已结束。如需继续，请重新发起。", root=source.root_message_id)


async def read_events(user, session_id, after=None, before=None):
    with use_tenant_schema(user.tenant_schema):
        async with get_session_context() as db:
            chat = found(await repo.chat(db, session_id, user))
            active = await repo.active_turn(db, chat)
            if active is not None and active.lease_expires_at <= utc_now():
                chat = found(await repo.chat(db, session_id, user, lock=True))
                await db.refresh(chat)
                active = await repo.active_turn(db, chat)
                if active is not None:
                    await db.refresh(active)
                    await expire_turn(db, chat, active)
                await db.commit()
            page = await repo.event_page(db, chat, after, before)
            owned = await repo.my_turns(db, page, user)
            return [{**event_item(row), "is_my_turn": row.turn_id in owned} for row in page]


async def stream(request, user, session_id, after):
    # 短连接重建时重新经过登录和权限依赖，每次读取还校验空间成员。
    for _ in range(25):
        if await request.is_disconnected():
            return
        try:
            events = await read_events(user, session_id, after)
        except AppException as exc:
            if exc.status_code != 404:
                raise
            yield "event: revoked\ndata: {}\n\n"
            return
        if events:
            after = events[-1]["event_no"]
            yield f"id: {after}\ndata: {json.dumps(events, ensure_ascii=False)}\n\n"
        else:
            yield ": heartbeat\n\n"
            await asyncio.sleep(0.65)


async def claim(user):
    async with get_session_context() as db:
        chat = await repo.claimable_chat(db, user)
        if chat is None:
            return None
        await expire_turn(db, chat, await repo.active_turn(db, chat))
        turn = await repo.next_turn(db, chat)
        if turn is None:
            await db.commit()
            return None
        turn.status_code = "running"
        turn.lease_no = uuid7()
        turn.lease_expires_at = utc_now() + LEASE
        turn.runner_user_id = user.user_id
        turn.updated_by = user.user_id
        source = await repo.event(db, chat, turn.source_message_id)
        context = await repo.context_events(db, chat, source)
        await status_event(db, chat, turn, "running", "AI 正在执行", root=source.root_message_id)
        await db.commit()
        # 执行端只收模型所需正文，不接收教师账号、审计字段和其他讨论串。
        return {
            "turn_id": turn.id, "session_id": chat.id, "lease_no": turn.lease_no, "wants_document": turn.wants_document,
            "messages": [
                {"kind": row.event_key, "content": row.content if row.id == source.id else row.content[:2000]}
                for row in context
            ],
        }


def verify_lease(turn, user, lease_no):
    if turn.runner_user_id != user.user_id or turn.lease_no != lease_no:
        raise AppException("执行租约已失效", status_code=409)


async def renew(user, session_id, turn_id, payload):
    async with get_session_context() as db:
        chat = found(await repo.chat(db, session_id, user, lock=True, runner=True))
        turn = found(await repo.turn(db, chat, turn_id), "轮次不存在")
        verify_lease(turn, user, payload.lease_no)
        if turn.status_code not in repo.ACTIVE or turn.lease_expires_at <= utc_now():
            raise AppException("执行租约已失效", status_code=409)
        turn.lease_expires_at = utc_now() + LEASE
        await db.commit()
        return {"stop": turn.status_code == "stopping"}


async def finish(user, session_id, turn_id, payload):
    async with get_session_context() as db:
        chat = found(await repo.chat(db, session_id, user, lock=True, runner=True))
        turn = found(await repo.turn(db, chat, turn_id), "轮次不存在")
        verify_lease(turn, user, payload.lease_no)
        if turn.status_code in ("completed", "failed", "cancelled"):
            return {"status_code": turn.status_code}
        if turn.status_code not in repo.ACTIVE or turn.lease_expires_at <= utc_now():
            raise AppException("执行租约已失效", status_code=409)
        source = await repo.event(db, chat, turn.source_message_id)
        result = "cancelled" if turn.status_code == "stopping" else payload.result
        if result == "completed" and (not payload.answer or bool(payload.candidate_file_id) != turn.wants_document):
            raise AppException("本轮回答或 Word 交付件缺失", status_code=422)
        turn.status_code = result
        turn.updated_by = user.user_id
        if result == "completed":
            if payload.candidate_file_id is not None:
                await files.bind(db, [payload.candidate_file_id], user=user, org_id=chat.org_id,
                                 scene_code=FILE_SCENE, business_type_code=FILE_BUSINESS_TYPE, business_id=turn.id)
                turn.candidate_file_id = payload.candidate_file_id
            await status_event(db, chat, turn, "answer", payload.answer, root=source.root_message_id)
            if turn.candidate_file_id is not None:
                await status_event(db, chat, turn, "candidate", "Word 已生成，等待提问人确认发布", root=source.root_message_id)
        else:
            await status_event(db, chat, turn, result, "AI 已停止" if result == "cancelled" else "AI 执行失败，请重新发起。",
                               root=source.root_message_id)
        await db.commit()
        return {"status_code": result}


async def stop(user, session_id, turn_id):
    async with get_session_context() as db:
        chat = found(await repo.chat(db, session_id, user, lock=True))
        turn = found(await repo.turn(db, chat, turn_id), "轮次不存在")
        source = await repo.event(db, chat, turn.source_message_id)
        if source.created_by != user.user_id:
            raise AppException("请由提问人停止该轮 AI", status_code=403)
        if turn.status_code in ("queued", "running"):
            turn.status_code = "cancelled" if turn.status_code == "queued" else "stopping"
            await status_event(db, chat, turn, turn.status_code,
                               "AI 已停止" if turn.status_code == "cancelled" else "正在停止 AI", root=source.root_message_id, user=user)
        await db.commit()
        return {"status_code": turn.status_code}


async def document(user, session_id, turn_id, *, publish=False):
    async with get_session_context() as db:
        chat = found(await repo.chat(db, session_id, user, lock=publish))
        turn = found(await repo.turn(db, chat, turn_id), "交付件不存在")
        source = await repo.event(db, chat, turn.source_message_id)
        if turn.candidate_file_id is None or source.created_by != user.user_id:
            raise AppException("仅提问人可预览并发布候选交付件", status_code=403)
        if not publish:
            return await files.download_url(turn.candidate_file_id, user)
        old = await repo.turn_event(db, turn, "published")
        if old is not None:
            return event_item(old)
        event = await repo.append(db, chat, "published", author=name(user), user_id=user.user_id,
                                  root_message_id=source.root_message_id, turn_id=turn.id,
                                  file_id=turn.candidate_file_id, content="已发布 Word 交付件")
        await db.commit()
        return event_item(event)


async def can_read_file(db, user, turn_id):
    if "edu" not in user.enabled_plugin_keys or repo.VIEW not in user.permissions or is_model_request():
        return False
    turn = await repo.turn_by_id(db, turn_id)
    if turn is None:
        return False
    chat = await repo.chat(db, turn.session_id, user)
    if chat is None:
        return False
    source = await repo.event(db, chat, turn.source_message_id)
    return source.created_by == user.user_id or await repo.turn_event(db, turn, "published") is not None


register_file_access(FILE_BUSINESS_TYPE, can_read_file)


async def submit_feedback(user, session_id, message_id, payload):
    if "ai_control" not in user.enabled_plugin_keys:
        raise AppException("此租户未开通 AI 控制中心", status_code=404)
    from app.modules.ai_control.public import submit_source_feedback

    async with get_session_context() as db:
        chat = found(await repo.chat(db, session_id, user))
        answer = found(await repo.event(db, chat, message_id), "AI 回答不存在")
        if answer.event_key != "answer":
            raise AppException("请选择一条已完成的 AI 回答", status_code=422)
        turn = await repo.turn(db, chat, answer.turn_id)
        question = await repo.event(db, chat, turn.source_message_id)
        return await submit_source_feedback(
            user, source_session=f"{FEEDBACK_SOURCE}{chat.id}", source_message=str(answer.id),
            org_id=chat.org_id, question=question.content, answer=answer.content, **payload.model_dump(),
        )


async def publish_support_reply(db, feedback, user, content):
    # 反馈中心已检查处置权限和认领人。重新验证源回答后，只向其原讨论串追加这条公开回复。
    try:
        session_id = UUID(feedback.dsh_session_no.removeprefix(FEEDBACK_SOURCE))
        message_id = UUID(feedback.dsh_message_no)
    except ValueError as error:
        raise AppException("反馈来源无法定位", status_code=422) from error
    chat = found(await repo.chat_for_support(db, session_id, feedback.org_id))
    answer = found(await repo.event(db, chat, message_id), "反馈关联的 AI 回答不存在")
    if answer.event_key != "answer":
        raise AppException("反馈关联的消息不是 AI 回答", status_code=422)
    await repo.append(db, chat, "support", author=name(user), user_id=user.user_id,
                      root_message_id=answer.root_message_id, turn_id=answer.turn_id, content=content)
