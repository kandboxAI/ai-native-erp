"""周月检查公开业务入口。快照只追加，整改不回写源业务或历史评分。"""
import calendar
import logging
from datetime import date, timedelta
from uuid import UUID
from sqlalchemy.exc import IntegrityError
from app.auth.dependencies import require_plugin_enabled
from app.auth.scope_filters import ensure_org_access, resolve_effective_data_scope
from app.auth.repository import repository as auth_repository
from app.core.exceptions import AppException
from app.framework.db.session import get_session_context
from app.framework.db.tenant import get_tenant_schema
from app.framework.db.models import utc_now
from app.framework.datetime_local import local_now
from app.modules.file.service import (service as files, register_file_access, register_file_scene, DOCUMENT_MAX_BYTES)
from .teaching_check_repository import repository as repo, PREFIX, PENDING_EVALUATION_REASON
from .teaching_check_models import (EduTeachingCheckBatch as Batch, EduTeachingCheckSource as Source,
    EduTeachingCheckItem as Item, EduTeachingRectification as Task, EduTeachingRectificationEvent as Event)
from .teaching_check_sources import CheckOwner, collect, actual_lessons, resolve_items, SOURCES, RULE_VERSION
from .evaluation_support import notify
from .notification_content import notice_date, notice_time

logger = logging.getLogger(__name__)
SCENE = 'teaching_rectification_evidence'
BUSINESS = 'edu_eval_check_rectification_event'
register_file_scene(SCENE, kinds={'document', 'image'}, max_bytes=DOCUMENT_MAX_BYTES, max_count=10)

async def notify_event(session, task, event, user):
    """复用通知中心的幂等事件；登记失败不伪装送达，任务页始终保留真实状态。"""
    recipient = task.reviewer_user_id if event.action_code == 'submit' else task.owner_user_id
    names = await repo.names(session, [user.user_id])
    actor = names.get(user.user_id) or '处理人'
    action, instruction = {
        'assign': ('下达了教学整改任务', f'请在{notice_date(task.due_date)}前完成整改并提交。'),
        'submit': ('提交了教学整改结果', '请复核整改结果。'),
        'close': ('复核通过了教学整改任务', '整改任务已完成。'),
        'return': ('退回了教学整改任务', f'请查看复核意见，并在{notice_date(task.due_date)}前重新提交。'),
        'reopen': ('重新开启了教学整改任务', f'请在{notice_date(task.due_date)}前完成整改并提交。'),
    }.get(event.action_code, ('更新了教学整改任务', '请查看任务详情。'))
    result = await notify(session, scene_code='education.teaching_check', business_type='education_teaching_check',
        business_id=task.id, event_key=f'education.teaching_check:{task.id}:{event.version_no}', org_id=task.org_id,
        payload={'title': '教学整改待复核' if event.action_code == 'submit' else '教学整改处理通知',
            'content': f'{actor}于{notice_time(event.created_at)}{action}：{task.title_snapshot}。{instruction}',
            'redirect_url': '/education/teaching-checks'},
        recipients={'assignee': [recipient]}, created_by=user.user_id)
    return result is not None

def period_range(kind, day):
    if kind == 'week':
        start = day - timedelta(days=day.weekday())
        return start, start + timedelta(days=6)
    if kind == 'month':
        return day.replace(day=1), day.replace(day=calendar.monthrange(day.year, day.month)[1])
    raise AppException('请选择周检查或月检查', 422)

async def authorize(user, permission='view', org_id=None):
    await require_plugin_enabled('edu')(user)
    key = PREFIX + permission
    if key not in user.permissions or get_tenant_schema() != user.tenant_schema:
        raise AppException('无权操作周月教学检查', 403)
    scope = resolve_effective_data_scope(user, key)
    if permission in {'stats', 'manage', 'review'} and scope in {'self', 'related', 'department'}:
        raise AppException('此操作需要学校范围的教学检查授权，请联系管理员配置数据范围', 403)
    if org_id:
        ensure_org_access(user, org_id, key)

async def ready(session):
    if not await repo.ready(session):
        raise AppException('周月教学检查尚未完成数据库更新，请联系管理员升级EDU后重试', 409)

def serialized(row):
    return {k: (str(v) if isinstance(v, (UUID, date)) else v)
        for k, v in row.model_dump().items() if k != 'flex_form'}


