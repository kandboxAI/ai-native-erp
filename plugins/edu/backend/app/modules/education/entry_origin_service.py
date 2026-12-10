"""同租户事务内显式登记/读取首次来源；不批准课表、不推断旧历史。"""

from dataclasses import dataclass
from datetime import date, timedelta
from uuid import UUID

from sqlalchemy import false
from sqlalchemy.exc import IntegrityError

from app.auth.dependencies import require_plugin_enabled
from app.auth.scope_filters import ensure_org_access, table_scope_condition
from app.core.exceptions import AppException
from app.framework.db.tenant import get_tenant_schema

from .entry_origin_models import EduScheduleEntryOrigin
from .entry_origin_repository import repository
from .models import EduCourseOffering, EduScheduleEntry, EduSchedulePlan, EduTerm
from .occurrence_identity_domain import EntryAnchor, EntryOriginMapping

READ_PERMISSION = "education:schedule:view"
WRITE_PERMISSION = "education:update"
MAX_ORIGINS = 121


class EntryOriginError(AppException):
    def __init__(self, message, status_code, reason_key):
        super().__init__(message, status_code)
        self.reason_key = reason_key


@dataclass(frozen=True)
class OriginInheritance:
    planned_date: date
    source_entry_id: UUID
    source_planned_date: date


def _invalid():
    return EntryOriginError("请提供真实条目UUID和明确的教学模板日期", 422, "invalid_payload")


def _unavailable():
    return EntryOriginError("课次来源不存在或无权访问", 404, "source_unavailable")


def _not_ready():
    return EntryOriginError("首次来源未就绪，请核对显式来源及同组织学期和开课", 409, "source_not_ready")


def _overlap():
    return EntryOriginError("首次来源存在冲突，不能覆盖或重复使用同版首次锚", 409, "overlap")


async def _authorize(user, permission, org_id, entry_id):
    await require_plugin_enabled("edu")(user)
    if (permission not in user.permissions or get_tenant_schema() != user.tenant_schema
            or not isinstance(user.user_id, UUID)):
        raise EntryOriginError("无权访问课次来源", 403, "permission_denied")
    if not all(isinstance(value, UUID) for value in (org_id, entry_id)):
        raise _invalid()
    try:
        for model in (EduScheduleEntryOrigin, EduScheduleEntry, EduSchedulePlan, EduTerm, EduCourseOffering):
            condition = table_scope_condition(model, user, permission)
            if condition is not None and condition.compare(false()):
                raise EntryOriginError("课次来源数据范围不支持本操作", 403, "permission_denied")
    except AppException as exc:
        raise EntryOriginError("课次来源数据范围不支持本操作", 403, "permission_denied") from exc
    try:
        ensure_org_access(user, org_id, permission)
    except AppException as exc:
        raise _unavailable() from exc


async def _context(session, user, permission, org_id, entry_id, day, *, lock=False):
    if not isinstance(entry_id, UUID) or type(day) is not date:
        raise _invalid()
    row = await repository.context(session, user, permission, org_id, entry_id, lock=lock)
    if row is None:
        raise _unavailable()
    if row.term_id != row.offering_term_id or not row.start_date <= day <= row.end_date:
        raise _not_ready()
    return row


async def _read(session, user, permission, org_id, entry_id, day, *, lock=False):
    context = await _context(session, user, permission, org_id, entry_id, day, lock=lock)
    row = await repository.origin(session, user, permission, org_id, entry_id, day, lock=lock)
    if row is None:
        raise _not_ready()
    root_context = await _context(session, user, permission, org_id,
                                  row.origin_entry_id, row.origin_date, lock=lock)
    root = await repository.origin(session, user, permission, org_id,
                                   row.origin_entry_id, row.origin_date, lock=lock)
    if (row.plan_id != context.plan_id or root is None or root.plan_id != root_context.plan_id
            or (root.entry_id, root.planned_date) != (root.origin_entry_id, root.origin_date)
            or context.term_id != root_context.term_id
            or context.offering_id != root_context.offering_id):
        raise _not_ready()
    return EntryOriginMapping(entry_id, day, EntryAnchor(row.origin_entry_id, row.origin_date)), context


async def read_entry_origin(session, *, current_user, org_id: UUID, entry_id: UUID,
                            planned_date: date) -> EntryOriginMapping:
    """仅返回已持久化且可见的直接根，不flush、不补写；日期始终为模板日。"""
    await _authorize(current_user, READ_PERMISSION, org_id, entry_id)
    with session.no_autoflush:
        result, _ = await _read(session, current_user, READ_PERMISSION, org_id, entry_id, planned_date)
    return result


