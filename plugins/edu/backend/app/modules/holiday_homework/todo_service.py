"""假期作业每日学生待办；不发送配套通知。"""
from urllib.parse import urlencode
from app.core.exceptions import AppException
from app.framework.datetime_local import local_now
from app.framework.db.session import get_session_context
from app.modules.notification_center.repository import repository as accounts
from app.modules.todo import lifecycle_service as lifecycle
from . import todo_repository as repo
from .service import cutoff

TABLES = ('edu_res_holiday_task', 'edu_res_holiday_homework_batch', 'edu_res_holiday_homework_class',
    'edu_res_holiday_homework_submission', 'sys_todo', 'sys_todo_assignee')


async def sync_batch(session, batch, *, now=None, actor_id=None, force=False, user=None):
    """调用者先锁住批次，与布置修改和三类上传共用锁序。"""
    now = now or local_now()
    await repo.ensure_today(session, batch, now, actor_id, user)
    rows = await repo.for_sync(session, batch, now, force=force, user=user)
    active_users = await accounts.active_user_ids(session, [row[2] for row in rows if row[2]])
    for task, _, user_id, eligible, submitted in rows:
        active = eligible and not submitted
        # 每日截止时间沿用作业配置，过期后的展示复用统一待办规则。
        await lifecycle.sync_source(session, type_key=repo.TYPE, row=task, active=active,
            user_ids={user_id} if user_id in active_users else set(),
            title=f'{batch.title} · {task.homework_date:%m-%d}作业',
            summary=f'{task.homework_date} 的假期作业待上传，每日 {batch.deadline} 截止。',
            actor_id=actor_id, arrived_at=task.created_at, due_at=cutoff(batch, task.homework_date),
            completion_status='completed' if eligible and submitted else 'cancelled')


async def complete_submission(session, batch, student_id, day, actor_id):
    task = await repo.for_submission(session, batch.id, student_id, day)
    if task is None:
        return
    await lifecycle.sync_source(session, type_key=repo.TYPE, row=task, active=False, user_ids=set(),
        title=batch.title, summary='', actor_id=actor_id)


async def sources(session, user):
    return repo.sources(user, local_now())


async def present(session, todo, user):
    result = await repo.read(session, todo.source_id, user, local_now())
    if result is None:
        return None
    task, batch, _, _, _ = result
    query = urlencode({'batch_id': batch.id, 'student_id': task.student_id, 'date': task.homework_date})
    return {'summary': f'{task.homework_date} · 每日 {batch.deadline} 截止，请上传作业照片。',
        'targets': {'miniapp': f'/pages/holiday-checkin/index?{query}'}, 'open_miniapp_directly': True}


async def execute(*args):
    raise AppException('请上传对应日期的假期作业照片完成待办', 409)


async def prepare(session, user):
    if not await lifecycle.tables_available(session, *TABLES):
        return
    now = local_now()
    batch_ids = await repo.batch_ids(session, now, user)
    for batch_id in batch_ids:
        batch = await repo.lock_batch(session, batch_id)
        if batch:
            await sync_batch(session, batch, now=now, user=user)
    if batch_ids:
        await session.commit()


async def synchronize():
    now = local_now()
    async with get_session_context() as session:
        if not await lifecycle.tables_available(session, *TABLES):
            return
        batch_ids = await repo.batch_ids(session, now)
    for batch_id in batch_ids:
        async with get_session_context() as session:
            batch = await repo.lock_batch(session, batch_id)
            if batch:
                await sync_batch(session, batch, now=now)
                await session.commit()