def check_item_title(row, resolved_titles):
    if row.title_snapshot.endswith(' 考试场次'):
        return resolved_titles.get(row.business_key) or row.title_snapshot
    return row.title_snapshot


def missing_owner_message(owner):
    if owner.teacher_name:
        return '责任教师尚未关联账号，请先在教师管理中完成关联'
    return '无法从原业务确认唯一责任人，请核对教师、评课人或账号关联'

def task_item(row, user):
    today = local_now().date()
    return serialized(row) | {
        'is_overdue': row.due_date < today and row.status_code != 'closed',
        'can_submit': row.owner_user_id == user.user_id and PREFIX+'submit' in user.permissions and row.status_code in {'open', 'returned'},
        'can_review': row.reviewer_user_id == user.user_id and row.owner_user_id != user.user_id and PREFIX+'review' in user.permissions and row.status_code == 'submitted',
        'can_reopen': row.reviewer_user_id == user.user_id and row.owner_user_id != user.user_id and PREFIX+'review' in user.permissions and row.status_code == 'closed',
    }

def transition(task, payload, user, today):
    if payload.expected_version_no != task.version_no:
        raise AppException('任务已被其他人处理，请刷新后重试', 409)
    action = payload.action
    if action == 'submit':
        if task.owner_user_id != user.user_id or task.status_code not in {'open', 'returned'}:
            raise AppException('只有责任人可以提交待整改或已退回的任务', 409)
        task.status_code = 'submitted'
    else:
        if task.reviewer_user_id != user.user_id or task.owner_user_id == user.user_id:
            raise AppException('只有指定的独立复核人可以复核此任务', 403)
        expected = 'closed' if action == 'reopen' else 'submitted'
        if task.status_code != expected:
            raise AppException('任务状态已变化，请刷新后再处理', 409)
        task.status_code = {'close': 'closed', 'return': 'returned', 'reopen': 'open'}[action]
        if action in {'return', 'reopen'}:
            task.due_date = payload.due_date or today + timedelta(days=3 if action == 'return' else 7)
            if task.due_date < today:
                raise AppException('整改期限不能早于今天', 422)
    if action in {'submit', 'close'} and payload.due_date is not None:
        raise AppException('提交或关闭任务时不能更改整改期限', 422)
    if action != 'submit' and payload.attachment_ids:
        raise AppException('请在提交整改时上传证据；复核请填写意见', 422)
    task.version_no += 1
    task.updated_at, task.updated_by = utc_now(), user.user_id

