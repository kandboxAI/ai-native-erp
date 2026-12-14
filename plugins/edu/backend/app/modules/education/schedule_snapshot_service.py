"""从真实源创建不可覆盖课表快照；无审批、旧发布回退或自动来源补证。"""

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy.exc import IntegrityError

from app.auth.dependencies import require_plugin_enabled
from app.auth.scope_filters import ensure_org_access, resolve_effective_data_scope
from app.core.exceptions import AppException
from app.framework.db.tenant import get_tenant_schema

from .models import (
    EduAcademicYear, EduClass, EduClassMajor, EduCourse, EduCourseOffering, EduMajor,
    EduOfferingTeacher, EduRoom, EduScheduleEntry, EduSchedulePlan, EduTeacher, EduTerm, EduTimeSlot,
)
from .entry_origin_models import EduScheduleEntryOrigin
from .entry_origin_service import read_entry_origins_batch
from .occurrence_time_domain import localize_weekly_candidate
from .weekly_occurrence_domain import WeeklyEntry, WeeklySlot, expand_weekly_entry
from .schedule_source_models import EduSchedulePlanApproval, EduSchedulePlanRevision
from .schedule_snapshot_models import (
    EduSchedulePlanSnapshot, EduScheduleEntrySnapshot, EduScheduleSlotSnapshot,
    EduScheduleTeacherSnapshot, EduScheduleOriginSnapshot,
)
from .schedule_snapshot_repository import repository, SNAPSHOT_MODELS

READ = 'education:schedule:view'
WRITE = 'education:schedule:publish'
MAX_ENTRIES, MAX_SLOTS, MAX_ROWS, MAX_DAYS = 2000, 200, 100000, 366


class ScheduleSnapshotError(AppException):
    def __init__(self, message, status_code=409, reason_key='source_not_ready'):
        super().__init__(message, status_code)
        self.reason_key = reason_key


@dataclass(frozen=True)
class FrozenSnapshotRow:
    """只有不可变标量，无ORM、人员档案、审计人或flex_form。"""

    values: tuple

    def get(self, name):
        return dict(self.values)[name]


@dataclass(frozen=True)
class SchedulePlanSnapshot:
    header: FrozenSnapshotRow
    revision: FrozenSnapshotRow
    entries: tuple[FrozenSnapshotRow, ...]
    slots: tuple[FrozenSnapshotRow, ...]
    teachers: tuple[FrozenSnapshotRow, ...]
    origins: tuple[FrozenSnapshotRow, ...]


def _error(message='课表冻结来源不完整或已变化，请核对后重新提交'):
    return ScheduleSnapshotError(message)


def _frozen(row):
    return FrozenSnapshotRow(tuple(row._mapping.items()))


async def _authorize(user, org_id, permissions):
    await require_plugin_enabled('edu')(user)
    if (get_tenant_schema() != user.tenant_schema or not isinstance(user.user_id, UUID)
            or not isinstance(org_id, UUID)):
        raise ScheduleSnapshotError('课表冻结租户、组织或身份无效', 403, 'permission_denied')
    for permission in permissions:
        from .teacher_lesson_calendar_service import owns_calendar_read, school_calendar_read
        if owns_calendar_read(user,org_id,(permission,)) or school_calendar_read(user,org_id,permissions):
            continue
        if (permission not in user.permissions
                or resolve_effective_data_scope(user, permission) not in {'all', 'organization'}):
            raise ScheduleSnapshotError('完整课表冻结需要对应组织完整数据范围', 403, 'permission_denied')
        ensure_org_access(user, org_id, permission)


async def _rows(session, user, permissions, org_id, model, *, limit=MAX_ROWS, **kwargs):
    rows = await repository.rows(session, user, permissions, org_id, model, limit=limit + 1, **kwargs)
    if len(rows) > limit:
        raise ScheduleSnapshotError('课表冻结内容超过单次处理上限', 409, 'snapshot_limit_exceeded')
    return rows


async def _one(session, user, permissions, org_id, model, row_id, *, lock=True):
    from .teacher_lesson_calendar_service import owns_calendar_read
    if owns_calendar_read(user, org_id, permissions):
        lock = False
    rows = await _rows(session, user, permissions, org_id, model, equals={'id': row_id}, lock=lock)
    if len(rows) != 1:
        raise ScheduleSnapshotError('课表冻结引用不存在或无权访问', 404, 'source_unavailable')
    return rows[0]


