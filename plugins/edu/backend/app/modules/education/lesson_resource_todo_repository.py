"""课次待办来源持久化；课次事实和实际任课仍由资源服务校验。"""
from sqlmodel import select

from app.framework.db.models import utc_now
from app.modules.todo.lifecycle_service import pending_source_ids
from .lesson_resource_models import EduResLessonTodo as Source

TYPE_KEY = "education.lesson_resource_confirm"


async def source_ids(session, org_id, day, keys):
    return (await session.exec(select(Source.id).where(Source.org_id == org_id,
        Source.execution_date == day, Source.occurrence_key.in_(keys)))).all()


async def get(session, source_id, org_id):
    return (await session.exec(select(Source).where(Source.id == source_id, Source.org_id == org_id))).first()


async def occurrence(session, org_id, day, key):
    return (await session.exec(select(Source).where(Source.org_id == org_id,
        Source.execution_date == day, Source.occurrence_key == key).with_for_update())).first()


async def ensure_source(session, org_id, day, lesson):
    row = await occurrence(session, org_id, day, lesson['occurrence_key'])
    if row is None:
        row = Source(org_id=org_id, execution_date=day, occurrence_key=lesson['occurrence_key'],
            booking_id=lesson['booking_id'])
        session.add(row)
        await session.flush()
    elif row.booking_id != lesson['booking_id']:
        row.booking_id = lesson['booking_id']
        row.updated_at = utc_now()
        session.add(row)
    return row


async def pending_rows(session, org_id=None):
    statement = select(Source).where(Source.id.in_(pending_source_ids((TYPE_KEY,))))
    if org_id is not None:
        statement = statement.where(Source.org_id == org_id)
    return (await session.exec(statement.with_for_update())).all()