class TeachingCheckService:
    async def options(self, user, org_id):
        org_id = org_id or user.org_id
        await authorize(user, 'view', org_id)
        async with get_session_context() as session:
            await ready(session)
            organizations = await repo.organizations(session, user)
            # 人员选择仅提供管理者；普通责任人只从任务详情看到任务中的姓名。
            if PREFIX+'manage' in user.permissions:
                await authorize(user, 'manage', org_id)
                users = await repo.users(session, org_id, participants_only=True)
            else:
                users = []
            reviewers, owners = [], []
            for row in users:
                grants = await auth_repository.get_grants(session, row.id)
                if PREFIX+'submit' in grants.permissions:
                    owners.append(str(row.id))
                if PREFIX+'review' in grants.permissions and grants.permission_scopes.get(PREFIX+'review', grants.data_scope_code) not in {'self', 'related', 'department'}:
                    reviewers.append(str(row.id))
        return {'org_id': str(org_id) if org_id else '', 'organizations': [{'id': str(r.id), 'name': r.org_name} for r in organizations], 'users': [{'id': str(r.id), 'name': r.display_name} for r in users if str(r.id) in owners or str(r.id) in reviewers],
            'reviewer_ids': reviewers, 'owner_ids': owners, 'sources': [{'key': k, 'name': v[0], 'rule': v[2]} for k, v in SOURCES.items() if k not in {"schedule", "exam"}]}

    async def generate(self, user, payload):
        await authorize(user, 'manage', payload.org_id)
        await authorize(user, 'stats', payload.org_id)
        start, end = period_range(payload.period, payload.day)
        cutoff = min(end, local_now().date() - timedelta(days=1))
        if cutoff < start:
            raise AppException('本周期尚无已结束日期，请选择之前的周或月份', 422)
        async with get_session_context() as session, session.begin():
            await ready(session)
            if not await repo.lock_org(session, payload.org_id):
                raise AppException('所属学校不存在或已停用', 404)
            batch = await repo.add(session, Batch(org_id=payload.org_id, period_code=payload.period,
                date_from=start, date_to=end, cutoff_date=cutoff, rule_version=RULE_VERSION,
                created_by=user.user_id, updated_by=user.user_id))
            try:
                async with session.begin_nested():
                    lessons = await actual_lessons(session, user, payload.org_id, start, cutoff)
            except Exception as exc:
                lessons = exc
            for key, (_, path, rule) in SOURCES.items():
                if key in {"schedule", "exam"}:
                    continue
                try:
                    async with session.begin_nested():
                        entries = await collect(session, user, payload.org_id, start, end if key == 'evaluation' else cutoff, key, lessons)
                        if len({e['business_key'] for e in entries}) != len(entries):
                            raise AppException('来源出现重复业务定位，请核对原业务', 409)
                    state = 'ready' if entries else 'not_applicable'
                    reason = rule if entries or key == 'schedule' else rule + ' 本周期没有适用的已发布应完成事项，不计分母。'
                except Exception as exc:
                    # savepoint回滚后继续其它来源；不泄露SQL和个人信息，不将故障伪装为缺项。
                    logger.warning('Teaching check source failed: %s batch=%s', key, batch.id)
                    detail = exc.message if isinstance(exc, AppException) else '该来源暂时无法读取，请联系管理员核对数据库更新和服务日志'
                    entries, state, reason = [], 'failed', f'取数失败：{detail}。本项未计算完成率；修复后可重新生成检查，原检查记录保留。'
                source = await repo.add(session, Source(org_id=payload.org_id, batch_id=batch.id,
                    source_key=key, status_code=state, expected_count=len(entries),
                    completed_count=sum(e['is_completed'] for e in entries), reason=reason,
                    created_by=user.user_id, updated_by=user.user_id))
                await repo.add_items(session, [Item(org_id=payload.org_id, source_id=source.id,
                    source_path=path, **entry, created_by=user.user_id, updated_by=user.user_id) for entry in entries])
        return await self.detail(user, batch.id)

    async def delete_batch(self, user, id):
        await authorize(user, 'manage')
        await authorize(user, 'stats')
        async with get_session_context() as session, session.begin():
            await ready(session)
            batch = await repo.batch(session, user, id)
            if batch is None:
                raise AppException('检查记录不存在或无权删除', 404)
            await authorize(user, 'manage', batch.org_id)
            if not await repo.lock_org(session, batch.org_id):
                raise AppException('所属学校不存在或已停用', 404)
            await repo.delete_period(session, batch)
        return {'deleted': True}

    async def batches(self, user, org_id, page, size, *, year_month=None, period=None):
        await authorize(user, 'stats', org_id)
        if period not in (None, 'week', 'month'):
            raise AppException('请选择周检查或月检查', 422)
        start = end = None
        if year_month:
            try:
                start = date.fromisoformat(year_month + '-01')
                end = start.replace(day=calendar.monthrange(start.year, start.month)[1])
            except (TypeError, ValueError) as exc:
                raise AppException('查询年月格式应为 YYYY-MM', 422) from exc
        async with get_session_context() as session:
            await ready(session)
            rows, total = await repo.batches(session, user, org_id, page, size,
                month_start=start, month_end=end, period=period)
            summaries = {r.id: {} for r in rows}
            for source in await repo.sources_for_batches(session, list(summaries)):
                if source.source_key in {"schedule", "exam"}:
                    continue
                summaries[source.batch_id][source.source_key] = {
                    'status_code': source.status_code,
                    'expected_count': source.expected_count,
                    'completed_count': source.completed_count,
                }
            return {'list': [serialized(r) | {'source_summary': summaries[r.id]} for r in rows], 'total': total}

    async def detail(self, user, id):
        await authorize(user, 'stats')
        async with get_session_context() as session:
            await ready(session)
            batch = await repo.batch(session, user, id)
            if batch is None:
                raise AppException('检查批次不存在或无权查看', 404)
            rows = await repo.sources(session, batch.id)
            results = []
            for row in rows:
                if row.source_key in {"schedule", "exam"}:
                    continue
                pending = await repo.pending_count(session, row)
                due_count = row.expected_count - pending
                results.append(serialized(row) | {
                    'source_name': SOURCES[row.source_key][0], 'pending_count': pending,
                    'missing_count': max(0, due_count-row.completed_count),
                    'completion_rate': round(100*row.completed_count/due_count, 1) if row.status_code == 'ready' and due_count else None})
            return serialized(batch) | {'sources': results}


    async def items(self, user, source_id, page, size, missing_only):
        await authorize(user, 'stats')
        async with get_session_context() as session:
            await ready(session)
            source = await repo.source(session, source_id)
            batch = await repo.batch(session, user, source.batch_id) if source else None
            if batch is None or batch.org_id != source.org_id:
                raise AppException('检查来源不存在或无权查看', 404)
            rows, total = await repo.items(session, source_id, source.org_id, page, size, missing_only)
            business_keys = [row.business_key for row in rows]
            tasks = await repo.existing_tasks(session, source.org_id, source.source_key, business_keys)
            unresolved = [row.business_key for row in rows if not row.is_completed and row.business_key not in tasks]
            owner_keys = business_keys if source.source_key == 'exam' else unresolved
            owners, titles = await resolve_items(session, user, source.org_id, source.source_key, owner_keys)
            ids = {owners[key].user_id for key in unresolved if key in owners and owners[key].user_id is not None}
            accounts = {account.id: account for account in await repo.users(
                session, source.org_id, user_ids=ids)} if ids else {}
            submitters = set()
            for id in accounts:
                grants = await auth_repository.get_grants(session, id)
                if PREFIX+'submit' in grants.permissions:
                    submitters.add(id)
            task_names = await repo.names(session, {task.owner_user_id for task in tasks.values()})
            result = []
            for row in rows:
                task = tasks.get(row.business_key)
                owner = owners.get(row.business_key, CheckOwner())
                owner_id = task.owner_user_id if task else owner.user_id
                account = accounts.get(owner_id)
                error = None
                if not task and not row.is_completed:
                    if owner_id is None:
                        error = missing_owner_message(owner)
                    elif account is None:
                        error = '责任人账号已停用或无权访问本学校'
                    elif owner_id not in submitters:
                        error = '责任人缺少提交整改权限，请先授权'
                result.append(serialized(row) | {
                    'display_title': check_item_title(row, titles),
                    'is_pending': row.reason == PENDING_EVALUATION_REASON,
                    'task_id': str(task.id) if task else None,
                    'owner_user_id': str(owner_id) if owner_id else None,
                    'owner_name': task_names.get(owner_id) if task else account.display_name if account else owner.teacher_name,
                    'owner_error': error,
                })
            return {'list': result, 'total': total}

    async def create_task(self, user, payload):
        await authorize(user, 'manage')
        await authorize(user, 'stats')
        try:
            async with get_session_context() as session, session.begin():
                await ready(session)
                pair = await repo.item_source(session, payload.item_id)
                if pair is None:
                    raise AppException('检查缺项不存在', 404)
                item, source = pair
                await authorize(user, 'manage', item.org_id)
                batch = await repo.batch(session, user, source.batch_id)
                if batch is None or batch.org_id != source.org_id or source.org_id != item.org_id:
                    raise AppException('无权查看此检查缺项', 403)
                await repo.lock_org(session, item.org_id)
                if item.reason == PENDING_EVALUATION_REASON:
                    raise AppException('该安排尚未到检查日期，不能提前派发整改；到期后请刷新检查', 409)
                if item.is_completed or source.status_code != 'ready':
                    raise AppException('只能对人工确认的未完成事项派整改任务，取数失败或不适用不能派单', 409)
                existing = await repo.existing_task(session, item.org_id, source.source_key, item.business_key)
                if existing:
                    return task_item(existing, user) | {'already_exists': True}
                owners, titles = await resolve_items(session, user, item.org_id, source.source_key, [item.business_key])
                owner = owners.get(item.business_key, CheckOwner())
                owner_id = owner.user_id
                if owner_id is None:
                    raise AppException(missing_owner_message(owner), 422)
                if payload.owner_user_id is not None and payload.owner_user_id != owner_id:
                    raise AppException('原业务的整改责任人已变化，请刷新检查明细后重新派单', 409)
                if owner_id == payload.reviewer_user_id:
                    raise AppException('责任人与复核人不能是同一个人', 422)
                users = {r.id for r in await repo.users(
                    session, item.org_id, user_ids={owner_id, payload.reviewer_user_id},
                )}
                if owner_id not in users:
                    raise AppException('责任人账号已停用或无权访问本学校，请核对原业务账号', 422)
                if payload.reviewer_user_id not in users:
                    raise AppException('复核人必须为本学校可用账号', 422)
                for id, permission in ((owner_id, 'submit'), (payload.reviewer_user_id, 'review')):
                    grants = await auth_repository.get_grants(session, id)
                    if PREFIX+permission not in grants.permissions or (permission == 'review' and grants.permission_scopes.get(PREFIX+'review', grants.data_scope_code) in {'self', 'related', 'department'}):
                        raise AppException('所选责任人缺少提交权限，或复核人缺少学校范围复核权限，请先授权', 422)
                due = payload.due_date or local_now().date()+timedelta(days=7)
                if due < local_now().date():
                    raise AppException('整改期限不能早于今天', 422)
                task = await repo.add(session, Task(org_id=item.org_id, item_id=item.id, source_key=source.source_key,
                    business_key=item.business_key, title_snapshot=check_item_title(item, titles), owner_user_id=owner_id,
                    reviewer_user_id=payload.reviewer_user_id, due_date=due, status_code='open', version_no=1,
                    created_by=user.user_id, updated_by=user.user_id))
                event = await repo.add(session, Event(org_id=task.org_id, task_id=task.id, version_no=1,
                    action_code='assign', note=payload.reason, due_date_snapshot=due, created_by=user.user_id))
                registered = await notify_event(session, task, event, user)
                return task_item(task, user) | {'notice_registered': registered}
        except IntegrityError:
            raise AppException('该缺项已由其他人派单，请刷新整改任务列表', 409) from None

    async def tasks(self, user, org_id, page, size, status):
        await authorize(user, 'view', org_id)
        async with get_session_context() as session:
            await ready(session)
            rows, total = await repo.tasks(session, user, org_id, page, size, status)
            names = await repo.names(session, {r.owner_user_id for r in rows} | {r.reviewer_user_id for r in rows})
            return {'list': [task_item(r, user) | {'owner_name': names.get(r.owner_user_id, '原责任人'),
                'reviewer_name': names.get(r.reviewer_user_id, '原复核人')} for r in rows], 'total': total}

    async def task(self, user, id):
        await authorize(user)
        async with get_session_context() as session:
            await ready(session)
            task = await repo.task(session, user, id)
            if not task:
                raise AppException('整改任务不存在或无权查看', 404)
            events = await repo.events(session, task)
            attachments = await files.items_for_business(session, BUSINESS, [e.id for e in events], scene_code=SCENE)
            names = await repo.names(session, {task.owner_user_id, task.reviewer_user_id} | {e.created_by for e in events if e.created_by})
            return task_item(task, user) | {'owner_name': names.get(task.owner_user_id, '原责任人'),
                'reviewer_name': names.get(task.reviewer_user_id, '原复核人'),
                'events': [serialized(e) | {'actor_name': names.get(e.created_by, '原处理人'), 'attachments': attachments.get(e.id, [])} for e in events]}

    async def action(self, user, id, payload):
        permission = 'submit' if payload.action == 'submit' else 'review'
        await authorize(user)
        await authorize(user, permission)
        async with get_session_context() as session, session.begin():
            await ready(session)
            task = await repo.task(session, user, id, lock=True, permission=permission)
            if task is None:
                raise AppException('整改任务不存在或无权处理', 404)
            await authorize(user, permission, task.org_id)
            transition(task, payload, user, local_now().date())
            await repo.add(session, task)
            event = await repo.add(session, Event(org_id=task.org_id, task_id=task.id, version_no=task.version_no,
                action_code=payload.action, note=payload.note, due_date_snapshot=task.due_date, created_by=user.user_id))
            if payload.attachment_ids:
                await files.bind(session, payload.attachment_ids, user=user, org_id=task.org_id,
                    scene_code=SCENE, business_type_code=BUSINESS, business_id=event.id)
            registered = await notify_event(session, task, event, user)
        return (await self.task(user, id)) | {'notice_registered': registered}

service = TeachingCheckService()

async def can_read_evidence(session, user, event_id):
    await authorize(user)
    return bool(await repo.event_task(session, event_id, user))

register_file_access(BUSINESS, can_read_evidence)
