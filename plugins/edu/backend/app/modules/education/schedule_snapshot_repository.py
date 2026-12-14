"""冻结所属数据的有界、最小列读取及分层持久化；不提交调用者事务。"""

from sqlmodel import select

from app.auth.scope_filters import scoped_conditions
from .teacher_lesson_calendar_service import calendar_read_conditions

from .models import (
    EduAcademicYear, EduClass, EduClassMajor, EduCourse, EduCourseOffering, EduMajor,
    EduOfferingTeacher, EduRoom, EduScheduleEntry, EduSchedulePlan, EduTeacher, EduTerm, EduTimeSlot,
)
from .entry_origin_models import EduScheduleEntryOrigin
from .schedule_source_models import EduSchedulePlanRevision
from .schedule_snapshot_models import (
    EduSchedulePlanSnapshot, EduScheduleEntrySnapshot, EduScheduleSlotSnapshot,
    EduScheduleTeacherSnapshot, EduScheduleOriginSnapshot,
)

SOURCE_FIELDS = {
    EduSchedulePlan: ('term_id', 'version_no', 'updated_at', 'status_code', 'is_current', 'published_at', 'published_by'),
    EduTerm: ('academic_year_id', 'start_date', 'end_date', 'is_active'),
    EduAcademicYear: ('start_date', 'end_date'),
    EduScheduleEntry: ('plan_id', 'offering_id', 'weekday', 'start_slot_id', 'consecutive_periods', 'room_id', 'week_pattern_code', 'source_code'),
    EduTimeSlot: ('sort_no', 'start_time', 'end_time', 'is_schedulable', 'is_teaching', 'slot_type_code', 'is_active'),
    EduCourseOffering: ('offering_no', 'term_id', 'class_id', 'class_major_id', 'course_id', 'status_code',
                       'target_scope_code', 'delivery_mode_code', 'joint_group_no',
                       'weekly_periods', 'total_periods', 'is_lab_required'),
    EduOfferingTeacher: ('offering_id', 'teacher_id', 'teacher_role_code', 'valid_from', 'valid_to'),
    EduTeacher: ('is_active',), EduClass: ('is_active',), EduCourse: ('is_active', 'course_name', 'course_type_code'),
    EduClassMajor: ('class_id', 'major_id'), EduMajor: ('is_active',), EduRoom: ('is_active',),
    EduScheduleEntryOrigin: ('plan_id', 'entry_id', 'planned_date', 'origin_entry_id', 'origin_date'),
}
SNAPSHOT_MODELS = (EduScheduleEntrySnapshot, EduScheduleSlotSnapshot,
                   EduScheduleTeacherSnapshot, EduScheduleOriginSnapshot)
PRIVATE_COLUMNS = {'created_at', 'created_by', 'updated_at', 'updated_by', 'flex_form'}


class ScheduleSnapshotRepository:
    async def rows(self, session, user, permissions, org_id, model, *, equals=None,
                   included=None, limit=100001, lock=True):
        columns = (('id', 'org_id', *SOURCE_FIELDS[model]) if model in SOURCE_FIELDS
                   else tuple(c.name for c in model.__table__.columns if c.name not in PRIVATE_COLUMNS))
        statement = select(*(getattr(model, name) for name in columns)).where(
            model.org_id == org_id,
            *(condition for p in permissions for condition in calendar_read_conditions(model, user, p, org_id)),
        )
        for name, value in (equals or {}).items():
            statement = statement.where(getattr(model, name) == value)
        for name, values in (included or {}).items():
            statement = statement.where(getattr(model, name).in_(values))
        statement = statement.order_by(model.id).limit(limit)
        if lock:
            statement = statement.with_for_update()
        return tuple((await session.exec(statement)).all())

    async def save(self, session, revision, header, children):
        if revision is not None:
            session.add(revision)
            await session.flush()
        session.add(header)
        await session.flush()
        for model in SNAPSHOT_MODELS:
            session.add_all([row for row in children if isinstance(row, model)])
            await session.flush()


repository = ScheduleSnapshotRepository()
