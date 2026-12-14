"""课表方案、课表条目与排课上下文的数据访问。"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Any
from uuid import UUID

from sqlalchemy import delete, func, update
from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

from app.modules.organization.models import SysOrg

from .models import (
    EduAcademicYear,
    EduClass,
    EduClassHeadTeacher,
    EduClassMajor,
    EduClassMember,
    EduCourse,
    EduCourseOffering,
    EduOfferingTeacher,
    EduRoom,
    EduScheduleEntry,
    EduSchedulePlan,
    EduSchedulingRule,
    EduTeacher,
    EduTeacherCourse,
    EduTeacherScheduleProfile,
    EduTeacherUnavailable,
    EduTerm,
    EduTimeSlot,
)
from .repository import offering_teachers, open_condition, persons_by_party


@dataclass
class TimetableContext:
    term: EduTerm
    offerings: dict[UUID, EduCourseOffering]
    classes: dict[UUID, EduClass]
    class_majors: dict[UUID, EduClassMajor]
    courses: dict[UUID, EduCourse]
    teachers: dict[UUID, EduTeacher]
    rooms: dict[UUID, EduRoom]
    slots: dict[UUID, EduTimeSlot]
    unavailable: list[EduTeacherUnavailable]
    rules: dict[str, EduSchedulingRule]
    # 开课计划 → {"lead": 教师ID, "assistant": 教师ID}
    offering_teachers: dict[UUID, dict[str, UUID]] = field(default_factory=dict)
    teacher_names: dict[UUID, str] = field(default_factory=dict)
    class_sizes: dict[UUID, int] = field(default_factory=dict)
    head_teachers: dict[UUID, UUID] = field(default_factory=dict)
    teacher_profiles: dict[UUID, EduTeacherScheduleProfile] = field(default_factory=dict)
    course_room_ids: dict[UUID,set[UUID]] = field(default_factory=dict)
    head_teacher_relations: tuple = ()
    solver_reference_entries: tuple = ()

    def lead_of(self, offering_id: UUID) -> UUID | None:
        return self.offering_teachers.get(offering_id, {}).get("lead")

    def assistant_of(self, offering_id: UUID) -> UUID | None:
        return self.offering_teachers.get(offering_id, {}).get("assistant")

    def teacher_name(self, teacher_id: UUID | None) -> str:
        return self.teacher_names.get(teacher_id, "") if teacher_id else ""


class TimetableRepository:
    async def parallel_sports_pairs(self, session, user, org_id, occurrences):
        """批准校验内部元数据，只查询当前组织及已授权课次涉及的课程、场地。"""
        from .teacher_lesson_calendar_service import calendar_read_conditions
        from .course_room_rules import parallel_sports
        course_ids={r.course_id for r in occurrences};room_ids={r.room_id for r in occurrences if r.room_id}
        if not course_ids or not room_ids:return set()
        courses=(await session.exec(select(EduCourse).where(EduCourse.org_id==org_id,
            EduCourse.id.in_(course_ids),*calendar_read_conditions(EduCourse,user,'education:schedule:view',org_id)))).all()
        rooms=(await session.exec(select(EduRoom).where(EduRoom.org_id==org_id,
            EduRoom.id.in_(room_ids),*calendar_read_conditions(EduRoom,user,'education:schedule:view',org_id)))).all()
        return {(c.id,r.id) for c in courses for r in rooms if parallel_sports(r,c)}

    async def display_context_for_date(self, session, org_id, term_id, day, cache):
        """仅复用调用者单请求内的展示主数据；任课有效期仍逐日计算。"""
        from copy import copy
        key = ('display_context', org_id, term_id)
        if key not in cache:
            context = await self.load_context(session, org_id, term_id, day, display_only=True)
            if context is None:
                return None
            offering_ids = set(getattr(context, 'offerings', {}))
            appointments = (await session.exec(select(EduOfferingTeacher).where(
                EduOfferingTeacher.org_id == org_id, EduOfferingTeacher.offering_id.in_(offering_ids)
            ).order_by(EduOfferingTeacher.valid_from))).all() if offering_ids else []
            cache[key] = context, appointments
        context, appointments = cache[key]
        projected = copy(context)
        teachers = {}
        for row in appointments:
            if row.valid_to is None or row.valid_to > day:
                teachers.setdefault(row.offering_id, {})[row.teacher_role_code] = row.teacher_id
        projected.offering_teachers = teachers
        projected.head_teachers = {r.class_id:r.teacher_id for r in getattr(context,'head_teacher_relations',())
            if r.valid_from <= day and (r.valid_to is None or day < r.valid_to)}
        return projected

    async def lock_terms_for_dates(self, session, org_id, start, end):
        """关联业务写入与课表发布共用学期父锁；固定顺序避免跨学期锁反转。"""
        return tuple((await session.exec(select(EduTerm).where(
            EduTerm.org_id==org_id,EduTerm.deleted_at.is_(None),
            EduTerm.start_date<=end,EduTerm.end_date>=start,
        ).order_by(EduTerm.id).with_for_update())).all())

    async def teacher_capabilities(self, session, org_id):
        return set((await session.exec(select(EduTeacherCourse.teacher_id, EduTeacherCourse.course_id)
            .where(EduTeacherCourse.org_id == org_id))).all())

    async def org_id_by_no(self, session: AsyncSession, org_no: str) -> UUID | None:
        return (
            await session.exec(
                select(SysOrg.id).where(SysOrg.org_no == org_no, SysOrg.is_active.is_(True), SysOrg.deleted_at.is_(None))
            )
        ).first()

    async def orgs_with_current_term(self, session: AsyncSession) -> list[UUID]:
        return list(
            (
                await session.exec(
                    select(EduTerm.org_id)
                    .where(EduTerm.is_current.is_(True), EduTerm.is_active.is_(True), EduTerm.deleted_at.is_(None))
                    .distinct()
                )
            ).all()
        )

    async def current_term(self, session: AsyncSession, org_id: UUID) -> EduTerm | None:
        return (
            await session.exec(
                select(EduTerm)
                .where(EduTerm.org_id == org_id, EduTerm.is_current.is_(True), EduTerm.is_active.is_(True), EduTerm.deleted_at.is_(None))
                .order_by(EduTerm.start_date.desc())
            )
        ).first()

    async def term(self, session: AsyncSession, org_id: UUID, term_id: UUID) -> EduTerm | None:
        return (
            await session.exec(
                select(EduTerm).where(EduTerm.id == term_id, EduTerm.org_id == org_id, EduTerm.deleted_at.is_(None))
            )
        ).one_or_none()

    async def academic_year_no(self, session: AsyncSession, academic_year_id: UUID) -> str | None:
        row = await session.get(EduAcademicYear, academic_year_id)
        return row.academic_year_no if row else None

    async def list_plans(self, session: AsyncSession, org_id: UUID, term_id: UUID | None = None) -> list[EduSchedulePlan]:
        statement = select(EduSchedulePlan).where(EduSchedulePlan.org_id == org_id, EduSchedulePlan.deleted_at.is_(None))
        if term_id is not None:
            statement = statement.where(EduSchedulePlan.term_id == term_id)
        return list(
            (
                await session.exec(
                    statement.order_by(
                        EduSchedulePlan.is_current.desc(), EduSchedulePlan.version_no.desc(), EduSchedulePlan.created_at.desc()
                    )
                )
            ).all()
        )

    async def plan(self, session: AsyncSession, org_id: UUID, plan_id: UUID, *, for_update: bool = False) -> EduSchedulePlan | None:
        statement = select(EduSchedulePlan).where(
            EduSchedulePlan.id == plan_id, EduSchedulePlan.org_id == org_id, EduSchedulePlan.deleted_at.is_(None)
        )
        if for_update:
            statement = statement.with_for_update()
        return (await session.exec(statement)).one_or_none()

    async def current_published_plan(self, session: AsyncSession, org_id: UUID, term_id: UUID, *, on_date: date | None = None) -> EduSchedulePlan | None:
        from .schedule_lifecycle_repository import repository as lifecycle_repo
        managed_ids=[]
        if await lifecycle_repo.available(session,'edu_sched_release'):
            from .schedule_lifecycle_models import EduScheduleRelease as Release
            from app.framework.db.models import utc_now
            from zoneinfo import ZoneInfo
            from .schedule_lifecycle_models import EduScheduleCalendarRevision
            records=(await session.exec(select(Release,EduScheduleCalendarRevision.school_timezone_snapshot)
                .join(EduScheduleCalendarRevision,EduScheduleCalendarRevision.id==Release.calendar_revision_id)
                .where(Release.org_id==org_id,Release.term_id==term_id,
                    EduScheduleCalendarRevision.org_id==org_id))).all()
            releases=[r for r,_ in records]
            days={r.id:on_date or utc_now().astimezone(ZoneInfo(zone)).date() for r,zone in records}
            managed_ids=[r.plan_id for r in releases]
            active=[r for r in releases if r.status_code=='approved' and r.valid_from<=days[r.id]
                and (r.valid_to is None or days[r.id]<r.valid_to)]
            if len(active)>1:
                from app.core.exceptions import AppException
                raise AppException('发现重复生效的课表，请联系教务管理员核对版本',409)
            if active:return await self.plan(session,org_id,active[0].plan_id)
            if any(r.decided_by is not None and r.valid_from<=days[r.id] for r in releases):return None
        if on_date is not None:
            from datetime import datetime, time
            from zoneinfo import ZoneInfo
            return (await session.exec(select(EduSchedulePlan).where(
                EduSchedulePlan.org_id==org_id,EduSchedulePlan.term_id==term_id,
                EduSchedulePlan.id.not_in(managed_ids),EduSchedulePlan.published_at.is_not(None),
                EduSchedulePlan.published_at<=datetime.combine(on_date,time.max,tzinfo=ZoneInfo('Asia/Shanghai')),
                EduSchedulePlan.status_code.in_(['published','archived']),EduSchedulePlan.deleted_at.is_(None)
            ).order_by(EduSchedulePlan.published_at.desc()).limit(1))).first()
        return (
            await session.exec(
                select(EduSchedulePlan)
                .where(
                    EduSchedulePlan.org_id == org_id,
                    EduSchedulePlan.term_id == term_id,
                    EduSchedulePlan.status_code == "published",
                    EduSchedulePlan.is_current.is_(True),
                    EduSchedulePlan.id.not_in(managed_ids),
                    EduSchedulePlan.deleted_at.is_(None),
                )
                .order_by(EduSchedulePlan.version_no.desc())
            )
        ).first()

    async def term_on_date(self,session,org_id,day):
        terms=(await session.exec(select(EduTerm).where(EduTerm.org_id==org_id,
            EduTerm.start_date<=day,EduTerm.end_date>=day,EduTerm.deleted_at.is_(None)
        ).order_by(EduTerm.start_date.desc()).limit(2))).all()
        if len(terms)>1:
            from app.core.exceptions import AppException
            raise AppException('这个日期对应多个重叠学期，请先检查学期日期配置',409)
        return terms[0] if terms else None

    async def class_by_no(self, session: AsyncSession, org_id: UUID, class_no: str) -> EduClass | None:
        return (
            await session.exec(
                select(EduClass).where(
                    EduClass.org_id == org_id, EduClass.class_no == class_no, EduClass.is_active.is_(True), EduClass.deleted_at.is_(None)
                )
            )
        ).first()

    async def teacher_by_no(self, session: AsyncSession, org_id: UUID, teacher_no: str) -> EduTeacher | None:
        return (
            await session.exec(
                select(EduTeacher).where(
                    EduTeacher.org_id == org_id,
                    EduTeacher.teacher_no == teacher_no,
                    EduTeacher.is_active.is_(True),
                    EduTeacher.deleted_at.is_(None),
                )
            )
        ).first()

    async def teacher_by_party(self, session: AsyncSession, party_id: UUID | None, org_id: UUID | None = None) -> EduTeacher | None:
        if party_id is None:
            return None
        statement = select(EduTeacher).where(
            EduTeacher.party_id == party_id, EduTeacher.is_active.is_(True), EduTeacher.deleted_at.is_(None)
        )
        if org_id is not None:
            statement = statement.where(EduTeacher.org_id == org_id)
        return (await session.exec(statement)).first()

    async def max_version(self, session: AsyncSession, org_id: UUID, term_id: UUID) -> int:
        value = (
            await session.exec(
                select(func.max(EduSchedulePlan.version_no)).where(
                    EduSchedulePlan.org_id == org_id, EduSchedulePlan.term_id == term_id
                )
            )
        ).one()
        return int(value or 0)

    async def add_plan(self, session: AsyncSession, payload: dict[str, Any]) -> EduSchedulePlan:
        row = EduSchedulePlan(**payload)
        session.add(row)
        await session.flush()
        await session.refresh(row)
        return row

    async def update_plan(self, session: AsyncSession, row: EduSchedulePlan, payload: dict[str, Any]) -> EduSchedulePlan:
        for name, value in payload.items():
            setattr(row, name, value)
        session.add(row)
        await session.flush()
        await session.refresh(row)
        return row

    async def delete_plan(self, session: AsyncSession, row: EduSchedulePlan, actor_id: UUID | None) -> None:
        from app.core.exceptions import AppException
        from .schedule_lifecycle_repository import repository as lifecycle_repo
        if await lifecycle_repo.available(session, 'edu_sched_entry_origin'):
            from .entry_origin_models import EduScheduleEntryOrigin
            referenced = (await session.exec(
                select(EduScheduleEntryOrigin.id)
                .join(EduScheduleEntry, EduScheduleEntry.id == EduScheduleEntryOrigin.origin_entry_id)
                .where(
                    EduScheduleEntry.plan_id == row.id,
                    EduScheduleEntry.org_id == row.org_id,
                    EduScheduleEntryOrigin.org_id == row.org_id,
                    EduScheduleEntryOrigin.plan_id != row.id,
                ).limit(1)
            )).first()
            if referenced is not None:
                raise AppException('这份草稿已作为其他课表的课次来源，需要保留，不能删除', 409)
        from app.framework.db.models import utc_now

        # 与方案一起保留条目及不可变来源，避免破坏复制链与历史证据。
        row.deleted_at = utc_now()
        row.deleted_by = actor_id
        row.updated_at = row.deleted_at
        row.updated_by = actor_id
        session.add(row)
        await session.flush()

    async def archive_current_plans(self, session: AsyncSession, org_id: UUID, term_id: UUID, exclude_id: UUID) -> None:
        await session.exec(
            update(EduSchedulePlan)
            .where(
                EduSchedulePlan.org_id == org_id,
                EduSchedulePlan.term_id == term_id,
                EduSchedulePlan.id != exclude_id,
                EduSchedulePlan.status_code == "published",
            )
            .values(status_code="archived", is_current=False)
        )

    async def list_entries(self, session: AsyncSession, org_id: UUID, plan_id: UUID) -> list[EduScheduleEntry]:
        return list(
            (
                await session.exec(
                    select(EduScheduleEntry)
                    .where(EduScheduleEntry.org_id == org_id, EduScheduleEntry.plan_id == plan_id)
                    .order_by(EduScheduleEntry.weekday, EduScheduleEntry.created_at)
                )
            ).all()
        )

    async def entry(self, session: AsyncSession, org_id: UUID, entry_id: UUID, *, for_update: bool = False) -> EduScheduleEntry | None:
        statement = select(EduScheduleEntry).where(EduScheduleEntry.id == entry_id, EduScheduleEntry.org_id == org_id)
        if for_update:
            statement = statement.with_for_update()
        return (await session.exec(statement)).one_or_none()

    async def add_entry(self, session: AsyncSession, payload: dict[str, Any]) -> EduScheduleEntry:
        row = EduScheduleEntry(**payload)
        session.add(row)
        await session.flush()
        await session.refresh(row)
        return row

    async def update_entry(self, session: AsyncSession, row: EduScheduleEntry, payload: dict[str, Any]) -> EduScheduleEntry:
        for name, value in payload.items():
            setattr(row, name, value)
        session.add(row)
        await session.flush()
        await session.refresh(row)
        return row

    async def delete_entries_by_ids(self, session: AsyncSession, entry_ids: list[UUID]) -> None:
        if entry_ids:
            await session.exec(delete(EduScheduleEntry).where(EduScheduleEntry.id.in_(entry_ids)))

    async def copy_entries(self, session: AsyncSession, source_plan_id: UUID, target_plan_id: UUID, org_id: UUID, actor_id: UUID | None) -> dict[UUID, UUID]:
        from .entry_origin_models import EduScheduleEntryOrigin
        from .schedule_write_guard_repository import _available
        # Hold source and target parents in the same global UUID order.
        await session.exec(select(EduSchedulePlan.id).where(
            EduSchedulePlan.id.in_([source_plan_id, target_plan_id]),
            EduSchedulePlan.org_id == org_id,
        ).order_by(EduSchedulePlan.id).with_for_update())
        mapping = {}
        for row in await self.list_entries(session, org_id, source_plan_id):
            copied = EduScheduleEntry(
                    org_id=org_id,
                    plan_id=target_plan_id,
                    offering_id=row.offering_id,
                    weekday=row.weekday,
                    start_slot_id=row.start_slot_id,
                    consecutive_periods=row.consecutive_periods,
                    room_id=row.room_id,
                    week_pattern_code=row.week_pattern_code,
                    source_code="manual",
                    remark=row.remark,
                    created_by=actor_id,
                    updated_by=actor_id,
                )
            mapping[row.id] = copied.id
            session.add(copied)
        await session.flush()
        # Known old/new IDs are recorded here, not guessed by course or name.
        # No sources are invented for old plans that have never opted in.
        connection = await session.connection()
        available = await connection.run_sync(_available)
        if available and mapping:
            sources = (await session.exec(select(EduScheduleEntryOrigin).where(
                EduScheduleEntryOrigin.org_id == org_id,
                EduScheduleEntryOrigin.plan_id == source_plan_id,
            ))).all()
            for source in sources:
                if source.entry_id not in mapping:
                    raise ValueError('来源条目与复制集合不一致')
                session.add(EduScheduleEntryOrigin(
                    org_id=org_id, plan_id=target_plan_id, entry_id=mapping[source.entry_id],
                    planned_date=source.planned_date, origin_entry_id=source.origin_entry_id,
                    origin_date=source.origin_date, created_by=actor_id, updated_by=actor_id,
                ))
            await session.flush()

        return mapping

    async def load_context(self, session: AsyncSession, org_id: UUID, term_id: UUID, on_date: date | None = None, *, display_only: bool = False, solver_reference: bool = False) -> TimetableContext | None:
        term = await self.term(session, org_id, term_id)
        if term is None:
            return None

        async def rows(table, *conditions):
            statement = select(table).where(table.org_id == org_id, *conditions)
            if hasattr(table, "deleted_at"):
                statement = statement.where(table.deleted_at.is_(None))
            return (await session.exec(statement)).all()

        offerings = await rows(EduCourseOffering, EduCourseOffering.term_id == term_id, EduCourseOffering.status_code != "disabled")
        class_rows = await rows(EduClass)
        teacher_rows = await rows(EduTeacher)
        persons = await persons_by_party(session, {row.party_id for row in teacher_rows})
        today = on_date or (max(date.today(), term.start_date) if date.today() < term.start_date else min(date.today(), term.end_date))
        if display_only:
            # 日期课表不做排课决策；班主任关系用于固定早读值班。
            head_rows = await rows(EduClassHeadTeacher)
            return TimetableContext(
                term=term, offerings={row.id:row for row in offerings},
                classes={row.id:row for row in class_rows}, class_majors={},
                courses={row.id:row for row in await rows(EduCourse)},
                teachers={row.id:row for row in teacher_rows},
                rooms={row.id:row for row in await rows(EduRoom)},
                slots={row.id:row for row in await rows(EduTimeSlot,EduTimeSlot.is_active.is_(True))},
                unavailable=[], rules={},
                head_teacher_relations=tuple(head_rows),
                head_teachers={r.class_id:r.teacher_id for r in head_rows if r.valid_from <= today
                    and (r.valid_to is None or today < r.valid_to)},
                offering_teachers=await offering_teachers(session,{row.id for row in offerings},today),
                teacher_names={row.id:persons[row.party_id].full_name for row in teacher_rows if row.party_id in persons},
            )
        sizes = dict(
            (
                await session.exec(
                    select(EduClassMember.class_id, func.count())
                    .where(EduClassMember.org_id == org_id, open_condition(EduClassMember, today))
                    .group_by(EduClassMember.class_id)
                )
            ).all()
        )
        heads = {
            row.class_id: row.teacher_id
            for row in (
                await session.exec(
                    select(EduClassHeadTeacher).where(EduClassHeadTeacher.org_id == org_id, open_condition(EduClassHeadTeacher, today))
                )
            ).all()
        }
        from .base_data_repository import class_major_sizes
        major_rows = await rows(EduClassMajor)
        major_sizes = await class_major_sizes(session, {row.class_id for row in major_rows}, today)
        major_groups = {row.id: row.model_copy(update={"group_size": major_sizes.get((row.class_id, row.major_id), 0)}) for row in major_rows}
        from .lab_room_repository import blocked_room_ids
        from .offering_matrix_models import EduCourseRoom
        room_pool={}
        for link in await rows(EduCourseRoom):room_pool.setdefault(link.course_id,set()).add(link.room_id)
        blocked = await blocked_room_ids(session, org_id)
        room_rows = await rows(EduRoom)
        reference = ()
        if solver_reference:
            active_ids = {o.id for o in offerings if o.status_code == 'ready'}
            reference_plan = (await session.exec(select(EduSchedulePlan.id)
                .join(EduScheduleEntry,EduScheduleEntry.plan_id==EduSchedulePlan.id)
                .where(EduSchedulePlan.org_id==org_id,EduSchedulePlan.term_id==term_id,
                    EduSchedulePlan.deleted_at.is_(None),EduScheduleEntry.org_id==org_id,
                    EduScheduleEntry.offering_id.in_(active_ids))
                .group_by(EduSchedulePlan.id,EduSchedulePlan.version_no)
                .order_by(EduSchedulePlan.version_no.desc()).limit(1))).first()
            if reference_plan:
                values = await self.list_entries(session,org_id,reference_plan)
                # 仅是搜索提示，不是实际课表事实；过大时整组忽略，不能截断业务结果。
                if len(values)<=2000:reference=tuple(values)
        return TimetableContext(
            term=term,
            solver_reference_entries=reference,
            offerings={row.id: row for row in offerings},
            classes={row.id: row for row in class_rows},
            class_majors=major_groups,
            courses={row.id: row for row in await rows(EduCourse)},
            teachers={row.id: row for row in teacher_rows},
            # 保留场地名称用于历史展示；可用性仅投影，不修改或删除历史课表。
            rooms={row.id: row.model_copy(update={"is_active": row.is_active and row.id not in blocked})
                   for row in room_rows},
            slots={row.id: row for row in await rows(EduTimeSlot, EduTimeSlot.is_active.is_(True))},
            unavailable=list(await rows(EduTeacherUnavailable, EduTeacherUnavailable.term_id == term_id)),
            rules={row.rule_no: row for row in await rows(EduSchedulingRule, EduSchedulingRule.term_id == term_id)},
            offering_teachers=await offering_teachers(session, {row.id for row in offerings}, today),
            teacher_names={row.id: persons[row.party_id].full_name for row in teacher_rows if row.party_id in persons},
            class_sizes={key: int(value) for key, value in sizes.items()},
            head_teachers=heads,
            course_room_ids=room_pool,
            teacher_profiles={row.teacher_id: row for row in await rows(EduTeacherScheduleProfile, EduTeacherScheduleProfile.is_active.is_(True))},
        )


timetable_repository = TimetableRepository()


__all__ = ["TimetableContext", "timetable_repository"]
