"""月度教案检查数据访问。"""

from __future__ import annotations

from .schedule_release_repository import effective_plan_condition
from datetime import date
from uuid import UUID

from sqlalchemy import and_, func, or_
from sqlmodel import select

from app.auth.scope_filters import scoped_conditions
from app.modules.department.models import SysDepartment
from app.modules.masterdata.models import MdPerson
from app.modules.organization.models import SysOrg
from app.modules.user_profile.models import SysUser

from .lesson_plan_models import (
    EduLessonPlanAssignment,
    EduLessonPlanCheckTask,
    EduLessonPlanRequirement,
    EduLessonPlanSubmission,
    EduLessonPlanTaskTeacher,
)
from .models import (
    EduClass,
    EduCourse,
    EduCourseOffering,
    EduOfferingTeacher,
    EduScheduleEntry,
    EduSchedulePlan,
    EduTeacher,
    EduTerm,
    EduTimeSlot,
)
from .schedule_change_models import EduScheduleChange


class LessonPlanRepository:
    async def teacher_options(self, session, org_ids: list[UUID] | None = None):
        """范围内在岗教师 → ``(教师, 人员, 有效账号 | None, 主岗部门 | None)``。

        ⚠️ ``EduTeacher`` **没有** ``department_id`` / ``employment_status_code`` 列：
        部门在「任职」``hr_position_assignment``（主岗、未结束的任职），用**左连接**取，
        取不到时部门为 ``None``（`未分配部门`），只用于保留发布快照的兼容信息。
        教师须有效；关联员工时还排除已离职、退休和离职日期已生效的员工。
        账号是可选通知引用，停用、删除或未关联账号均不排除教师。
        """
        from app.modules.hr.models import HrEmployee, HrPositionAssignment, LEFT_STATUSES
        from app.framework.datetime_local import local_now

        today = local_now().date()

        query = (
            select(EduTeacher, MdPerson, SysUser, SysDepartment)
            .join(MdPerson, MdPerson.party_id == EduTeacher.party_id)
            .join(SysUser, and_(SysUser.id == MdPerson.user_id, SysUser.deleted_at.is_(None), SysUser.is_active.is_(True)), isouter=True)
            .join(HrEmployee, HrEmployee.id == EduTeacher.employee_id, isouter=True)
            .join(SysOrg, SysOrg.id == EduTeacher.org_id)
            .join(
                HrPositionAssignment,
                and_(
                    HrPositionAssignment.employee_id == EduTeacher.employee_id,
                    HrPositionAssignment.is_primary.is_(True),
                    HrPositionAssignment.valid_to.is_(None),
                ),
                isouter=True,
            )
            .join(SysDepartment, SysDepartment.id == HrPositionAssignment.department_id, isouter=True)
            .where(
                EduTeacher.deleted_at.is_(None),
                EduTeacher.is_active.is_(True),
                MdPerson.deleted_at.is_(None),
                SysOrg.deleted_at.is_(None),
                SysOrg.is_active.is_(True),
                SysOrg.org_type_code.in_(["school", "campus"]),
                or_(
                    EduTeacher.employee_id.is_(None),
                    and_(
                        HrEmployee.id.is_not(None),
                        HrEmployee.deleted_at.is_(None),
                        HrEmployee.employment_status_code.not_in(LEFT_STATUSES),
                        or_(HrEmployee.leave_date.is_(None), HrEmployee.leave_date > today),
                    ),
                ),
            )
        )
        if org_ids is not None:
            query = query.where(EduTeacher.org_id.in_(org_ids))
        return list((await session.exec(query.order_by(SysDepartment.sort_no, MdPerson.full_name))).all())

    async def teacher_organization_names(self, session, org_ids: set[UUID]):
        """仅解析已授权教师所属机构的 ID、名称；不开放组织管理资料。"""
        if not org_ids:
            return {}
        rows = (await session.exec(select(SysOrg.id, SysOrg.org_name).where(
            SysOrg.id.in_(org_ids), SysOrg.deleted_at.is_(None), SysOrg.is_active.is_(True),
            SysOrg.org_type_code.in_(["school", "campus"]),
        ).order_by(SysOrg.sort_no, SysOrg.org_name))).all()
        return dict(rows)

    async def task_exists(
        self,
        session,
        org_id: UUID,
        month: date,
        exclude_task_id: UUID | None = None,
    ):
        query = select(EduLessonPlanCheckTask.id).where(
            EduLessonPlanCheckTask.org_id == org_id,
            EduLessonPlanCheckTask.month == month,
            EduLessonPlanCheckTask.deleted_at.is_(None),
        )
        if exclude_task_id is not None:
            query = query.where(EduLessonPlanCheckTask.id != exclude_task_id)
        return (await session.exec(query)).first()

    async def add(self, session, row):
        session.add(row)
        await session.flush()
        return row

    async def save(self, session, *rows):
        for row in rows:
            session.add(row)
        await session.flush()

    async def task_by_id(self, session, task_id: UUID, lock: bool = False):
        query = select(EduLessonPlanCheckTask).where(
            EduLessonPlanCheckTask.id == task_id,
            EduLessonPlanCheckTask.deleted_at.is_(None),
        )
        return (await session.exec(query.with_for_update() if lock else query)).first()

    async def list_tasks(self, session, params, user, manage: bool):
        query = select(EduLessonPlanCheckTask)
        conditions = []
        if manage:
            permission = "lesson_plan:manage" if "lesson_plan:manage" in user.permissions else "lesson_plan:review"
            conditions.extend(scoped_conditions(EduLessonPlanCheckTask, user, permission))
        else:
            conditions.extend(
                [
                    EduLessonPlanCheckTask.deleted_at.is_(None),
                    EduLessonPlanCheckTask.status_code.in_(["published", "closed"]),
                    EduLessonPlanCheckTask.id.in_(
                        select(EduLessonPlanAssignment.task_id).where(
                            EduLessonPlanAssignment.teacher_user_id == user.user_id
                        )
                    ),
                ]
            )
        if params.status_code:
            conditions.append(EduLessonPlanCheckTask.status_code == params.status_code)
        if params.month:
            conditions.append(EduLessonPlanCheckTask.month == date.fromisoformat(params.month + "-01"))
        query = query.where(*conditions)
        total = (await session.exec(select(func.count()).select_from(query.subquery()))).one()
        rows = (
            await session.exec(
                query.order_by(EduLessonPlanCheckTask.month.desc())
                .offset((params.page - 1) * params.page_size)
                .limit(params.page_size)
            )
        ).all()
        return list(rows), int(total)

    async def task(self, session, task_id: UUID, user, manage: bool, lock: bool = False):
        conditions = [EduLessonPlanCheckTask.id == task_id, EduLessonPlanCheckTask.deleted_at.is_(None)]
        if manage:
            permission = "lesson_plan:manage" if "lesson_plan:manage" in user.permissions else "lesson_plan:review"
            conditions.extend(scoped_conditions(EduLessonPlanCheckTask, user, permission, include_deleted=True))
        else:
            conditions.extend(
                [
                    EduLessonPlanCheckTask.status_code.in_(["published", "closed"]),
                    EduLessonPlanCheckTask.id.in_(
                        select(EduLessonPlanAssignment.task_id).where(
                            EduLessonPlanAssignment.teacher_user_id == user.user_id
                        )
                    ),
                ]
            )
        query = select(EduLessonPlanCheckTask).where(*conditions)
        return (await session.exec(query.with_for_update() if lock else query)).first()

    async def schedule_context(self, session, org_id: UUID, start: date, end: date):
        terms = list(
            (
                await session.exec(
                    select(EduTerm).where(
                        EduTerm.org_id == org_id,
                        EduTerm.start_date <= end,
                        EduTerm.end_date >= start,
                        EduTerm.is_active.is_(True),
                        EduTerm.deleted_at.is_(None),
                    )
                )
            ).all()
        )
        if not terms:
            return [], [], []
        term_ids = [row.id for row in terms]
        plans = list(
            (
                await session.exec(
                    select(EduSchedulePlan).where(
                        EduSchedulePlan.term_id.in_(term_ids),
                        await effective_plan_condition(session),
                                EduSchedulePlan.deleted_at.is_(None),
                    )
                )
            ).all()
        )
        if not plans:
            return terms, [], []
        rows = list(
            (
                await session.exec(
                    select(EduScheduleEntry, EduCourseOffering, EduCourse, EduClass, EduTimeSlot)
                    .join(EduCourseOffering, EduCourseOffering.id == EduScheduleEntry.offering_id)
                    .join(EduCourse, EduCourse.id == EduCourseOffering.course_id)
                    .join(EduClass, EduClass.id == EduCourseOffering.class_id)
                    .join(EduTimeSlot, EduTimeSlot.id == EduScheduleEntry.start_slot_id)
                    .where(EduScheduleEntry.plan_id.in_([row.id for row in plans]))
                )
            ).all()
        )
        offering_ids = {row[1].id for row in rows}
        teachers = list(
            (
                await session.exec(
                    select(EduOfferingTeacher).where(EduOfferingTeacher.offering_id.in_(offering_ids))
                )
            ).all()
        ) if offering_ids else []
        return terms, rows, teachers

    async def approved_changes(self, session, org_id: UUID, start: date, end: date):
        return list(
            (
                await session.exec(
                    select(EduScheduleChange).where(
                        EduScheduleChange.org_id == org_id,
                        EduScheduleChange.status_code == "approved",
                        or_(
                            EduScheduleChange.original_date.between(start, end),
                            EduScheduleChange.target_date.between(start, end),
                        ),
                    )
                )
            ).all()
        )

    async def assignments(self, session, task_id: UUID, user_id: UUID | None = None):
        query = select(EduLessonPlanAssignment).where(EduLessonPlanAssignment.task_id == task_id)
        if user_id:
            query = query.where(EduLessonPlanAssignment.teacher_user_id == user_id)
        return list((await session.exec(query.order_by(EduLessonPlanAssignment.teacher_name_snapshot))).all())

    async def selected_teacher_ids(self, session, task_id: UUID) -> list[UUID]:
        return list((await session.exec(select(EduLessonPlanTaskTeacher.teacher_id).where(EduLessonPlanTaskTeacher.task_id == task_id))).all())

    async def replace_task_teachers(self, session, task, teacher_ids: list[UUID], actor_id: UUID | None) -> None:
        rows = list((await session.exec(select(EduLessonPlanTaskTeacher).where(EduLessonPlanTaskTeacher.task_id == task.id))).all())
        wanted = set(teacher_ids)
        existing = {row.teacher_id: row for row in rows}
        for row in rows:
            if row.teacher_id not in wanted:
                await session.delete(row)
        for teacher_id in teacher_ids:
            if teacher_id not in existing:
                session.add(EduLessonPlanTaskTeacher(org_id=task.org_id, task_id=task.id, teacher_id=teacher_id, created_by=actor_id, updated_by=actor_id))
        await session.flush()

    async def requirement_counts(self, session, task_id: UUID, user_id: UUID | None = None):
        conditions = [EduLessonPlanRequirement.task_id == task_id]
        if user_id:
            conditions.append(
                EduLessonPlanRequirement.assignment_id.in_(
                    select(EduLessonPlanAssignment.id).where(
                        EduLessonPlanAssignment.teacher_user_id == user_id
                    )
                )
            )
        rows = (
            await session.exec(
                select(EduLessonPlanRequirement.assignment_id, EduLessonPlanRequirement.status_code, func.count())
                .where(*conditions)
                .group_by(EduLessonPlanRequirement.assignment_id, EduLessonPlanRequirement.status_code)
            )
        ).all()
        result = {}
        for assignment_id, status, count in rows:
            result.setdefault(assignment_id, {})[status] = int(count)
        return result

    async def list_requirements(self, session, task_id: UUID, params, user_id: UUID | None):
        conditions = [EduLessonPlanRequirement.task_id == task_id]
        if user_id:
            conditions.append(
                EduLessonPlanRequirement.assignment_id.in_(
                    select(EduLessonPlanAssignment.id).where(EduLessonPlanAssignment.teacher_user_id == user_id)
                )
            )
        if params.teacher_id:
            conditions.append(EduLessonPlanRequirement.teacher_id == params.teacher_id)
        if params.status_code:
            conditions.append(EduLessonPlanRequirement.status_code == params.status_code)
        query = select(EduLessonPlanRequirement).where(*conditions)
        total = (await session.exec(select(func.count()).select_from(query.subquery()))).one()
        rows = (
            await session.exec(
                query.order_by(EduLessonPlanRequirement.lesson_date, EduLessonPlanRequirement.slot_name_snapshot)
                .offset((params.page - 1) * params.page_size)
                .limit(params.page_size)
            )
        ).all()
        return list(rows), int(total)

    async def latest_submissions(self, session, requirement_ids: list[UUID]):
        if not requirement_ids:
            return {}
        latest = (
            select(
                EduLessonPlanSubmission.requirement_id,
                func.max(EduLessonPlanSubmission.version_no).label("version_no"),
            )
            .where(EduLessonPlanSubmission.requirement_id.in_(requirement_ids))
            .group_by(EduLessonPlanSubmission.requirement_id)
            .subquery()
        )
        rows = (
            await session.exec(
                select(EduLessonPlanSubmission)
                .join(
                    latest,
                    (latest.c.requirement_id == EduLessonPlanSubmission.requirement_id)
                    & (latest.c.version_no == EduLessonPlanSubmission.version_no),
                )
            )
        ).all()
        return {row.requirement_id: row for row in rows}

    async def requirement(self, session, requirement_id: UUID, user_id: UUID | None, lock=False):
        query = select(EduLessonPlanRequirement).where(EduLessonPlanRequirement.id == requirement_id)
        if user_id:
            query = query.where(
                EduLessonPlanRequirement.assignment_id.in_(
                    select(EduLessonPlanAssignment.id).where(EduLessonPlanAssignment.teacher_user_id == user_id)
                )
            )
        return (await session.exec(query.with_for_update() if lock else query)).first()

    async def requirement_by_id(self, session, requirement_id: UUID, lock: bool = False):
        query = select(EduLessonPlanRequirement).where(EduLessonPlanRequirement.id == requirement_id)
        return (await session.exec(query.with_for_update() if lock else query)).first()

    async def submission(self, session, submission_id: UUID, lock=False):
        query = select(EduLessonPlanSubmission).where(EduLessonPlanSubmission.id == submission_id)
        return (await session.exec(query.with_for_update() if lock else query)).first()

lesson_plan_repository = LessonPlanRepository()