async def _sources(session, user, permissions, org_id, plan_id, school_timezone):
    """源图中不含今天日期；所有关联按真实组织及权限检查。"""
    cache = {}
    async def source_one(model, row_id):
        key = (model, row_id)
        if key not in cache:
            cache[key] = await _one(session, user, permissions, org_id, model, row_id)
        return cache[key]

    plan = await source_one(EduSchedulePlan, plan_id)
    if (plan.status_code != 'draft' or plan.published_at is not None
            or plan.published_by is not None or plan.is_current):
        raise _error('只能冻结尚未发布的真实草稿课表')
    term = await source_one(EduTerm, plan.term_id)
    year = await source_one(EduAcademicYear, term.academic_year_id)
    if (not term.is_active or not year.start_date <= term.start_date <= term.end_date <= year.end_date
            or (term.end_date - term.start_date).days >= MAX_DAYS):
        raise _error('学期范围无效或超过冻结处理上限')
    entries = await _rows(session, user, permissions, org_id, EduScheduleEntry,
                          equals={'plan_id': plan_id}, limit=MAX_ENTRIES)
    # 历史导入的自习位置由巡视展示层承接，不伪装成正式授课课次。
    from .self_study_rule import is_self_study
    teaching_entries = []
    for entry in entries:
        if entry.source_code in {'import', 'historical_import'}:
            offering = await source_one(EduCourseOffering, entry.offering_id)
            if is_self_study(await source_one(EduCourse, offering.course_id)):
                continue
        teaching_entries.append(entry)
    entries = teaching_entries
    # Freeze the complete schedulable sequence, including non-teaching activities.
    # Display-only clock markers (e.g. lights-out with equal start/end) are not
    # executable periods and must not invalidate otherwise valid lessons.
    slots = await _rows(session, user, permissions, org_id, EduTimeSlot,
                        equals={'is_active': True, 'is_schedulable': True}, limit=MAX_SLOTS)
    if not entries or not slots:
        raise _error('完整冻结不能缺少课表条目或有效作息')
    weekly_slots = tuple(WeeklySlot(s.id, s.sort_no, s.start_time, s.end_time,
                                   s.is_schedulable, s.is_teaching) for s in slots)
    slot_values = [dict(slot_id=s.id, sort_no_snapshot=s.sort_no,
                        start_time_snapshot=s.start_time, end_time_snapshot=s.end_time,
                        is_schedulable_snapshot=s.is_schedulable, is_teaching_snapshot=s.is_teaching,
                        slot_type_code_snapshot=s.slot_type_code) for s in slots]
    stored_origins = await read_entry_origins_batch(session, current_user=user,
        org_id=org_id, entry_ids=tuple(entry.id for entry in entries))
    offers, entry_values, teacher_values, origin_values = {}, [], [], []
    for entry in entries:
        if entry.offering_id not in offers:
            offering = await source_one(EduCourseOffering, entry.offering_id)
            if offering.term_id != term.id:
                raise _error('课表开课与学期不一致')
            if offering.status_code != 'ready':
                raise _error('请先确认开课计划，不能冻结草稿或停用开课')
            for model, row_id in ((EduClass, offering.class_id), (EduCourse, offering.course_id)):
                ref = await source_one(model, row_id)
                if not ref.is_active:
                    raise _error('停用的课程或班级不能用于新冻结')
            if offering.class_major_id is not None:
                group = await source_one(EduClassMajor, offering.class_major_id)
                if group.class_id != offering.class_id:
                    raise _error('班级专业与开课班级不一致')
                major = await source_one(EduMajor, group.major_id)
                if not major.is_active:
                    raise _error('开课专业已停用')
            relations = await _rows(session, user, permissions, org_id, EduOfferingTeacher,
                                    equals={'offering_id': offering.id})
            chosen = []
            for relation in relations:
                if (type(relation.valid_from) is not date or (relation.valid_to is not None
                        and (type(relation.valid_to) is not date or relation.valid_to <= relation.valid_from))):
                    raise _error('任课有效期无效')
                if relation.valid_from > term.end_date or (relation.valid_to is not None
                                                         and relation.valid_to <= term.start_date):
                    continue
                teacher = await source_one(EduTeacher, relation.teacher_id)
                if not teacher.is_active or not relation.teacher_role_code:
                    raise _error('任课教师或职责未就绪')
                for previous in chosen:
                    if (previous.teacher_id == relation.teacher_id
                            and previous.teacher_role_code == relation.teacher_role_code
                            and (previous.valid_to is None or relation.valid_from < previous.valid_to)
                            and (relation.valid_to is None or previous.valid_from < relation.valid_to)):
                        raise _error('同一教师同职责的任课有效期重叠')
                chosen.append(relation)
                teacher_values.append(dict(relation_id=relation.id, offering_id=offering.id,
                                           teacher_id=relation.teacher_id,
                                           teacher_role_code_snapshot=relation.teacher_role_code,
                                           valid_from_snapshot=relation.valid_from,
                                           valid_to_snapshot=relation.valid_to))
            offers[offering.id] = offering, tuple(chosen)
        offering, relations = offers[entry.offering_id]
        if not any(r.teacher_role_code == 'lead' for r in relations):
            raise ScheduleSnapshotError(
                f'开课计划「{offering.offering_no or offering.id}」没有与本学期相交的主讲任课，'
                '请先配置真实主讲教师及任课有效期，再冻结。',
                reason_key='missing_lead_teacher_coverage',
            )
        if entry.room_id is not None:
            room = await source_one(EduRoom, entry.room_id)
            if not room.is_active:
                raise _error('课表场地已停用')
        entry_values.append(dict(entry_id=entry.id, offering_id=offering.id, class_id=offering.class_id,
                                 class_major_id=offering.class_major_id, course_id=offering.course_id,
                                 offering_status_code_snapshot=offering.status_code,
                                 target_scope_code_snapshot=offering.target_scope_code,
                                 delivery_mode_code_snapshot=offering.delivery_mode_code,
                                 joint_group_no_snapshot=offering.joint_group_no,
                                 weekly_periods_snapshot=offering.weekly_periods,
                                 total_periods_snapshot=offering.total_periods,
                                 is_lab_required_snapshot=offering.is_lab_required,
                                 room_id=entry.room_id, start_slot_id=entry.start_slot_id,
                                 weekday_snapshot=entry.weekday,
                                 consecutive_periods_snapshot=entry.consecutive_periods,
                                 week_pattern_code_snapshot=entry.week_pattern_code))
        candidates = []
        for offset in range(0, (term.end_date - term.start_date).days + 1, 121):
            left = term.start_date + timedelta(days=offset)
            candidates.extend(expand_weekly_entry(
                term_start=term.start_date, term_end=term.end_date,
                date_from=left, date_to=min(left + timedelta(days=min(120, (date.max-left).days)), term.end_date),
                entry=WeeklyEntry(entry.id, entry.weekday, entry.week_pattern_code,
                                  entry.start_slot_id, entry.consecutive_periods), slots=weekly_slots,
            ))
        if not candidates:
            raise _error('课表条目在学期内没有候选模板日')
        for candidate in candidates:
            localize_weekly_candidate(candidate=candidate, school_timezone=school_timezone)
            day = candidate.candidate_date
            # Freeze true intervals, including gaps before a mid-term start.
            # Execution-day coverage belongs to the requested effective period.
            stored = stored_origins.get((entry.id, day))
            if not stored:
                raise ScheduleSnapshotError(
                    f'开课计划「{offering.offering_no or offering.id}」在{day.isoformat()}尚未登记首次来源。'
                    '若这是首次纳入审批的全新教学安排，请勾选“缺少来源的条目均为全新教学安排，明确登记新来源”后冻结；'
                    '已有批准安排应继承原来源，不能重新声明。',
                    reason_key='entry_origin_missing',
                )
            source_row, origin = stored
            if source_row.plan_id != plan.id:
                raise _error()
            origin_values.append(dict(entry_id=entry.id, origin_relation_id=source_row.id,
                                      origin_entry_id=origin.origin.origin_entry_id,
                                      planned_date_snapshot=day, origin_date_snapshot=origin.origin.origin_date))
            if sum(map(len, (entry_values, slot_values, teacher_values, origin_values))) > MAX_ROWS:
                raise ScheduleSnapshotError('课表冻结内容超过单次处理上限', 409, 'snapshot_limit_exceeded')
    return plan, term, (entry_values, slot_values, teacher_values, origin_values)