async def read_entry_origins_batch(session, *, current_user, org_id: UUID,
                                   entry_ids: tuple[UUID, ...]):
    """冻结用有界批读；逐行验证真实直接根，绝不按课程推断来源。"""
    if (not isinstance(entry_ids, tuple) or not 1 <= len(entry_ids) <= 2000
            or any(not isinstance(value, UUID) for value in entry_ids)):
        raise _invalid()
    user, permission = current_user, READ_PERMISSION
    # All IDs share the same verified tenant/org/permission; actual row-level
    # visibility remains enforced by each scoped batch SQL below.
    await _authorize(user, permission, org_id, entry_ids[0])

    async def load(ids, *, origins=False, lock=False):
        result = []
        ordered = sorted(set(ids), key=lambda value: value.int)
        for offset in range(0, len(ordered), 400):
            batch = tuple(ordered[offset:offset + 400])
            if origins:
                rows = await repository.origins(session, user, permission, org_id, batch,
                    limit=100001, lock=lock)
            else:
                rows = await repository.contexts(session, user, permission, org_id, batch)
            result.extend(rows)
            if len(result) > 100000:
                raise EntryOriginError('首次来源超过单次处理上限', 409, 'source_limit_exceeded')
        return result

    with session.no_autoflush:
        contexts = {r.entry_id: r for r in await load(entry_ids)}
        if len(contexts) != len(set(entry_ids)):
            raise _unavailable()
        stored = await load(entry_ids, origins=True, lock=True)
        roots = {r.origin_entry_id for r in stored}
        root_contexts = dict(contexts)
        root_contexts.update({r.entry_id: r for r in await load(roots - contexts.keys())})
        root_rows = {(r.entry_id, r.planned_date): r for r in stored}
        root_rows.update({(r.entry_id, r.planned_date): r
                          for r in await load(roots - contexts.keys(), origins=True)})
        result = {}
        for row in stored:
            context = contexts[row.entry_id]
            root_context = root_contexts.get(row.origin_entry_id)
            root = root_rows.get((row.origin_entry_id, row.origin_date))
            if root_context is None:
                raise _unavailable()
            if (context.term_id != context.offering_term_id
                    or not context.start_date <= row.planned_date <= context.end_date
                    or root_context.term_id != root_context.offering_term_id
                    or not root_context.start_date <= row.origin_date <= root_context.end_date
                    or row.plan_id != context.plan_id or root is None
                    or root.plan_id != root_context.plan_id
                    or (root.entry_id, root.planned_date) != (root.origin_entry_id, root.origin_date)
                    or context.term_id != root_context.term_id
                    or context.offering_id != root_context.offering_id):
                raise _not_ready()
            result[(row.entry_id, row.planned_date)] = (
                row, EntryOriginMapping(row.entry_id, row.planned_date,
                    EntryAnchor(row.origin_entry_id, row.origin_date)),
            )
    return result


async def register_new_entry_origins(session, *, current_user, org_id: UUID, entry_id: UUID,
                                     planned_dates: tuple[date, ...]) -> tuple[EntryOriginMapping, ...]:
    """明确声明新教学安排的首次锚；不证明该条目过去已有此来源。"""
    return await _register(session, current_user, org_id, entry_id, planned_dates, inherit=False)


async def inherit_entry_origins(session, *, current_user, org_id: UUID, entry_id: UUID,
                                sources: tuple[OriginInheritance, ...]) -> tuple[EntryOriginMapping, ...]:
    """登记明确旧新日期对应；再复制仍解析已存直接根，缺证不回退新锚。"""
    return await _register(session, current_user, org_id, entry_id, sources, inherit=True)


async def _register(session, user, org_id, entry_id, inputs, *, inherit, permission=WRITE_PERMISSION):
    # The caller owns this whole action's transaction. Failure rolls it back;
    # success flushes but never commits, including idempotent retries.
    try:
        await _authorize(user, permission, org_id, entry_id)
        # The owner must flush its draft edits first, inside this same transaction.
        # Otherwise our final flush could persist an unvalidated pending change.
        if session.new or session.dirty or session.deleted:
            raise EntryOriginError("请先在当前事务保存草稿修改，再登记来源", 409, "source_not_ready")
        if not isinstance(inputs, tuple) or not 1 <= len(inputs) <= MAX_ORIGINS:
            raise _invalid()
        if inherit and any(not isinstance(item, OriginInheritance) for item in inputs):
            raise _invalid()
        days = tuple(item.planned_date for item in inputs) if inherit else inputs
        if any(type(day) is not date for day in days):
            raise _invalid()
        if len(set(days)) != len(days):
            raise _overlap()
        rows, results, anchors = [], [], set()
        with session.no_autoflush:
            # A new batch uses one stored context and one existing-origin read,
            # rather than two SQL round trips for every teaching template day.
            new_context = None if inherit else await _context(
                session, user, permission, org_id, entry_id, days[0], lock=True)
            existing_rows = {} if inherit else {
                r.planned_date: r for r in await repository.origins(
                    session, user, permission, org_id, (entry_id,), lock=True)
            }
            for item, day in zip(inputs, days):
                target = new_context or await _context(session, user, permission, org_id, entry_id, day, lock=True)
                if not target.start_date <= day <= target.end_date:
                    raise _not_ready()
                if (target.status_code != "draft" or target.published_at is not None
                        or target.published_by is not None or target.is_current):
                    raise _not_ready()
                if inherit:
                    source, source_context = await _read(
                        session, user, permission, org_id, item.source_entry_id,
                        item.source_planned_date, lock=True,
                    )
                    if (source_context.plan_id == target.plan_id
                            or source_context.term_id != target.term_id
                            or source_context.offering_id != target.offering_id):
                        raise _not_ready()
                    anchor = source.origin
                else:
                    anchor = EntryAnchor(entry_id, day)
                if anchor in anchors:
                    raise _overlap()
                anchors.add(anchor)
                existing = (await repository.origin(session, user, permission, org_id, entry_id, day, lock=True)
                            if inherit else existing_rows.get(day))
                if existing is not None:
                    old, _ = await _read(session, user, permission, org_id, entry_id, day, lock=True)
                    if old.origin != anchor:
                        raise _overlap()
                else:
                    rows.append(EduScheduleEntryOrigin(
                        org_id=org_id, plan_id=target.plan_id, entry_id=entry_id, planned_date=day,
                        origin_entry_id=anchor.origin_entry_id, origin_date=anchor.origin_date,
                        created_by=user.user_id, updated_by=user.user_id,
                    ))
                results.append(EntryOriginMapping(entry_id, day, anchor))
        if rows:
            await repository.add(session, rows)
        return tuple(results)
    except IntegrityError as exc:
        await session.rollback()
        raise _overlap() from exc
    except Exception:
        await session.rollback()
        raise


