"""听评课的数据访问（edu_eval_lesson_template / task / assignment / score）。"""

from __future__ import annotations

from .schedule_release_repository import effective_plan_condition
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import delete, false, func, or_
from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

from app.auth.schemas import AuthenticatedUser
from app.auth.scope_filters import register_related_scope
from app.modules.masterdata.models import MdPerson
from app.modules.permission.models import SysPermission
from app.modules.role.models import SysRole
from app.modules.role_permission.models import SysRolePermission
from app.modules.user_profile.models import SysUser
from app.modules.user_role.models import SysUserRole

from .evaluation_support import EvaluationRepositoryBase, alive, teacher_party_condition
from .lesson_evaluation_models import (
    EduLessonEvaluationAssignment,
    EduLessonEvaluationScore,
    EduLessonEvaluationTask,
    EduLessonEvaluationTemplate,
)
from .lesson_evaluation_schemas import LessonEvaluationTaskListQuery, LessonEvaluationTemplateListQuery
from .models import (
    EduClass,
    EduCourse,
    EduCourseOffering,
    EduRoom,
    EduScheduleEntry,
    EduSchedulePlan,
    EduTeacher,
    EduTerm,
    EduTimeSlot,
)

ACTIVE_ASSIGNMENT_STATUSES = ("pending_evaluation", "evaluating", "returned")


def _assigned_condition(task_table, user: AuthenticatedUser):
    return (
        select(EduLessonEvaluationAssignment.id)
        .where(EduLessonEvaluationAssignment.task_id == task_table.id, EduLessonEvaluationAssignment.evaluator_user_id == user.user_id)
        .exists()
    )


def _taught_condition(task_table, user: AuthenticatedUser):
    """授课教师可提前查看已发布安排；评价内容由序列化层限制为审核通过。"""
    if user.party_id is None:
        return false()
    return teacher_party_condition(task_table.teacher_id, user) & task_table.status_code.notin_(["draft", "voided"])


def _task_related(table, user: AuthenticatedUser):
    return or_(_assigned_condition(table, user), _taught_condition(table, user))


register_related_scope("edu_eval_lesson_task", _task_related)