async def _stored(session, user, permissions, org_id, revision, header):
    groups = []
    for model, count_field in zip(SNAPSHOT_MODELS, ('entry_count_snapshot', 'slot_count_snapshot',
                                                  'teacher_count_snapshot', 'origin_count_snapshot')):
        rows = await _rows(session, user, permissions, org_id, model, equals={'snapshot_id': header.id}, lock=False)
        if not rows or len(rows) != getattr(header, count_field):
            raise _error('冻结子内容缺失，不能作为完整快照')
        groups.append(tuple(_frozen(row) for row in rows))
    return SchedulePlanSnapshot(_frozen(header), _frozen(revision), *groups)


def _matches(stored, payloads):
    for group, values in zip((stored.entries, stored.slots, stored.teachers, stored.origins), payloads):
        keys = tuple(values[0])
        expected = {tuple(v[k] for k in keys) for v in values}
        actual = {tuple(row.get(k) for k in keys) for row in group}
        if actual != expected or len(group) != len(values):
            return False
    return True


async def freeze_schedule_plan(session, *, current_user, org_id: UUID, plan_id: UUID,
                               expected_version_no: int, expected_updated_at: datetime,
                               school_timezone: str) -> SchedulePlanSnapshot:
    """显式新流程：成功flush不commit；失败回滚整个调用者动作。"""
    user, permissions = current_user, (READ, WRITE)
    try:
        await _authorize(user, org_id, permissions)
        if (not isinstance(plan_id, UUID) or type(expected_version_no) is not int or expected_version_no < 1
                or type(expected_updated_at) is not datetime or expected_updated_at.tzinfo is None
                or expected_updated_at.utcoffset() is None or type(school_timezone) is not str
                or not school_timezone or len(school_timezone) > 64
                or school_timezone != school_timezone.strip()):
            raise ScheduleSnapshotError('请提供真实课表、明确修订、带时区时点和学校时区', 422, 'invalid_payload')
        try:
            ZoneInfo(school_timezone)
        except (ZoneInfoNotFoundError, ValueError, OSError) as exc:
            raise _error('学校IANA时区无效') from exc
        if session.new or session.dirty or session.deleted:
            raise _error('请先在当前事务保存草稿改动，再创建冻结')
        with session.no_autoflush:
            plan, term, payloads = await _sources(session, user, permissions, org_id, plan_id, school_timezone)
            if plan.version_no != expected_version_no or plan.updated_at != expected_updated_at:
                raise ScheduleSnapshotError('课表修订已变化，请刷新后重试', 409, 'revision_conflict')
            revisions = await _rows(session, user, permissions, org_id, EduSchedulePlanRevision,
                                    equals={'plan_id': plan_id})
            if revisions:
                revision = revisions[0]
                if (revision.term_id != term.id or revision.version_no_snapshot != plan.version_no
                        or revision.term_start_date_snapshot != term.start_date
                        or revision.term_end_date_snapshot != term.end_date):
                    raise _error()
                headers = await _rows(session, user, permissions, org_id, EduSchedulePlanSnapshot,
                                      equals={'plan_revision_id': revision.id})
                if headers:
                    header = headers[0]
                    stored = await _stored(session, user, permissions, org_id, revision, header)
                    if (header.school_timezone_snapshot != school_timezone
                            or header.source_updated_at_snapshot != expected_updated_at
                            or not _matches(stored, payloads)):
                        raise ScheduleSnapshotError('已冻结内容不可覆盖，请创建新课表版本', 409, 'snapshot_conflict')
                    return stored
                approved = await _rows(session, user, permissions, org_id, EduSchedulePlanApproval,
                                       equals={'plan_revision_id': revision.id})
                if approved:
                    raise _error('已有批准引用缺冻结内容，不能事后补造审批依据')
                new_revision = None
            else:
                new_revision = EduSchedulePlanRevision(
                    org_id=org_id, plan_id=plan_id, term_id=term.id, version_no_snapshot=plan.version_no,
                    term_start_date_snapshot=term.start_date, term_end_date_snapshot=term.end_date,
                    created_by=user.user_id, updated_by=user.user_id,
                )
                revision = new_revision
            # Re-read before writes, in addition to D1-08's shared parent lock
            # and legacy ORM/bulk-write guards. Real PG concurrency is separate QA.
            final_plan, final_term, final_payloads = await _sources(session, user, permissions, org_id,
                                                                  plan_id, school_timezone)
            if (plan != final_plan or term != final_term or payloads != final_payloads):
                raise ScheduleSnapshotError('冻结读取期间来源发生变化', 409, 'revision_conflict')
        header = EduSchedulePlanSnapshot(
            org_id=org_id, plan_revision_id=revision.id, source_updated_at_snapshot=expected_updated_at,
            school_timezone_snapshot=school_timezone, entry_count_snapshot=len(payloads[0]),
            slot_count_snapshot=len(payloads[1]), teacher_count_snapshot=len(payloads[2]),
            origin_count_snapshot=len(payloads[3]), created_by=user.user_id, updated_by=user.user_id,
        )
        children = [model(org_id=org_id, snapshot_id=header.id, created_by=user.user_id,
                          updated_by=user.user_id, **values)
                    for model, values_list in zip(SNAPSHOT_MODELS, payloads) for values in values_list]
        await repository.save(session, new_revision, header, children)
        return await read_schedule_plan_snapshot(session, current_user=user, org_id=org_id,
                                                  snapshot_id=header.id)
    except IntegrityError as exc:
        await session.rollback()
        raise ScheduleSnapshotError('冻结已被其他操作建立或引用发生冲突', 409, 'snapshot_conflict') from exc
    except Exception:
        await session.rollback()
        raise


