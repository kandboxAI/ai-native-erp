"""续假持久化；按原请假单的权限范围读取。"""
from sqlmodel import select
from app.core.exceptions import AppException
from .models import EduLeaveExtension, EduLeaveRequest
from .repository import repository


async def get_extension(session, extension_id):
    return await session.get(EduLeaveExtension, extension_id)


async def parent(session, leave_id, *, lock=False):
    query = select(EduLeaveRequest).where(EduLeaveRequest.id == leave_id)
    return (await session.exec(query.with_for_update() if lock else query)).first()


async def history(session, leave_id):
    return (await session.exec(select(EduLeaveExtension).where(
        EduLeaveExtension.leave_id == leave_id
    ).order_by(EduLeaveExtension.created_at, EduLeaveExtension.id))).all()


async def require_parent(session, leave_id, user, action="detail", *, lock=False):
    row = await repository.get_scoped(session, leave_id, user, action, for_update=lock)
    if row is None:
        raise AppException("请假单不存在或无权访问", 404)
    return row


async def add(session, extension):
    session.add(extension)
    await session.flush()
    return extension
