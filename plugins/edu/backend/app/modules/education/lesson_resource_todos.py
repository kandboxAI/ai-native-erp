"""当日实际任课教师的资源确认待办；不复制确认或维修状态机。"""
from urllib.parse import urlencode

from app.core.exceptions import AppException
from app.framework.datetime_local import local_now
from app.framework.db.session import get_session_context
from app.modules.todo import lifecycle_service as lifecycle
from app.modules.todo.registry import TodoType
from app.modules.todo.targets import authorized_web_target
from . import lesson_resource_service as resources
from . import lesson_resource_todo_repository as repo
from .lesson_resource_models import EduResLessonTodo as Source


async def pending(session, user, *, org_id=None):
    if resources.CONFIRM not in user.permissions or not await lifecycle.tables_available(session, Source.__tablename__):
        return None, {}
    from .teacher_lesson_calendar_service import resolve_teaching_actor
    try:
        teacher, _ = await resolve_teaching_actor(session, user, resources.CONFIRM)
    except AppException as error:
        if error.status_code not in (403, 404, 409):
            raise
        return None, {}
    day = local_now().date()
    if org_id is not None and teacher.org_id != org_id:
        return None, {}
    result = await resources.workspace(session, user, teacher.org_id, day)
    return teacher.org_id, {row['occurrence_key']: row for row in result['lessons']
        if row['can_confirm'] and row['check_status'] != 'ready'}


async def current(session, user):
    key = ('lesson_resource_todos', user.user_id, local_now().date())
    if key not in session.info:
        session.info[key] = await pending(session, user)
    return session.info[key]


async def sources(session, user):
    org_id, rows = await current(session, user)
    return await repo.source_ids(session, org_id, local_now().date(), list(rows)) if rows else []


def title(row):
    return f"{row['course_name']} · {'资源异常' if row['check_status'] == 'shortage' else '课前待确认'}"


async def present(session, todo, user):
    org_id, rows = await current(session, user)
    if org_id != todo.org_id:
        return None
    source = await repo.get(session, todo.source_id, todo.org_id)
    row = rows.get(source.occurrence_key) if source and source.execution_date == local_now().date() else None
    if row is None:
        return None
    query = urlencode({'day': source.execution_date.isoformat(), 'occurrence_key': source.occurrence_key})
    targets = {'miniapp': f'/pages/lesson-resource-detail/index?{query}'}
    web = await authorized_web_target(session, user, repo.TYPE_KEY, source.id)
    if web:
        targets['web'] = f'{web}&{query}'
    return {'title': title(row), 'summary': f"{row['class_name']} · {row['room_name']} · {row['starts_at']:%H:%M}",
        'priority_summary': '本人当日课程的课前资源确认；存在资源异常时需现场核实。',
        'targets': targets, 'open_miniapp_directly': True,
        'web_unavailable_reason': '' if web else '当前账号未获授权的管理端课程资源入口，请从小程序办理。'}


async def execute(*_):
    raise AppException('请进入课程资源页面核实并提交确认', 409)


TODO_TYPES = [TodoType(repo.TYPE_KEY, '课程资源确认', present, execute, sources)]


async def sync(session, org_id=None):
    from .action_todo_repository import ready_and_lock
    # 业务变更必须等到同一把同步锁，不能因补漏任务正运行而跳过即时更新。
    if not await ready_and_lock(session, repo.TYPE_KEY, (Source.__tablename__,), wait=org_id is not None) or not await resources.repo.ready(session):
        return
    day = local_now().date()
    active = {}
    for user in (await lifecycle.recipient_contexts(session)).values():
        if 'edu' not in user.enabled_plugin_keys:
            continue
        source_org, rows = await pending(session, user, org_id=org_id) if org_id is not None else await pending(session, user)
        for key, lesson in rows.items():
            record = active.setdefault((source_org, key), (lesson, set()))
            record[1].add(user.user_id)
    seen = set()
    for (source_org, _), (lesson, users) in active.items():
        row = await repo.ensure_source(session, source_org, day, lesson)
        seen.add(row.id)
        await lifecycle.sync_source(session, type_key=repo.TYPE_KEY, row=row, active=True, user_ids=users,
            title=title(lesson), summary='请进入课程资源页面确认现场设备及资源情况。')
    for row in await repo.pending_rows(session, org_id):
        if row.id not in seen:
            await lifecycle.sync_source(session, type_key=repo.TYPE_KEY, row=row, active=False, user_ids=set(),
                title='', summary='', completion_status='cancelled')


async def finish_confirmation(session, user, body, status_code):
    if status_code != 'ready':
        await changed(session, body.org_id)
        return
    if not await lifecycle.tables_available(session, Source.__tablename__):
        return
    from .action_todo_repository import ready_and_lock
    if not await ready_and_lock(session, repo.TYPE_KEY, (Source.__tablename__,), wait=True):
        return
    source = await repo.occurrence(session, body.org_id, body.day, body.occurrence_key)
    if source:
        await lifecycle.sync_source(session, type_key=repo.TYPE_KEY, row=source, active=False, user_ids=set(),
            title='', summary='', actor_id=user.user_id)


async def changed(session, org_id):
    """在业务事务提交前同步；先落下资源状态时间戳，再复核当天实际课次。"""
    if not await lifecycle.tables_available(session, Source.__tablename__):
        return
    await session.flush()
    for key in list(session.info):
        if isinstance(key, tuple) and key[0] == 'lesson_resource_todos':
            del session.info[key]
    await sync(session, org_id)


async def synchronize():
    async with get_session_context() as session, session.begin():
        await sync(session)
