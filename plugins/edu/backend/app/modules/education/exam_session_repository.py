"""排考（需求 3 / B-3）与课表联动：考试场次的数据访问层。"""

from __future__ import annotations

from datetime import date
from typing import Any
from uuid import UUID

from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession
from sqlalchemy import func

from .exam_session_models import EduExamSession
from .grade_models import EduExam
from .models import EduTeacher
from app.modules.masterdata.models import MdPerson
from app.modules.user_profile.models import SysUser


async def invigilator_user_ids(
    session: AsyncSession, *, org_id: UUID, teacher_ids: set[UUID]
) -> list[UUID]:
    """仅解析本组织实际监考的存活身份及有效租户账号，不读取人员明文。"""
    if not teacher_ids:
        return []
    statement = (
        select(SysUser.id)
        .select_from(EduTeacher)
        .join(MdPerson, MdPerson.party_id == EduTeacher.party_id)
        .join(SysUser, SysUser.id == MdPerson.user_id)
        .where(
            EduTeacher.id.in_(teacher_ids), EduTeacher.org_id == org_id,
            EduTeacher.deleted_at.is_(None), EduTeacher.is_active.is_(True),
            MdPerson.deleted_at.is_(None),
            SysUser.deleted_at.is_(None), SysUser.is_active.is_(True),
        ).distinct()
    )
    return list((await session.exec(statement)).all())


def _filtered(
    *,
    org_id: UUID,
    scope: list[Any] | None,
    exam_id: UUID | None,
    offering_ids: list[UUID] | None,
    from_date: date | None,
    to_date: date | None,
    status_codes: list[str] | None,
):
    """排考列表的统一过滤条件（计数与取行必须走同一份，否则 total 会对不上）。"""
    query = select(EduExamSession).where(
        EduExamSession.org_id == org_id, EduExamSession.deleted_at.is_(None), *(scope or [])
    )
    if exam_id is not None:
        query = query.where(EduExamSession.exam_id == exam_id)
    if offering_ids:
        query = query.where(EduExamSession.offering_id.in_(offering_ids))
    if from_date:
        query = query.where(EduExamSession.session_date >= from_date)
    if to_date:
        query = query.where(EduExamSession.session_date <= to_date)
    if status_codes:
        query = query.where(EduExamSession.status_code.in_(status_codes))
    return query


async def session_by_offering_exam(
    session: AsyncSession, exam_id: UUID, offering_id: UUID, *, for_update: bool = False
) -> EduExamSession | None:
    statement = select(EduExamSession).where(
        EduExamSession.exam_id == exam_id,
        EduExamSession.offering_id == offering_id,
        EduExamSession.deleted_at.is_(None),
    )
    if for_update:
        statement = statement.with_for_update()
    return (await session.exec(statement)).first()


async def by_id(
    session: AsyncSession, session_id: UUID, *, for_update: bool = False
) -> EduExamSession | None:
    statement = select(EduExamSession).where(
        EduExamSession.id == session_id, EduExamSession.deleted_at.is_(None)
    )
    if for_update:
        statement = statement.with_for_update()
    return (await session.exec(statement)).first()


async def count_sessions(
    session: AsyncSession,
    *,
    org_id: UUID,
    scope: list[Any] | None = None,
    exam_id: UUID | None = None,
    offering_ids: list[UUID] | None = None,
    from_date: date | None = None,
    to_date: date | None = None,
    status_codes: list[str] | None = None,
) -> int:
    query = _filtered(
        org_id=org_id,
        scope=scope,
        exam_id=exam_id,
        offering_ids=offering_ids,
        from_date=from_date,
        to_date=to_date,
        status_codes=status_codes,
    )
    result = await session.exec(select(func.count()).select_from(query.subquery()))
    return int(result.one())


async def list_sessions(
    session: AsyncSession,
    *,
    org_id: UUID,
    scope: list[Any] | None = None,
    exam_id: UUID | None = None,
    offering_ids: list[UUID] | None = None,
    from_date: date | None = None,
    to_date: date | None = None,
    status_codes: list[str] | None = None,
    offset: int | None = None,
    limit: int | None = None,
) -> list[EduExamSession]:
    query = _filtered(
        org_id=org_id,
        scope=scope,
        exam_id=exam_id,
        offering_ids=offering_ids,
        from_date=from_date,
        to_date=to_date,
        status_codes=status_codes,
    ).order_by(EduExamSession.session_date, EduExamSession.start_slot_id, EduExamSession.id)
    if offset is not None:
        query = query.offset(offset)
    if limit:
        query = query.limit(limit)
    rows = await session.exec(query)
    return list(rows.all())


async def add(session: AsyncSession, row: EduExamSession) -> EduExamSession:
    session.add(row)
    await session.flush()
    await session.refresh(row)
    return row


async def update_row(session: AsyncSession, row: EduExamSession, data: dict[str, Any]) -> EduExamSession:
    for key, value in data.items():
        setattr(row, key, value)
    session.add(row)
    await session.flush()
    await session.refresh(row)
    return row


__all__ = [
    "invigilator_user_ids",
    "add",
    "by_id",
    "count_sessions",
    "list_sessions",
    "session_by_offering_exam",
    "update_row",
]


async def exam_options(session: AsyncSession, *, org_id: UUID) -> list[EduExam]:
    """考试选项限定已授权组织和未删除记录。"""
    return list((await session.exec(select(EduExam).where(
        EduExam.org_id == org_id, EduExam.deleted_at.is_(None)
    ).order_by(EduExam.start_date.desc()))).all())
