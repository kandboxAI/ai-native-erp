"""教师请假（需求 4 / B-4）数据访问层。

只读教师、课表、任课能力；写入教师自己的两张表 ``edu_teacher_leave*`` 与
调代课单（后者经``edu_sched_change`` 模型写入，与调课模块共用同一张表）。
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import delete, func, or_
from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

from app.auth.scope_filters import register_related_scope, scoped_conditions
from app.framework.datetime_local import LOCAL_TIMEZONE
from app.modules.masterdata.models import MdPerson

from .models import (
    EduClass,
    EduCourse,
    EduCourseOffering,
    EduScheduleEntry,
    EduTeacher,
    EduTeacherCourse,
    EduTeacherScheduleProfile,
)
from .teacher_leave_models import EduTeacherLeave, EduTeacherLeaveItem


def my_teacher_ids(user):
    """按 ``party_id`` 反查本人教师档案（不按角色编号）。"""
    from .scope import my_teacher_ids as _ids

    return _ids(user)


async def teacher_by_id(session: AsyncSession, teacher_id: UUID) -> EduTeacher | None:
    return (
        await session.exec(
            select(EduTeacher).where(EduTeacher.id == teacher_id, EduTeacher.deleted_at.is_(None))
        )
    ).first()


async def teachers_of_leave(session: AsyncSession, leave: EduTeacherLeave) -> EduTeacher | None:
    return await teacher_by_id(session, leave.teacher_id)


async def summary_records(session, *, user, permission, org_id, first, last, keyword=None):
    """汇总授权独立于审批权；保留已离职教师的批准记录，不返回事由或附件。"""
    statement = (select(EduTeacherLeave, EduTeacher.teacher_no, MdPerson.full_name)
        .outerjoin(EduTeacher, (EduTeacher.id == EduTeacherLeave.teacher_id) &
                   (EduTeacher.org_id == EduTeacherLeave.org_id) & EduTeacher.deleted_at.is_(None))
        .outerjoin(MdPerson, (MdPerson.party_id == EduTeacher.party_id) & MdPerson.deleted_at.is_(None))
        .where(EduTeacherLeave.deleted_at.is_(None), EduTeacherLeave.org_id == org_id,
            EduTeacherLeave.status_code == "approved",
            EduTeacherLeave.from_at < datetime.combine(last + timedelta(days=1), datetime.min.time(), tzinfo=LOCAL_TIMEZONE),
            EduTeacherLeave.to_at >= datetime.combine(first, datetime.min.time(), tzinfo=LOCAL_TIMEZONE),
            *scoped_conditions(EduTeacherLeave, user, permission)))
    if keyword and keyword.strip():
        pattern = "%" + keyword.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        statement = statement.where(or_(EduTeacher.teacher_no.ilike(pattern, escape="\\"),
                                        MdPerson.full_name.ilike(pattern, escape="\\")))
    return list((await session.exec(statement.order_by(EduTeacherLeave.from_at, EduTeacherLeave.id))).all())


async def summary_items(session, *, user, permission, org_id, first, last, leave_ids):
    """批量读取授权请假单在统计月份内的课次快照，不重查当前课表。"""
    if not leave_ids:
        return []
    item = EduTeacherLeaveItem
    statement = (select(item.leave_id, item.schedule_entry_id, item.occurrence_date, item.period_count)
        .join(EduTeacherLeave, EduTeacherLeave.id == item.leave_id)
        .where(item.leave_id.in_(leave_ids), item.org_id == org_id,
            item.org_id == EduTeacherLeave.org_id, EduTeacherLeave.deleted_at.is_(None),
            EduTeacherLeave.status_code == "approved", EduTeacherLeave.org_id == org_id,
            item.occurrence_date >= first, item.occurrence_date <= last,
            *scoped_conditions(EduTeacherLeave, user, permission)))
    return list((await session.exec(statement)).all())


async def leave_teacher_name(session: AsyncSession, leave: EduTeacherLeave) -> str | None:
    """当前已授权请假单的教师姓名投影；无关联账号也可展示姓名。"""
    row = (await session.exec(select(MdPerson.full_name)
        .join(EduTeacher, EduTeacher.party_id == MdPerson.party_id)
        .where(EduTeacher.id == leave.teacher_id, EduTeacher.org_id == leave.org_id,
            EduTeacher.deleted_at.is_(None), MdPerson.deleted_at.is_(None)))).first()
    return row or None


async def create_leave(session: AsyncSession, leave: EduTeacherLeave) -> EduTeacherLeave:
    session.add(leave)
    await session.flush()
    return leave


async def update_leave(session: AsyncSession, leave: EduTeacherLeave, data: dict[str, Any]) -> EduTeacherLeave:
    for key, value in data.items():
        setattr(leave, key, value)
    session.add(leave)
    await session.flush()
    return leave


def visible_conditions(user, permission='education:teacher-leave:view'):
    conditions=list(scoped_conditions(EduTeacherLeave,user,permission))
    if 'education:teacher-leave:approve' not in user.permissions:
        conditions.append(EduTeacherLeave.created_by==user.user_id)
    return conditions


async def leave(session: AsyncSession, leave_id: UUID, *, for_update: bool = False, user=None, permission='education:teacher-leave:view') -> EduTeacherLeave | None:
    statement = select(EduTeacherLeave).where(
        EduTeacherLeave.id == leave_id, EduTeacherLeave.deleted_at.is_(None)
    )
    if for_update:
        statement = statement.with_for_update()
    if user is not None:statement=statement.where(*visible_conditions(user,permission))
    return (await session.exec(statement)).first()


async def items(session: AsyncSession, leave_id: UUID) -> list[EduTeacherLeaveItem]:
    rows = await session.exec(
        select(EduTeacherLeaveItem)
        .where(EduTeacherLeaveItem.leave_id == leave_id)
        .order_by(EduTeacherLeaveItem.occurrence_date, EduTeacherLeaveItem.id)
    )
    return list(rows.all())


async def clear_items(session: AsyncSession, leave_id: UUID) -> None:
    await session.execute(delete(EduTeacherLeaveItem).where(EduTeacherLeaveItem.leave_id == leave_id))


async def item_counts(session: AsyncSession, leave_ids: list[UUID], user) -> dict[UUID, dict[str, int]]:
    """批量统计当前可见请假单的课次；连排多课时仍算一个课次。"""
    if not leave_ids:
        return {}
    item = EduTeacherLeaveItem
    statement = (
        select(
            item.leave_id,
            func.count(item.id),
            func.count(item.id).filter(item.arrange_code.in_(("substitute", "self_study", "cancel"))),
            func.coalesce(func.sum(item.period_count), 0),
        )
        .join(EduTeacherLeave, EduTeacherLeave.id == item.leave_id)
        .where(
            EduTeacherLeave.id.in_(leave_ids),
            EduTeacherLeave.deleted_at.is_(None),
            item.org_id == EduTeacherLeave.org_id,
            *visible_conditions(user),
        )
        .group_by(item.leave_id)
    )
    rows = (await session.exec(statement)).all()
    return {
        UUID(str(leave_id)): {"item_count": int(total), "arranged_count": int(arranged), "period_count": int(periods)}
        for leave_id, total, arranged, periods in rows
    }


async def period_count_by_leave(session: AsyncSession, leave_id: UUID) -> int:
    """一张请假单锁定的**实际课次数**（连排课按 ``period_count`` 累加）。

    工资核算「按课时扣款」的口径：半天请假若只排 2 节就扣 2 个课时，
    而不是按日期折算成 1 天。取 ``edu_teacher_leave_item`` 的快照而非实时课表，
    保证请假审批后再调课不会改写历史工资单。
    """
    rows = await session.exec(
        select(EduTeacherLeaveItem.period_count).where(
            EduTeacherLeaveItem.leave_id == leave_id
        )
    )
    return int(sum(value for value in rows.all() if value))


async def add_item(session: AsyncSession, row: EduTeacherLeaveItem) -> EduTeacherLeaveItem:
    session.add(row)
    await session.flush()
    return row


async def update_item(session: AsyncSession, row: EduTeacherLeaveItem, data: dict[str, Any]) -> EduTeacherLeaveItem:
    for key, value in data.items():
        setattr(row, key, value)
    session.add(row)
    await session.flush()
    return row


async def list_leaves(
    session: AsyncSession,
    *,
    org_id: UUID,
    status_codes: list[str] | None = None,
    teacher_ids: list[UUID] | None = None,
    leave_type_codes: list[str] | None = None,
    from_date: date | None = None,
    to_date: date | None = None,
    keyword: str | None = None,
    user=None,
    created_by_user_id: UUID | None = None,
) -> list[EduTeacherLeave]:
    query = select(EduTeacherLeave).where(
        EduTeacherLeave.org_id == org_id, EduTeacherLeave.deleted_at.is_(None)
    )
    if status_codes:
        query = query.where(EduTeacherLeave.status_code.in_(status_codes))
    if user is not None:query=query.where(*visible_conditions(user))
    if created_by_user_id is not None:query=query.where(EduTeacherLeave.created_by==created_by_user_id)
    if teacher_ids:
        query = query.where(EduTeacherLeave.teacher_id.in_(teacher_ids))
    if leave_type_codes:
        query = query.where(EduTeacherLeave.leave_type_code.in_(leave_type_codes))
    if from_date:
        query = query.where(EduTeacherLeave.to_at >= datetime.combine(from_date, datetime.min.time(),tzinfo=LOCAL_TIMEZONE))
    if to_date:
        query = query.where(EduTeacherLeave.from_at <= datetime.combine(to_date, datetime.max.time(),tzinfo=LOCAL_TIMEZONE))
    if keyword:
        like = f"%{keyword.strip()}%"
        query = query.where(EduTeacherLeave.leave_no.ilike(like))
    rows = await session.exec(
        query.order_by(EduTeacherLeave.from_at.desc(), EduTeacherLeave.created_at.desc())
    )
    return list(rows.all())


async def overlaps(
    session: AsyncSession, teacher_id: UUID, from_at: datetime, to_at: datetime, *, exclude_id: UUID | None = None
) -> list[EduTeacherLeave]:
    """与给定时间段重叠的**有效**请假（已批准 / 待审批），用于「不能重复请同一段时间」。"""
    query = select(EduTeacherLeave).where(
        EduTeacherLeave.teacher_id == teacher_id,
        EduTeacherLeave.deleted_at.is_(None),
        EduTeacherLeave.status_code.in_(["submitted", "approved"]),
        EduTeacherLeave.from_at <= to_at,
        EduTeacherLeave.to_at >= from_at,
    )
    if exclude_id:
        query = query.where(EduTeacherLeave.id != exclude_id)
    rows = await session.exec(query)
    return list(rows.all())


async def approved_between(
    session: AsyncSession, teacher_ids: list[UUID], start: date, end: date
) -> list[EduTeacherLeave]:
    """区间内已批准的请假（考勤与工资核算取「教师哪几天请过假」的入口）。"""
    ids = [value for value in teacher_ids if value]
    if not ids:
        return []
    rows = await session.exec(
        select(EduTeacherLeave).where(
            EduTeacherLeave.teacher_id.in_(ids),
            EduTeacherLeave.deleted_at.is_(None),
            EduTeacherLeave.status_code == "approved",
            EduTeacherLeave.from_at <= datetime.combine(end, datetime.max.time(),tzinfo=LOCAL_TIMEZONE),
            EduTeacherLeave.to_at >= datetime.combine(start, datetime.min.time(),tzinfo=LOCAL_TIMEZONE),
        )
    )
    return list(rows.all())


async def approved_lesson_items(session, *, teacher_id, org_id, start, end):
    """本人已批准请假的受影响课次；仅供已解析教师身份的个人课表使用。"""
    rows = await session.exec(select(EduTeacherLeaveItem).join(
        EduTeacherLeave, EduTeacherLeave.id == EduTeacherLeaveItem.leave_id
    ).where(
        EduTeacherLeave.teacher_id == teacher_id,
        EduTeacherLeave.org_id == org_id, EduTeacherLeaveItem.org_id == org_id,
        EduTeacherLeave.deleted_at.is_(None), EduTeacherLeave.status_code == "approved",
        EduTeacherLeaveItem.occurrence_date >= start, EduTeacherLeaveItem.occurrence_date <= end,
    ))
    return list(rows.all())


async def leave_days_in_range(
    session: AsyncSession, teacher_id: UUID, start: date, end: date
) -> tuple[Decimal, list[date]]:
    """某教师区间内已批准请假的天数与具体日期（供工资核算按天扣款）。

    按「请假区间∩ 考勤区间」逐日展开并去重，避免两段请假重叠时重复扣款。
    """
    from decimal import Decimal as _Decimal

    leaves = await approved_between(session, [teacher_id], start, end)
    days: set[date] = set()
    for leave in leaves:
        first = max(leave.from_at.date(), start)
        last = min(leave.to_at.date(), end)
        current = first
        while current <= last:
            # 周末不计请假天数：学校不上课，也就不扣全薪日薪
            if current.isoweekday() < 6:
                days.add(current)
            current = date.fromordinal(current.toordinal() + 1)
    return _Decimal(len(days)), sorted(days)


async def teachers_for_substitute(session: AsyncSession, org_id: UUID | None = None) -> list[tuple[UUID, str, str]]:
    """代课候选教师：``(teacher_id, teacher_no, 姓名)``。

    ⚠️ 这里**刻意不复用** ``LessonPlanRepository.teacher_options``：那个方法用 ``SysUser``
    **内连接**，要求教师**已关联登录账号**。演示库里16 位教师只有 2 位有账号，
    照它出下拉 ⇒ 代课下拉里只剩班主任演示和任课教师演示两个人，
    而推荐代课走的是 ``edu_sched_teacher_course``（课程能力，不要求账号），
    于是会出现「推荐了演示人员31，下拉里却找不到、只能显示成一串 ID」。

    代课是「谁替谁上」的业务事实，与有没有账号无关⇒ 取全部在岗教师。
    """
    query = select(EduTeacher).where(
        EduTeacher.deleted_at.is_(None),
        EduTeacher.is_active.is_(True),
    )
    if org_id is not None:
        query = query.where(EduTeacher.org_id == org_id)
    rows = (await session.exec(query.order_by(EduTeacher.teacher_no))).all()
    result: list[tuple[UUID, str, str]] = []
    for teacher in rows:
        person = (
            await session.exec(
                select(MdPerson).where(MdPerson.party_id == teacher.party_id, MdPerson.deleted_at.is_(None))
            )
        ).first()
        name = person.full_name if person else teacher.teacher_no
        result.append((teacher.id, teacher.teacher_no, name or teacher.teacher_no))
    return result


def substitute_label(teacher_no: str, name: str) -> str:
    """代课下拉的统一标签口径。"""
    return f"{name}（{teacher_no}）" if name and name != teacher_no else teacher_no


# ─────────────────────────── 推荐用取数 ───────────────────────────


async def entry_context(session: AsyncSession, entry_id: UUID) -> dict[str, Any] | None:
    """一次课次做推荐所需的全部上下文：课程、班级、任课教师、线上联班属性。"""
    row = (
        await session.exec(
            select(
                EduScheduleEntry,
                EduCourseOffering,
                EduCourse,
                EduClass,
            )
            .join(EduCourseOffering, EduCourseOffering.id == EduScheduleEntry.offering_id)
            .join(EduCourse, EduCourse.id == EduCourseOffering.course_id)
            .join(EduClass, EduClass.id == EduCourseOffering.class_id)
            .where(EduScheduleEntry.id == entry_id)
        )
    ).first()
    if row is None:
        return None
    entry, offering, course, edu_class = row
    return {"entry": entry, "offering": offering, "course": course, "class": edu_class}


async def course_capabilities(
    session: AsyncSession, course_id: UUID, *, org_id: UUID | None = None
) -> dict[UUID, tuple[str | None, bool]]:
    """该课程的授课能力 ``{teacher_id: (capability_code, is_preferred)}``。

    只认 ``primary`` / ``qualified`` / ``substitute``；``unqualified``（不具备）不进候选。
    """
    query = select(EduTeacherCourse).where(
        EduTeacherCourse.course_id == course_id,
        EduTeacherCourse.capability_code.in_(["primary", "qualified", "substitute"]),
    )
    if org_id is not None:
        query = query.where(EduTeacherCourse.org_id == org_id)
    rows = (await session.exec(query)).all()
    return {row.teacher_id: (row.capability_code, bool(row.is_preferred)) for row in rows}


async def offering_teacher_ids(session: AsyncSession, offering_ids: list[UUID], today: date | None = None) -> dict[UUID, set[UUID]]:
    """开课计划 → 任课教师 id 集合（未结束的任课关系）。"""
    ids = [value for value in offering_ids if value]
    if not ids:
        return {}
    from .models import EduOfferingTeacher

    day = today or date.today()
    rows = (
        await session.exec(
            select(EduOfferingTeacher).where(
                EduOfferingTeacher.offering_id.in_(ids),
                EduOfferingTeacher.valid_from <= day,
                or_(EduOfferingTeacher.valid_to.is_(None), EduOfferingTeacher.valid_to > day),
            )
        )
    ).all()
    result: dict[UUID, set[UUID]] = {}
    for row in rows:
        result.setdefault(row.offering_id, set()).add(row.teacher_id)
    return result


async def substitute_assignments(session, org_id, term_id, day):
    """同组织、同学期且日期有效的任课关系，仅供代课排序标签，不输出他人课表。"""
    from .models import EduOfferingTeacher
    rows = (await session.exec(select(EduOfferingTeacher.teacher_id, EduCourseOffering.class_id,
        EduCourseOffering.course_id, EduClass.cohort)
        .join(EduCourseOffering, EduCourseOffering.id == EduOfferingTeacher.offering_id)
        .join(EduClass, EduClass.id == EduCourseOffering.class_id)
        .where(EduOfferingTeacher.org_id == org_id, EduCourseOffering.org_id == org_id,
            EduClass.org_id == org_id, EduCourseOffering.term_id == term_id,
            EduClass.deleted_at.is_(None), EduCourseOffering.deleted_at.is_(None),
            EduOfferingTeacher.valid_from <= day,
            or_(EduOfferingTeacher.valid_to.is_(None), EduOfferingTeacher.valid_to > day)))).all()
    result = {}
    for teacher_id, class_id, course_id, cohort in rows:
        result.setdefault(teacher_id, []).append((class_id, course_id, cohort))
    return result


async def teacher_profiles(
    session: AsyncSession, teacher_ids: list[UUID], org_id: UUID
) -> dict[UUID, EduTeacherScheduleProfile]:
    ids = [value for value in teacher_ids if value]
    if not ids:
        return {}
    rows = (
        await session.exec(
            select(EduTeacherScheduleProfile).where(
                EduTeacherScheduleProfile.org_id == org_id,
                EduTeacherScheduleProfile.teacher_id.in_(ids),
                EduTeacherScheduleProfile.is_active.is_(True),
            )
        )
    ).all()
    return {row.teacher_id: row for row in rows}


# 数据范围：教师只看自己的请假；教务科按组织范围全量（由 organization 范围兜底）
register_related_scope(
    "edu_teacher_leave",
    lambda table, user: table.teacher_id.in_(my_teacher_ids(user)),
)
register_related_scope(
    "edu_teacher_leave_item",
    lambda table, user: table.leave_id.in_(
        select(EduTeacherLeave.id).where(EduTeacherLeave.teacher_id.in_(my_teacher_ids(user)))
    ),
)


__all__ = [
    "add_item",
    "approved_between",
    "course_capabilities",
    "create_leave",
    "entry_context",
    "items",
    "leave",
    "leave_days_in_range",
    "list_leaves",
    "offering_teacher_ids",
    "overlaps",
    "substitute_label",
    "teacher_by_id",
    "teacher_profiles",
    "teachers_for_substitute",
    "teachers_of_leave",
    "update_item",
    "update_leave",
]