class LessonEvaluationRepository(EvaluationRepositoryBase):
    async def repair_demo_task_orgs(self, session, task_nos, actor_id) -> int:
        """仅修复管理员创建的既定演示任务，连同本模块明细保持同一归属。"""
        rows = (await session.exec(
            select(EduLessonEvaluationTask, EduCourseOffering, EduLessonEvaluationTemplate)
            .join(EduScheduleEntry, EduScheduleEntry.id == EduLessonEvaluationTask.schedule_entry_id)
            .join(EduCourseOffering, EduCourseOffering.id == EduScheduleEntry.offering_id)
            .join(EduLessonEvaluationTemplate, EduLessonEvaluationTemplate.id == EduLessonEvaluationTask.template_id)
            .where(EduLessonEvaluationTask.task_no.in_(task_nos),
                EduLessonEvaluationTask.created_by == actor_id,
                EduLessonEvaluationTask.remark.startswith("[演示]"),
                EduLessonEvaluationTask.org_id == EduLessonEvaluationTemplate.org_id,
                EduLessonEvaluationTask.org_id != EduCourseOffering.org_id)
        )).all()
        for task, offering, _template in rows:
            old_org_id = task.org_id
            await self.update(session, task, {"org_id": offering.org_id, "updated_by": actor_id})
            assignments = await self.assignments(session, [task.id])
            for assignment in assignments:
                await self.update(session, assignment, {"org_id": offering.org_id, "updated_by": actor_id})
            scores = await self.scores(session, [item.id for item in assignments])
            for assignment_scores in scores.values():
                for score in assignment_scores:
                    await self.update(session, score, {"org_id": offering.org_id, "updated_by": actor_id})
            await self.add_audit(session, org_id=offering.org_id, actor_user_id=actor_id,
                action_code="update", content=f"修正演示听评课任务组织归属：{old_org_id} → {offering.org_id}", target_id=task.id)
        return len(rows)

    # ───────── 模板 ─────────
    async def list_templates(self, session: AsyncSession, params: LessonEvaluationTemplateListQuery, scope: list[Any]) -> list[EduLessonEvaluationTemplate]:
        conditions: list[Any] = [*alive(EduLessonEvaluationTemplate), *scope]
        if params.is_active is not None:
            conditions.append(EduLessonEvaluationTemplate.is_active.is_(params.is_active))
        if params.keyword:
            keyword = f"%{params.keyword.strip()}%"
            conditions.append(or_(EduLessonEvaluationTemplate.template_name.ilike(keyword), EduLessonEvaluationTemplate.description.ilike(keyword)))
        rows = await session.exec(
            select(EduLessonEvaluationTemplate)
            .where(*conditions)
            .order_by(EduLessonEvaluationTemplate.is_active.desc(), EduLessonEvaluationTemplate.updated_at.desc())
        )
        return list(rows.all())

    async def template(self, session: AsyncSession, template_id: UUID, *, for_update: bool = False) -> EduLessonEvaluationTemplate | None:
        statement = select(EduLessonEvaluationTemplate).where(EduLessonEvaluationTemplate.id == template_id, *alive(EduLessonEvaluationTemplate))
        if for_update:
            statement = statement.with_for_update()
        return (await session.exec(statement)).first()

    async def template_by_name(self, session: AsyncSession, org_id: UUID, name: str) -> EduLessonEvaluationTemplate | None:
        return (
            await session.exec(
                select(EduLessonEvaluationTemplate).where(
                    EduLessonEvaluationTemplate.org_id == org_id,
                    EduLessonEvaluationTemplate.template_name == name,
                    *alive(EduLessonEvaluationTemplate),
                )
            )
        ).first()

    async def template_names(self, session: AsyncSession, org_id: UUID) -> set[str]:
        rows = await session.exec(
            select(EduLessonEvaluationTemplate.template_name).where(EduLessonEvaluationTemplate.org_id == org_id, *alive(EduLessonEvaluationTemplate))
        )
        return set(rows.all())

    async def template_is_used(self, session: AsyncSession, template_id: UUID) -> bool:
        found = (await session.exec(select(EduLessonEvaluationTask.id).where(EduLessonEvaluationTask.template_id == template_id).limit(1))).first()
        return found is not None

    # ───────── 课表 ─────────
    async def current_term(self, session: AsyncSession) -> EduTerm | None:
        return (
            await session.exec(
                select(EduTerm).where(EduTerm.is_current.is_(True), *alive(EduTerm)).order_by(EduTerm.start_date.desc()).limit(1)
            )
        ).first()

    async def published_plan(self, session: AsyncSession, term_id: UUID) -> EduSchedulePlan | None:
        return (
            await session.exec(
                select(EduSchedulePlan)
                .where(EduSchedulePlan.term_id == term_id, await effective_plan_condition(session), *alive(EduSchedulePlan))
                .order_by(EduSchedulePlan.is_current.desc(), EduSchedulePlan.published_at.desc().nulls_last(), EduSchedulePlan.version_no.desc())
                .limit(1)
            )
        ).first()

    def _entry_statement(self):
        return (
            select(EduScheduleEntry, EduCourseOffering, EduClass, EduCourse, EduRoom, EduTimeSlot, EduSchedulePlan)
            .join(EduCourseOffering, EduCourseOffering.id == EduScheduleEntry.offering_id)
            .join(EduClass, EduClass.id == EduCourseOffering.class_id)
            .join(EduCourse, EduCourse.id == EduCourseOffering.course_id)
            .join(EduSchedulePlan, EduSchedulePlan.id == EduScheduleEntry.plan_id)
            .join(EduTimeSlot, EduTimeSlot.id == EduScheduleEntry.start_slot_id, isouter=True)
            .join(EduRoom, EduRoom.id == EduScheduleEntry.room_id, isouter=True)
        )

    async def plan_entries(self, session: AsyncSession, plan_id: UUID):
        rows = await session.exec(
            self._entry_statement().where(EduScheduleEntry.plan_id == plan_id).order_by(EduScheduleEntry.weekday, EduTimeSlot.sort_no, EduClass.class_no)
        )
        return list(rows.all())

    async def entry_context(self, session: AsyncSession, entry_ids: list[UUID]):
        ids = list({item for item in entry_ids if item})
        if not ids:
            return {}
        rows = await session.exec(self._entry_statement().where(EduScheduleEntry.id.in_(ids)))
        return {row[0].id: row for row in rows.all()}

    # ───────── 任务 ─────────
    async def list_tasks(
        self, session: AsyncSession, params: LessonEvaluationTaskListQuery, scope: list[Any], user: AuthenticatedUser
    ) -> tuple[list[EduLessonEvaluationTask], int]:
        conditions: list[Any] = list(scope)
        if params.status_code:
            conditions.append(EduLessonEvaluationTask.status_code == params.status_code)
        if params.evaluation_type_code:
            conditions.append(EduLessonEvaluationTask.evaluation_type_code == params.evaluation_type_code)
        if params.teacher_id:
            conditions.append(EduLessonEvaluationTask.teacher_id == params.teacher_id)
        if params.keyword:
            keyword = f"%{params.keyword.strip()}%"
            conditions.append(or_(EduLessonEvaluationTask.task_no.ilike(keyword), EduLessonEvaluationTask.remark.ilike(keyword)))
        if params.mine == "assigned":
            conditions.append(_assigned_condition(EduLessonEvaluationTask, user))
        elif params.mine == "taught":
            conditions.append(_taught_condition(EduLessonEvaluationTask, user))
        total = (await session.exec(select(func.count(EduLessonEvaluationTask.id)).where(*conditions))).one()
        rows = await session.exec(
            select(EduLessonEvaluationTask)
            .where(*conditions)
            .order_by(EduLessonEvaluationTask.scheduled_date.desc(), EduLessonEvaluationTask.created_at.desc())
            .offset((params.page - 1) * params.page_size)
            .limit(params.page_size)
        )
        return list(rows.all()), int(total or 0)

    async def task(self, session: AsyncSession, task_id: UUID, scope: list[Any] | None = None, *, for_update: bool = False) -> EduLessonEvaluationTask | None:
        statement = select(EduLessonEvaluationTask).where(EduLessonEvaluationTask.id == task_id, *(scope or []))
        if for_update:
            statement = statement.with_for_update()
        return (await session.exec(statement)).first()

    async def task_by_no(self, session: AsyncSession, org_id: UUID, task_no: str) -> EduLessonEvaluationTask | None:
        return (
            await session.exec(select(EduLessonEvaluationTask).where(EduLessonEvaluationTask.org_id == org_id, EduLessonEvaluationTask.task_no == task_no))
        ).first()

    async def delete_assignments(self, session: AsyncSession, task_id: UUID) -> None:
        assignment_ids = select(EduLessonEvaluationAssignment.id).where(EduLessonEvaluationAssignment.task_id == task_id)
        await session.exec(delete(EduLessonEvaluationScore).where(EduLessonEvaluationScore.assignment_id.in_(assignment_ids)))
        await session.exec(delete(EduLessonEvaluationAssignment).where(EduLessonEvaluationAssignment.task_id == task_id))
        await session.flush()

    async def delete_task(self, session: AsyncSession, row: EduLessonEvaluationTask) -> None:
        await self.delete_assignments(session, row.id)
        await session.delete(row)
        await session.flush()

    # ───────── 评课记录 ─────────
    async def assignments(self, session: AsyncSession, task_ids: list[UUID]) -> list[EduLessonEvaluationAssignment]:
        if not task_ids:
            return []
        rows = await session.exec(
            select(EduLessonEvaluationAssignment)
            .where(EduLessonEvaluationAssignment.task_id.in_(task_ids))
            .order_by(EduLessonEvaluationAssignment.created_at, EduLessonEvaluationAssignment.id)
        )
        return list(rows.all())

    async def assignment(self, session: AsyncSession, assignment_id: UUID, *, for_update: bool = False) -> EduLessonEvaluationAssignment | None:
        statement = select(EduLessonEvaluationAssignment).where(EduLessonEvaluationAssignment.id == assignment_id)
        if for_update:
            statement = statement.with_for_update()
        return (await session.exec(statement)).first()

    async def scores(self, session: AsyncSession, assignment_ids: list[UUID]) -> dict[UUID, list[EduLessonEvaluationScore]]:
        if not assignment_ids:
            return {}
        rows = await session.exec(select(EduLessonEvaluationScore).where(EduLessonEvaluationScore.assignment_id.in_(assignment_ids)))
        result: dict[UUID, list[EduLessonEvaluationScore]] = {}
        for row in rows.all():
            result.setdefault(row.assignment_id, []).append(row)
        return result

    async def replace_scores(self, session: AsyncSession, assignment: EduLessonEvaluationAssignment, rows: list[EduLessonEvaluationScore]) -> None:
        existing = {row.dimension_key: row for row in (await self.scores(session, [assignment.id])).get(assignment.id, [])}
        keep = {row.dimension_key for row in rows}
        for key, row in existing.items():
            if key not in keep:
                await session.delete(row)
        for row in rows:
            current = existing.get(row.dimension_key)
            if current is None:
                session.add(row)
            else:
                current.score_value = row.score_value
                current.dimension_name_snapshot = row.dimension_name_snapshot
                current.updated_by = row.updated_by
                session.add(current)
        await session.flush()

    async def eligible_evaluators(self, session: AsyncSession, permission_key: str) -> list[tuple[SysUser, str | None, EduTeacher | None]]:
        """拥有评课权限的启用用户（按权限，不按角色），以及其教师身份。"""
        user_ids = (
            await session.exec(
                select(SysUserRole.user_id)
                .join(SysRole, SysRole.id == SysUserRole.role_id)
                .join(SysRolePermission, SysRolePermission.role_id == SysUserRole.role_id)
                .join(SysPermission, SysPermission.id == SysRolePermission.permission_id)
                .where(SysPermission.permission_key == permission_key, *alive(SysRole, SysPermission))
                .distinct()
            )
        ).all()
        if not user_ids:
            return []
        rows = await session.exec(
            select(SysUser, MdPerson.full_name, EduTeacher)
            .join(MdPerson, MdPerson.user_id == SysUser.id, isouter=True)
            .join(EduTeacher, (EduTeacher.party_id == MdPerson.party_id) & EduTeacher.deleted_at.is_(None) & (EduTeacher.is_active.is_(True)), isouter=True)
            .where(SysUser.id.in_(list(user_ids)), SysUser.is_active.is_(True), *alive(SysUser))
            .order_by(SysUser.display_name)
        )
        result: dict[UUID, tuple[SysUser, str | None, EduTeacher | None]] = {}
        for user, full_name, teacher in rows.all():
            result.setdefault(user.id, (user, full_name, teacher))
        return list(result.values())

    async def due_reminder_rows(self, session: AsyncSession, now: datetime, until: datetime):
        rows = await session.exec(
            select(EduLessonEvaluationAssignment, EduLessonEvaluationTask)
            .join(EduLessonEvaluationTask, EduLessonEvaluationTask.id == EduLessonEvaluationAssignment.task_id)
            .where(
                EduLessonEvaluationAssignment.status_code.in_(ACTIVE_ASSIGNMENT_STATUSES),
                EduLessonEvaluationTask.status_code.notin_(["draft", "voided"]),
                EduLessonEvaluationTask.deadline_at > now,
                EduLessonEvaluationTask.deadline_at <= until,
            )
        )
        return list(rows.all())


lesson_evaluation_repository = LessonEvaluationRepository()

__all__ = ["ACTIVE_ASSIGNMENT_STATUSES", "LessonEvaluationRepository", "lesson_evaluation_repository"]