async def read_schedule_plan_snapshot(session, *, current_user, org_id: UUID,
                                     snapshot_id: UUID) -> SchedulePlanSnapshot:
    """只读历史持久内容，不用源的当前时间/教师覆盖；失败保留调用者事务。"""
    user, permissions = current_user, (READ,)
    await _authorize(user, org_id, permissions)
    if not isinstance(snapshot_id, UUID):
        raise ScheduleSnapshotError('请提供真实冻结ID', 422, 'invalid_payload')
    with session.no_autoflush:
        header = await _one(session, user, permissions, org_id, EduSchedulePlanSnapshot, snapshot_id, lock=False)
        revision = await _one(session, user, permissions, org_id, EduSchedulePlanRevision, header.plan_revision_id, lock=False)
        # 快照不可变；读入口只校验可见性，不占用发布、审批使用的行锁。
        await _one(session, user, permissions, org_id, EduSchedulePlan, revision.plan_id, lock=False)
        term = await _one(session, user, permissions, org_id, EduTerm, revision.term_id, lock=False)
        await _one(session, user, permissions, org_id, EduAcademicYear, term.academic_year_id, lock=False)
        result = await _stored(session, user, permissions, org_id, revision, header)
        # Recheck current visibility of all referenced objects; historical values
        # remain the stored values. No teacher names or personal records are read.
        refs = set()
        for entry in result.entries:
            for model, name in ((EduScheduleEntry, 'entry_id'), (EduCourseOffering, 'offering_id'),
                                (EduClass, 'class_id'), (EduCourse, 'course_id'),
                                (EduClassMajor, 'class_major_id'), (EduRoom, 'room_id')):
                if entry.get(name) is not None:
                    refs.add((model, entry.get(name)))
        refs.update((EduTeacher, teacher.get('teacher_id')) for teacher in result.teachers)
        refs.update((EduTimeSlot, slot.get('slot_id')) for slot in result.slots)
        for model in sorted({model for model, _ in refs}, key=lambda m: m.__tablename__):
            ids = sorted((row_id for m, row_id in refs if m is model), key=lambda value: value.int)
            for offset in range(0, len(ids), 400):
                batch = ids[offset:offset + 400]
                visible = await _rows(session, user, permissions, org_id, model,
                    included={'id': batch}, limit=len(batch), lock=False)
                if {r.id for r in visible} != set(batch):
                    raise ScheduleSnapshotError('课表冻结引用不存在或无权访问', 404, 'source_unavailable')
        return result