async def prepare_plan_origins(session,user,org_id,plan_id,*,for_publication=False):
    """只有明确声明全新教学安排的写动作才登记新锚；不查询时自动补历史。"""
    from .schedule_snapshot_service import _authorize, READ, WRITE
    from . import schedule_lifecycle_service as lifecycle
    from .schedule_snapshot_repository import repository as source_repo
    from .models import EduSchedulePlan,EduScheduleEntry,EduTerm,EduTimeSlot
    from .entry_origin_repository import repository as origin_repo
    from .entry_origin_service import register_new_entry_origins
    from .weekly_occurrence_domain import WeeklyEntry,WeeklySlot,expand_weekly_entry
    await _authorize(user,org_id,(READ,WRITE) if for_publication else (READ,WRITE,'education:update'))
    plans=await source_repo.rows(session,user,(READ,WRITE),org_id,EduSchedulePlan,equals={'id':plan_id})
    if len(plans)!=1:
        raise lifecycle.ScheduleLifecycleError('课表不存在',404)
    plan=plans[0]
    if plan.status_code!='draft' or plan.is_current or plan.published_at is not None or plan.published_by is not None:
        raise lifecycle.ScheduleLifecycleError('不能为旧发布课表补造新首次来源')
    terms=await source_repo.rows(session,user,(READ,),org_id,EduTerm,equals={'id':plan.term_id})
    if len(terms)!=1 or (terms[0].end_date-terms[0].start_date).days>=366:
        raise lifecycle.ScheduleLifecycleError('学期范围未就绪')
    term=terms[0]
    entries=await source_repo.rows(session,user,(READ,),org_id,EduScheduleEntry,equals={'plan_id':plan.id},limit=2001)
    slots=await source_repo.rows(session,user,(READ,),org_id,EduTimeSlot,
        equals={'is_active':True,'is_schedulable':True},limit=201)
    if len(entries)>2000 or len(slots)>200:
        raise lifecycle.ScheduleLifecycleError('来源数量超过单次处理上限')
    weekly_slots=tuple(WeeklySlot(s.id,s.sort_no,s.start_time,s.end_time,s.is_schedulable,s.is_teaching) for s in slots)
    existing = set()
    for offset in range(0, len(entries), 400):
        stored = await origin_repo.origins(session,user,READ,org_id,
            tuple(e.id for e in entries[offset:offset+400]),limit=100001)
        existing.update((r.entry_id,r.planned_date) for r in stored)
        if len(existing)>100000:
            raise lifecycle.ScheduleLifecycleError('来源数量超过单次处理上限')
    for entry in entries:
        missing=[]
        for offset in range(0,(term.end_date-term.start_date).days+1,121):
            left=term.start_date+timedelta(days=offset)
            right=left+timedelta(days=min(120,(term.end_date-left).days))
            candidates=expand_weekly_entry(term_start=term.start_date,term_end=term.end_date,
                date_from=left,date_to=right,entry=WeeklyEntry(entry.id,entry.weekday,entry.week_pattern_code,
                entry.start_slot_id,entry.consecutive_periods),slots=weekly_slots)
            for candidate in candidates:
                if (entry.id,candidate.candidate_date) not in existing:
                    missing.append(candidate.candidate_date)
        if missing:
            if for_publication:
                # Publishing owns creation of future teaching identities; it
                # does not grant general education CRUD or rewrite old roots.
                await _register(session,user,org_id,entry.id,tuple(missing),inherit=False,permission=WRITE)
            else:
                await register_new_entry_origins(session,current_user=user,org_id=org_id,entry_id=entry.id,
                    planned_dates=tuple(missing))
