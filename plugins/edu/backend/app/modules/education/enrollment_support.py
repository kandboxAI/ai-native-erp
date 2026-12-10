"""招生报到公开能力：同事务内按专业+届编班、复用 party 建档并开通账号（不 commit）。"""

from __future__ import annotations

import re
from datetime import date
from uuid import UUID

from sqlalchemy import distinct, func, or_
from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

from app.auth.schemas import AuthenticatedUser
from app.core.exceptions import AppException
from app.framework.db.models import utc_now
from app.modules.masterdata.models import MdPerson

from .models import EduClass, EduClassMajor, EduClassMember, EduRegistration, EduStudent
from .repository import primary_mobiles, sync_validity_link
from .student_account import provision_student_account


async def enrollment_class_options(
    session: AsyncSession,
    *,
    org_id: UUID,
    major_id: UUID,
    cohort: int,
) -> list[tuple[EduClass, int]]:
    """查询匹配班级及当前在班学生人数，按班号稳定排序。"""
    today = date.today()
    size = (
        select(func.count(distinct(EduClassMember.student_id)))
        .join(EduStudent, EduStudent.id == EduClassMember.student_id)
        .where(
            EduClassMember.class_id == EduClass.id,
            EduClassMember.org_id == org_id,
            EduClassMember.valid_from <= today,
            or_(EduClassMember.valid_to.is_(None), EduClassMember.valid_to > today),
            EduStudent.org_id == org_id,
            EduStudent.is_active.is_(True),
            EduStudent.deleted_at.is_(None),
        ).correlate(EduClass).scalar_subquery()
    )
    query = select(EduClass, size).where(
        EduClass.org_id == org_id,
        EduClass.cohort == cohort,
        EduClass.deleted_at.is_(None),
        EduClass.is_active.is_(True),
        EduClass.id.in_(select(EduClassMajor.class_id).where(
            EduClassMajor.org_id == org_id, EduClassMajor.major_id == major_id,
        )),
    ).order_by(EduClass.class_no, EduClass.id)
    options = (await session.exec(query)).all()
    if not options:
        raise AppException(f"未找到匹配专业与届（{cohort}）的启用班级，请先维护班级及班级专业", 409)
    return options


async def allocate_student_no(session: AsyncSession, *, org_id: UUID, cohort: int) -> str:
    """生成学号：{cohort}{4 位序号}，在同校同前缀下递增。"""
    prefix = str(cohort)
    pattern = re.compile(rf"^{re.escape(prefix)}(\d{{4}})$")
    existing = (
        await session.exec(
            select(EduStudent.student_no)
            .where(
                EduStudent.org_id == org_id,
                EduStudent.deleted_at.is_(None),
                EduStudent.student_no.like(f"{prefix}%"),
            )
            .order_by(EduStudent.student_no.desc())
            .with_for_update()
        )
    ).all()
    max_seq = 0
    for student_no in existing:
        matched = pattern.match(str(student_no))
        if matched:
            max_seq = max(max_seq, int(matched.group(1)))
    next_seq = max_seq + 1
    if next_seq > 9999:
        raise AppException(f"届 {cohort} 的学号序号已用尽", status_code=409)
    return f"{prefix}{next_seq:04d}"


async def create_student_from_party(
    session: AsyncSession,
    *,
    party_id: UUID,
    org_id: UUID,
    admission_date: date,
    class_id: UUID,
    major_id: UUID,
    cohort: int,
    current_user: AuthenticatedUser,
    permission: str,
    admissions_teacher_id: UUID | None = None,
    student_no: str | None = None,
) -> EduStudent:
    """复用已有人员建在校学生、学籍、编班并开通登录；调用方负责事务提交。"""
    person = await session.get(MdPerson, party_id)
    if person is None or person.deleted_at is not None:
        raise AppException("申请人档案不存在或已删除", status_code=409)
    existing = (
        await session.exec(
            select(EduStudent).where(
                EduStudent.party_id == party_id,
                EduStudent.org_id == org_id,
                EduStudent.deleted_at.is_(None),
            )
        )
    ).first()
    if existing is not None:
        raise AppException(
            f"人员已在本校建档（学号 {existing.student_no}），不能重复入学",
            status_code=409,
        )
    no = student_no or await allocate_student_no(session, org_id=org_id, cohort=cohort)
    clash = (
        await session.exec(
            select(EduStudent.id).where(
                EduStudent.org_id == org_id,
                EduStudent.student_no == no,
                EduStudent.deleted_at.is_(None),
            )
        )
    ).first()
    if clash is not None:
        raise AppException(f"学号“{no}”已被占用", status_code=409)

    actor = current_user.user_id
    now = utc_now()
    student = EduStudent(
        org_id=org_id,
        party_id=party_id,
        student_no=no,
        admission_date=admission_date,
        admissions_teacher_id=admissions_teacher_id,
        is_work_study=False,
        is_active=True,
        status_code="enrolled",
        created_by=actor,
        updated_by=actor,
        created_at=now,
        updated_at=now,
    )
    session.add(student)
    await session.flush()

    session.add(
        EduRegistration(
            org_id=org_id,
            student_id=student.id,
            cohort=cohort,
            major_id=major_id,
            status_code="enrolled",
            valid_from=admission_date,
            created_by=actor,
            updated_by=actor,
        )
    )
    await sync_validity_link(
        session,
        EduClassMember,
        owner={"student_id": student.id},
        value_column="class_id",
        new_value=class_id,
        org_id=org_id,
        actor_id=actor,
        start=admission_date if admission_date <= date.today() else date.today(),
        extra={"member_role_code": "student"},
        current_user=current_user,
        permission=permission,
        authorized_member=student,
    )
    await provision_student_account(
        session,
        person=person,
        mobile=(await primary_mobiles(session, [party_id])).get(party_id),
        display_name=person.full_name,
        org_id=org_id,
        current_user=current_user,
    )
    await session.flush()
    return student
