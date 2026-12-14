"""调代课申请的数据访问；流程记录写入通用操作日志（audit_operation_log）。"""

from __future__ import annotations

import json
from datetime import date
from typing import Any
from uuid import UUID

from sqlalchemy import and_, func, or_
from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

from app.auth.schemas import AuthenticatedUser
from app.auth.scope_filters import scoped_conditions
from app.modules.operation_log.models import AuditOperationLog

from .models import (
    EduCourseOffering,
    EduScheduleEntry,
    EduSchedulePlan,
    EduTeacherCourse,
    EduTeacherScheduleProfile,
)
from .schedule_change_models import EduScheduleChange
from .schemas import ScheduleChangeListQuery

ACTIVE_STATUSES = {"pending_counterpart", "pending_approval", "approved"}
AUDIT_MODULE = "education"
AUDIT_PREFIX = "schedule_change:"
COVER_CAPABILITIES = ("primary", "qualified", "substitute")


class ScheduleChangeRepository:
    async def actor_name(self, session, user_id: UUID | None) -> str | None:
        """已授权流程操作人的展示名；只读取本次动作对应用户，不扩大业务范围。"""
        if user_id is None:
            return None
        from app.modules.user_profile.models import SysUser
        from app.modules.masterdata.models import MdPerson
        row = (await session.exec(select(SysUser.display_name, MdPerson.full_name)
            .outerjoin(MdPerson, and_(MdPerson.user_id == SysUser.id, MdPerson.deleted_at.is_(None)))
            .where(SysUser.id == user_id, SysUser.deleted_at.is_(None)))).first()
        return (row[1] or row[0]) if row else None

    async def source_plan(self, session, org_id, entry_id):
        """只读历史来源；已归档/软删方案仍被历史申请引用，不拿今天版本替换。"""
        return (await session.exec(select(EduSchedulePlan).join(EduScheduleEntry,
            EduScheduleEntry.plan_id == EduSchedulePlan.id).where(
            EduScheduleEntry.id == entry_id, EduScheduleEntry.org_id == org_id,
            EduSchedulePlan.org_id == org_id))).one_or_none()

    async def list_changes(
        self,
        session: AsyncSession,
        org_id: UUID,
        params: ScheduleChangeListQuery,
        current_user: AuthenticatedUser | None = None,
        permission_key: str | None = None,
    ) -> tuple[list[EduScheduleChange], int]:
        conditions: list[Any] = [EduScheduleChange.org_id == org_id]
        if current_user is not None and permission_key is not None:
            conditions.extend(scoped_conditions(EduScheduleChange, current_user, permission_key))
        if params.status_code:
            conditions.append(EduScheduleChange.status_code == params.status_code)
        if params.change_type_code:
            conditions.append(EduScheduleChange.change_type_code == params.change_type_code)
        if params.applicant_teacher_id:
            conditions.append(EduScheduleChange.applicant_teacher_id == params.applicant_teacher_id)
        if params.counterpart_teacher_id:
            conditions.append(EduScheduleChange.counterpart_teacher_id == params.counterpart_teacher_id)
        if params.keyword:
            keyword = f"%{params.keyword.strip()}%"
            conditions.append(or_(EduScheduleChange.change_no.ilike(keyword), EduScheduleChange.reason.ilike(keyword)))
        if params.class_id:
            conditions.append(
                EduScheduleChange.original_entry_id.in_(
                    select(EduScheduleEntry.id)
                    .join(EduCourseOffering, EduCourseOffering.id == EduScheduleEntry.offering_id)
                    .where(EduCourseOffering.class_id == params.class_id)
                )
            )
        total = (await session.exec(select(func.count()).select_from(EduScheduleChange).where(*conditions))).one()
        rows = (
            await session.exec(
                select(EduScheduleChange)
                .where(*conditions)
                .order_by(EduScheduleChange.created_at.desc())
                .offset((params.page - 1) * params.page_size)
                .limit(params.page_size)
            )
        ).all()
        return list(rows), int(total or 0)

    async def change(self, session: AsyncSession, org_id: UUID, change_id: UUID, *, for_update: bool = False,
                     user=None, permission: str = "education:schedule-change:view") -> EduScheduleChange | None:
        statement = select(EduScheduleChange).where(EduScheduleChange.id == change_id, EduScheduleChange.org_id == org_id)
        if user is not None:
            statement = statement.where(*scoped_conditions(EduScheduleChange, user, permission))
        if for_update:
            statement = statement.with_for_update()
        return (await session.exec(statement)).first()

    async def add_change(self, session: AsyncSession, data: dict[str, Any]) -> EduScheduleChange:
        row = EduScheduleChange(**data)
        session.add(row)
        await session.flush()
        return row

    async def update_change(self, session: AsyncSession, row: EduScheduleChange, data: dict[str, Any]) -> EduScheduleChange:
        for key, value in data.items():
            setattr(row, key, value)
        session.add(row)
        await session.flush()
        return row

    async def add_audit(
        self,
        session: AsyncSession,
        row: EduScheduleChange,
        *,
        event: str,
        action_code: str,
        actor_user_id: UUID | None,
        from_status: str | None,
        to_status: str,
        note: str | None,
        actor_teacher_id: UUID | None = None,
    ) -> None:
        content = {
            "event": f"{AUDIT_PREFIX}{event}",
            "from_status": from_status,
            "to_status": to_status,
            "note": note,
            "actor_teacher_id": str(actor_teacher_id) if actor_teacher_id else None,
        }
        session.add(
            AuditOperationLog(
                org_id=row.org_id,
                module_code=AUDIT_MODULE,
                action_code=action_code,
                target_id=row.id,
                actor_user_id=actor_user_id,
                content=json.dumps(content, ensure_ascii=False),
                created_by=actor_user_id,
            )
        )
        await session.flush()

    async def audits(self, session: AsyncSession, change_id: UUID) -> list[dict[str, Any]]:
        rows = (
            await session.exec(
                select(AuditOperationLog)
                .where(AuditOperationLog.target_id == change_id, AuditOperationLog.module_code == AUDIT_MODULE)
                .order_by(AuditOperationLog.created_at.asc())
            )
        ).all()
        result = []
        for row in rows:
            try:
                content = json.loads(row.content or "{}")
            except ValueError:
                continue
            event = str(content.get("event") or "")
            if not event.startswith(AUDIT_PREFIX):
                continue
            result.append(
                {
                    "id": str(row.id),
                    "event": event.removeprefix(AUDIT_PREFIX),
                    "actor_user_id": str(row.actor_user_id) if row.actor_user_id else None,
                    "actor_teacher_id": content.get("actor_teacher_id"),
                    "from_status": content.get("from_status"),
                    "to_status": content.get("to_status"),
                    "note": content.get("note"),
                    "created_at": row.created_at.isoformat() if row.created_at else None,
                }
            )
        return result

    async def occurrence_is_active(
        self, session: AsyncSession, org_id: UUID, entry_id: UUID, occurrence_date: date, *, exclude_id: UUID | None = None
    ) -> bool:
        conditions: list[Any] = [
            EduScheduleChange.org_id == org_id,
            EduScheduleChange.status_code.in_(ACTIVE_STATUSES),
            or_(
                (EduScheduleChange.original_entry_id == entry_id) & (EduScheduleChange.original_date == occurrence_date),
                (EduScheduleChange.target_entry_id == entry_id) & (EduScheduleChange.target_date == occurrence_date),
            ),
        ]
        if exclude_id:
            conditions.append(EduScheduleChange.id != exclude_id)
        return (await session.exec(select(EduScheduleChange.id).where(*conditions).limit(1))).first() is not None

    async def approved_between(self, session: AsyncSession, org_id: UUID, start_date: date, end_date: date) -> list[EduScheduleChange]:
        rows = (
            await session.exec(
                select(EduScheduleChange)
                .where(
                    EduScheduleChange.org_id == org_id,
                    EduScheduleChange.status_code == "approved",
                    or_(
                        EduScheduleChange.original_date.between(start_date, end_date),
                        EduScheduleChange.target_date.between(start_date, end_date),
                    ),
                )
                .order_by(EduScheduleChange.original_date.asc())
            )
        ).all()
        return list(rows)

    async def teacher_can_cover_course(self, session: AsyncSession, org_id: UUID, teacher_id: UUID, course_id: UUID) -> bool:
        found = (
            await session.exec(
                select(EduTeacherCourse.id).where(
                    EduTeacherCourse.org_id == org_id,
                    EduTeacherCourse.teacher_id == teacher_id,
                    EduTeacherCourse.course_id == course_id,
                    EduTeacherCourse.capability_code.in_(COVER_CAPABILITIES),
                )
            )
        ).first()
        return found is not None

    async def cover_teachers_by_course(self, session, org_id, course_ids, teacher_ids):
        """仅查询已授权课次涉及的课程及上下文中的在岗教师能力。"""
        result = {str(course_id): [] for course_id in course_ids}
        if not course_ids or not teacher_ids:
            return result
        rows = (await session.exec(select(EduTeacherCourse.course_id, EduTeacherCourse.teacher_id).where(
            EduTeacherCourse.org_id == org_id,
            EduTeacherCourse.course_id.in_(course_ids),
            EduTeacherCourse.teacher_id.in_(teacher_ids),
            EduTeacherCourse.capability_code.in_(COVER_CAPABILITIES),
        ))).all()
        for course_id, teacher_id in rows:
            result[str(course_id)].append(str(teacher_id))
        return result

    async def teacher_schedule_profile(self, session: AsyncSession, org_id: UUID, teacher_id: UUID) -> EduTeacherScheduleProfile | None:
        return (
            await session.exec(
                select(EduTeacherScheduleProfile).where(
                    EduTeacherScheduleProfile.org_id == org_id,
                    EduTeacherScheduleProfile.teacher_id == teacher_id,
                    EduTeacherScheduleProfile.is_active.is_(True),
                )
            )
        ).first()


schedule_change_repository = ScheduleChangeRepository()


__all__ = ["ACTIVE_STATUSES", "schedule_change_repository"]
