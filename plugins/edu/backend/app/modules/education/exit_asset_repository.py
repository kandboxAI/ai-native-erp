"""学生离校资产核查数据访问。"""

from __future__ import annotations

from datetime import date
from typing import Any
from uuid import UUID

from sqlalchemy import func, or_
from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

from app.auth.schemas import AuthenticatedUser
from app.auth.scope_filters import scoped_conditions
from app.framework.db.models import utc_now
from app.modules.masterdata.models import MdPerson
from app.modules.user_profile.models import SysUser

from .dormitory_models import EduDormAssignment, EduDormBed, EduDormRoom
from .exit_asset_models import EduGradAssetCheck, EduGradAssetCheckAction, EduGradAssetCheckLine
from .exit_asset_schemas import ExitAssetCheckQuery
from .models import EduClass, EduClassHeadTeacher, EduClassMember, EduStudent, EduTeacher
from .student_archive_models import EduStudentExit, EduStudentExitTask


class ExitAssetRepository:
    async def by_id(
        self, session: AsyncSession, check_id: UUID
    ) -> EduGradAssetCheck | None:
        return (
            await session.exec(
                select(EduGradAssetCheck).where(EduGradAssetCheck.id == check_id)
            )
        ).first()

    async def exit_record(self, session: AsyncSession, exit_id: UUID) -> EduStudentExit | None:
        return (
            await session.exec(
                select(EduStudentExit).where(
                    EduStudentExit.id == exit_id,
                    EduStudentExit.deleted_at.is_(None),
                )
            )
        ).first()

    async def student(self, session: AsyncSession, student_id: UUID) -> EduStudent | None:
        return (
            await session.exec(
                select(EduStudent).where(
                    EduStudent.id == student_id,
                    EduStudent.deleted_at.is_(None),
                )
            )
        ).first()

    async def student_name(self, session: AsyncSession, student: EduStudent) -> str:
        person = await session.get(MdPerson, student.party_id)
        return person.full_name if person and person.full_name else student.student_no

    async def student_user_id(self, session, student):
        person = await session.get(MdPerson, student.party_id)
        return person.user_id if person is not None and person.deleted_at is None else None

    async def current_class(
        self, session: AsyncSession, student_id: UUID, on_date: date
    ) -> tuple[EduClassMember, EduClass] | None:
        return (
            await session.exec(
                select(EduClassMember, EduClass)
                .join(EduClass, EduClass.id == EduClassMember.class_id)
                .where(
                    EduClassMember.student_id == student_id,
                    EduClassMember.valid_from <= on_date,
                    or_(EduClassMember.valid_to.is_(None), EduClassMember.valid_to > on_date),
                    EduClass.deleted_at.is_(None),
                )
                .order_by(EduClassMember.valid_from.desc())
            )
        ).first()

    async def active_assignment(
        self, session: AsyncSession, student_id: UUID
    ) -> tuple[EduDormAssignment, EduDormBed, EduDormRoom] | None:
        return (
            await session.exec(
                select(EduDormAssignment, EduDormBed, EduDormRoom)
                .join(EduDormBed, EduDormBed.id == EduDormAssignment.bed_id)
                .join(EduDormRoom, EduDormRoom.id == EduDormBed.room_id)
                .where(
                    EduDormAssignment.student_id == student_id,
                    EduDormAssignment.checkout_at.is_(None),
                )
            )
        ).first()

    async def get(
        self,
        session: AsyncSession,
        check_id: UUID,
        user: AuthenticatedUser,
        permission: str,
        *,
        for_update: bool = False,
    ) -> EduGradAssetCheck | None:
        statement = select(EduGradAssetCheck).where(
            EduGradAssetCheck.id == check_id,
            *scoped_conditions(EduGradAssetCheck, user, permission),
        )
        if for_update:
            statement = statement.with_for_update()
        return (await session.exec(statement)).first()

    async def by_exit(
        self, session: AsyncSession, exit_id: UUID, *, for_update: bool = False
    ) -> EduGradAssetCheck | None:
        statement = select(EduGradAssetCheck).where(EduGradAssetCheck.exit_id == exit_id)
        if for_update:
            statement = statement.with_for_update()
        return (await session.exec(statement)).first()

    async def list(
        self, session: AsyncSession, query: ExitAssetCheckQuery, user: AuthenticatedUser
    ) -> tuple[int, list[tuple[EduGradAssetCheck, EduStudent, MdPerson]]]:
        conditions = list(
            scoped_conditions(EduGradAssetCheck, user, "student:exit:asset_check:view")
        )
        if query.org_id:
            conditions.append(EduGradAssetCheck.org_id == query.org_id)
        if query.status_code:
            conditions.append(EduGradAssetCheck.status_code == query.status_code)
        if query.student_id:
            conditions.append(EduGradAssetCheck.student_id == query.student_id)
        if query.has_dormitory_assignment is not None:
            conditions.append(
                EduGradAssetCheck.has_dormitory_assignment == query.has_dormitory_assignment
            )
        if query.keyword:
            word = f"%{query.keyword.strip()}%"
            conditions.append(
                or_(
                    EduStudent.student_no.ilike(word),
                    MdPerson.full_name.ilike(word),
                    EduGradAssetCheck.class_name_snapshot.ilike(word),
                    EduGradAssetCheck.dorm_room_snapshot.ilike(word),
                )
            )
        statement = (
            select(EduGradAssetCheck, EduStudent, MdPerson)
            .join(EduStudent, EduStudent.id == EduGradAssetCheck.student_id)
            .join(MdPerson, MdPerson.party_id == EduStudent.party_id)
            .where(*conditions)
        )
        total = (await session.exec(select(func.count()).select_from(statement.subquery()))).one()
        rows = (
            await session.exec(
                statement.order_by(EduGradAssetCheck.created_at.desc())
                .offset((query.page - 1) * query.page_size)
                .limit(query.page_size)
            )
        ).all()
        return int(total or 0), list(rows)

    async def lines(self, session: AsyncSession, check_id: UUID) -> list[EduGradAssetCheckLine]:
        return list(
            (
                await session.exec(
                    select(EduGradAssetCheckLine)
                    .where(EduGradAssetCheckLine.check_id == check_id)
                    .order_by(EduGradAssetCheckLine.sort_no, EduGradAssetCheckLine.created_at)
                )
            ).all()
        )

    async def actions(self, session: AsyncSession, check_id: UUID) -> list[dict[str, Any]]:
        rows = (
            await session.execute(
                select(EduGradAssetCheckAction, SysUser.display_name.label("actor_name"))
                .join(SysUser, SysUser.id == EduGradAssetCheckAction.actor_user_id, isouter=True)
                .where(EduGradAssetCheckAction.check_id == check_id)
                .order_by(EduGradAssetCheckAction.created_at, EduGradAssetCheckAction.id)
            )
        ).mappings().all()
        return [dict(row) for row in rows]

    async def head_teacher_user_ids(
        self, session: AsyncSession, class_id: UUID | None
    ) -> list[UUID]:
        if class_id is None:
            return []
        today = date.today()
        rows = (
            await session.exec(
                select(MdPerson.user_id)
                .join(EduTeacher, EduTeacher.party_id == MdPerson.party_id)
                .join(EduClassHeadTeacher, EduClassHeadTeacher.teacher_id == EduTeacher.id)
                .where(
                    EduClassHeadTeacher.class_id == class_id,
                    EduClassHeadTeacher.valid_from <= today,
                    or_(
                        EduClassHeadTeacher.valid_to.is_(None),
                        EduClassHeadTeacher.valid_to > today,
                    ),
                    MdPerson.user_id.is_not(None),
                )
            )
        ).all()
        return list(dict.fromkeys(rows))

    async def confirm_exit_tasks(
        self, session: AsyncSession, check: EduGradAssetCheck, user_id: UUID, note: str
    ) -> None:
        rows = (
            await session.exec(
                select(EduStudentExitTask)
                .where(
                    EduStudentExitTask.exit_id == check.exit_id,
                    EduStudentExitTask.department_code.in_(["logistics", "assets"]),
                    EduStudentExitTask.deleted_at.is_(None),
                )
                .with_for_update()
            )
        ).all()
        now = utc_now()
        for row in rows:
            row.status = "confirmed"
            row.note = note
            row.confirmed_at = now
            row.confirmed_by = user_id
            row.updated_at = now
            row.updated_by = user_id
            session.add(row)


exit_asset_repository = ExitAssetRepository()
