"""课程协作管理、教师聊天与受管执行端的 HTTP 入口。"""

from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import StreamingResponse

from app.auth.dependencies import require_permissions
from app.core.exceptions import AppException
from app.core.response import success_response
from app.framework.deployment import is_module_enabled

from . import course_chat_service as service
from .course_chat_repository import MANAGE, RUN, VIEW
from .course_chat_schemas import ChatCreate, FeedbackSend, Lease, MessageSend, RunnerFinish, SpaceSave

router = APIRouter(prefix="/course-chat")


def access(permission):
    async def dependency(user=Depends(require_permissions([permission]))):
        service.require(user, permission)
        return user
    return Depends(dependency)


manager = access(MANAGE)
member = access(VIEW)
runner = access(RUN)
if is_module_enabled("ai_control"):
    from app.modules.ai_control.public import register_source_publisher

    register_source_publisher(service.FEEDBACK_SOURCE, service.publish_support_reply)


@router.get("/courses")
async def courses(keyword: str = Query("", max_length=128), user=manager):
    return success_response(await service.course_options(user, keyword))


@router.get("/courses/{course_id}")
async def configuration(course_id: UUID, keyword: str = Query("", max_length=128), user=manager):
    return success_response(await service.configuration(user, course_id, keyword))


@router.put("/courses/{course_id}")
async def save_course(course_id: UUID, payload: SpaceSave, user=manager):
    return success_response(await service.save_space(user, course_id, payload))


@router.get("/spaces")
async def spaces(user=member):
    return success_response(await service.list_spaces(user))


@router.get("/spaces/{space_id}/sessions")
async def sessions(space_id: UUID, before: UUID | None = None, user=member):
    return success_response(await service.list_chats(user, space_id, before))


@router.post("/spaces/{space_id}/sessions")
async def create_session(space_id: UUID, payload: ChatCreate, user=member):
    return success_response(await service.create_chat(user, space_id, payload))


@router.get("/sessions/{session_id}/events")
async def events(session_id: UUID, before: int | None = Query(None, ge=1),
                 after: int | None = Query(None, ge=0), user=member):
    if before is not None and after is not None:
        raise AppException("请选择向前或向后读取会话消息", status_code=422)
    return success_response(await service.read_events(user, session_id, after=after, before=before))


@router.get("/sessions/{session_id}/stream")
async def stream(request: Request, session_id: UUID, after: int = Query(0, ge=0), user=member):
    return StreamingResponse(service.stream(request, user, session_id, after), media_type="text/event-stream",
                             headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})


@router.post("/sessions/{session_id}/messages")
async def send(session_id: UUID, payload: MessageSend, user=member):
    return success_response(await service.send(user, session_id, payload))


@router.post("/sessions/{session_id}/turns/{turn_id}/stop")
async def stop(session_id: UUID, turn_id: UUID, user=member):
    return success_response(await service.stop(user, session_id, turn_id))


@router.get("/sessions/{session_id}/turns/{turn_id}/candidate")
async def candidate(session_id: UUID, turn_id: UUID, user=member):
    return success_response(await service.document(user, session_id, turn_id))


@router.post("/sessions/{session_id}/turns/{turn_id}/publish")
async def publish(session_id: UUID, turn_id: UUID, user=member):
    return success_response(await service.document(user, session_id, turn_id, publish=True))


@router.post("/sessions/{session_id}/messages/{message_id}/feedback")
async def feedback(session_id: UUID, message_id: UUID, payload: FeedbackSend, user=member):
    return success_response(await service.submit_feedback(user, session_id, message_id, payload))


@router.post("/runner/claim")
async def claim(user=runner):
    return success_response(await service.claim(user))


@router.post("/runner/{session_id}/{turn_id}/renew")
async def renew(session_id: UUID, turn_id: UUID, payload: Lease, user=runner):
    return success_response(await service.renew(user, session_id, turn_id, payload))


@router.post("/runner/{session_id}/{turn_id}/finish")
async def finish(session_id: UUID, turn_id: UUID, payload: RunnerFinish, user=runner):
    return success_response(await service.finish(user, session_id, turn_id, payload))
