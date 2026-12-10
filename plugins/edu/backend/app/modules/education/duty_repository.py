"""教师坐班（需求 10）的 SQL/ORM 层：坐班规则命中、打卡事件读写、日汇总与预警落库。

分层约定：本模块只做 SQL 与 ORM，**不做业务判定**；判定与编排在 `duty_service.py`。

与「学生考勤」的关系：同属 `edu_att_` 子域，但学生考勤是「按课点名」，教师坐班是
「按天汇总门禁打卡」。两者共用 `edu_teacher`、`edu_time_slot`，其余各自独立。

本模块**不做任何门禁厂商协议对接**：打卡数据只来自人工录入与 Excel/CSV 批量导入，
`edu_att_access_point.device_code` 仅供人工对照。
"""

from __future__ import annotations

from .schedule_release_repository import effective_plan_condition
from datetime import date, datetime, time, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import and_, func, or_, text
from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

from app.auth.scope_filters import scoped_conditions
from app.auth.schemas import AuthenticatedUser
from app.framework.datetime_local import LOCAL_TIMEZONE, format_display_datetime
from app.framework.db.models import utc_now
from app.modules.dictionary.models import SysDict
from app.modules.dictionary_item.models import SysDictItem
from app.modules.masterdata.models import MdPerson
from app.modules.user_profile.models import SysUser
from app.modules.organization.models import SysOrg

from .models import (
    EduAccessEvent,
    EduAccessPoint,
    EduDutyDaily,
    EduDutyRule,
    EduDutyWarning,
    EduOfferingTeacher,
    EduScheduleEntry,
    EduSchedulePlan,
    EduTeacher,
    EduTimeSlot,
)
from .scope import my_teacher_ids

PERM = "education:duty:list"


async def rule_organizations(session, user):
    rows = (await session.exec(select(SysOrg).where(
        *scoped_conditions(SysOrg,user,PERM), SysOrg.is_active.is_(True)
    ).order_by(SysOrg.org_name))).all()
    return [{"id":str(row.id),"org_name":row.org_name} for row in rows]


async def dictionaries(session: AsyncSession, code: str) -> list[dict[str, str]]:
    """字典取值（`{value, label}`），供前端下拉与后端校验共用。"""
    rows = (
        await session.exec(
            select(SysDictItem.item_code, SysDictItem.item_name)
            .join(SysDict, SysDict.id == SysDictItem.dict_id)
            .where(
                SysDict.dict_code == code,
                SysDict.is_active.is_(True),
                SysDict.deleted_at.is_(None),
                SysDictItem.is_active.is_(True),
                SysDictItem.deleted_at.is_(None),
            )
            .order_by(SysDictItem.sort_no, SysDictItem.item_code)
        )
    ).all()
    return [{"value": str(code_), "label": str(label)} for code_, label in rows]


async def dict_codes(session: AsyncSession, code: str) -> set[str]:
    return {item["value"] for item in await dictionaries(session, code)}


def _party_id(user: AuthenticatedUser) -> UUID:
    return UUID(str(user.party_id))


async def teachers(
    session: AsyncSession,
    user: AuthenticatedUser,
    *,
    permission: str = PERM,
    keyword: str = "",
    ids: list[UUID] | None = None,
) -> list[dict[str, Any]]:
    """坐班涉及的教师清单（在任教师，带姓名）。"""
    stmt = (
        select(EduTeacher, MdPerson)
        .join(MdPerson, MdPerson.party_id == EduTeacher.party_id)
        .where(
            *scoped_conditions(EduTeacher, user, permission),
            EduTeacher.deleted_at.is_(None),
            EduTeacher.is_active.is_(True),
            MdPerson.deleted_at.is_(None),
        )
    )
    if ids is not None:
        stmt = stmt.where(EduTeacher.id.in_(ids))
    if keyword:
        stmt = stmt.where(or_(MdPerson.full_name.ilike(f"%{keyword}%"), EduTeacher.teacher_no.ilike(f"%{keyword}%")))
    rows = (await session.exec(stmt.order_by(EduTeacher.teacher_no).limit(500))).all()
    return [
        {
            "id": str(teacher.id),
            "teacher_no": teacher.teacher_no,
            "full_name": person.full_name,
            "org_id": str(teacher.org_id),
        }
        for teacher, person in rows
    ]


async def teachers_paged(
    session: AsyncSession,
    user: AuthenticatedUser,
    *,
    keyword: str = "",
    department_id: UUID | None = None,
    page: int = 1,
    page_size: int = 100,
    permission: str = PERM,
) -> dict[str, Any]:
    """坐班教师**分页**清单（在任教师，带姓名与主岗部门）。

    教师总数会超过 `page_size` 上限，所有下拉与列表都走这里，禁止「一次拉全」。
    部门来自主岗任职 `hr_position_assignment`（`is_primary` + `valid_to is null`）。
    """
    from app.modules.department.models import SysDepartment
    from app.modules.hr.models import HrPositionAssignment

    conditions = [
        *scoped_conditions(EduTeacher, user, permission),
        EduTeacher.deleted_at.is_(None),
        EduTeacher.is_active.is_(True),
        MdPerson.deleted_at.is_(None),
    ]
    stmt = (
        select(EduTeacher, MdPerson, SysDepartment.id, SysDepartment.department_name)
        .join(MdPerson, MdPerson.party_id == EduTeacher.party_id)
        .outerjoin(
            HrPositionAssignment,
            and_(
                HrPositionAssignment.employee_id == EduTeacher.employee_id,
                HrPositionAssignment.is_primary.is_(True),
                HrPositionAssignment.valid_to.is_(None),
            ),
        )
        .outerjoin(
            SysDepartment,
            and_(
                SysDepartment.id == HrPositionAssignment.department_id,
                SysDepartment.deleted_at.is_(None),
            ),
        )
        .where(*conditions)
    )
    if department_id is not None:
        stmt = stmt.where(HrPositionAssignment.department_id == department_id)
    if keyword:
        stmt = stmt.where(or_(MdPerson.full_name.ilike(f"%{keyword}%"), EduTeacher.teacher_no.ilike(f"%{keyword}%")))
    total = (await session.exec(select(func.count()).select_from(stmt.subquery()))).one()
    rows = (
        await session.exec(
            stmt.order_by(EduTeacher.teacher_no)
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    ).all()
    dept_rows = (
        await session.exec(
            select(SysDepartment.id, SysDepartment.department_name)
            .join(HrPositionAssignment, HrPositionAssignment.department_id == SysDepartment.id)
            .join(EduTeacher, EduTeacher.employee_id == HrPositionAssignment.employee_id)
            .join(MdPerson, MdPerson.party_id == EduTeacher.party_id)
            .where(
                *conditions,
                HrPositionAssignment.is_primary.is_(True),
                HrPositionAssignment.valid_to.is_(None),
                SysDepartment.deleted_at.is_(None),
            )
            .distinct()
            .order_by(SysDepartment.department_name)
        )
    ).all()
    return {
        "items": [
            {
                "id": str(teacher.id),
                "teacher_no": teacher.teacher_no,
                "full_name": person.full_name,
                "org_id": str(teacher.org_id),
                "department_id": str(department_id) if department_id else None,
                "department_name": department_name,
            }
            for teacher, person, department_id, department_name in rows
        ],
        "departments": [{"id": str(dept_id), "name": str(name)} for dept_id, name in dept_rows],
        "total": total,
        "page": page,
        "page_size": page_size,
    }


async def teacher_department_names(session: AsyncSession, teacher_ids: set[UUID]) -> dict[UUID, str | None]:
    """教师 → 主岗部门**名称**。

    列表接口直接带回部门，前端就不必「按教师清单反推部门」——教师人数超过单页时
    那份清单本来就不完整。
    """
    if not teacher_ids:
        return {}
    from app.modules.department.models import SysDepartment
    from app.modules.hr.models import HrPositionAssignment

    rows = (
        await session.exec(
            select(EduTeacher.id, SysDepartment.department_name)
            .join(HrPositionAssignment, HrPositionAssignment.employee_id == EduTeacher.employee_id)
            .join(SysDepartment, SysDepartment.id == HrPositionAssignment.department_id)
            .where(
                EduTeacher.id.in_(teacher_ids),
                HrPositionAssignment.is_primary.is_(True),
                HrPositionAssignment.valid_to.is_(None),
                SysDepartment.deleted_at.is_(None),
            )
        )
    ).all()
    return {teacher_id: name for teacher_id, name in rows}


async def current_teacher_ids(session: AsyncSession, user: AuthenticatedUser) -> list[UUID]:
    """当前登录人对应的教师身份（可能是 0 或 1 条）。"""
    return list((await session.exec(my_teacher_ids(user))).all())


async def teacher_names(session: AsyncSession, ids: set[UUID]) -> dict[UUID, dict[str, Any]]:
    if not ids:
        return {}
    rows = (
        await session.exec(
            select(EduTeacher, MdPerson)
            .join(MdPerson, MdPerson.party_id == EduTeacher.party_id)
            .where(EduTeacher.id.in_(ids))
        )
    ).all()
    return {
        teacher.id: {"teacher_no": teacher.teacher_no, "full_name": person.full_name}
        for teacher, person in rows
    }


async def points(session: AsyncSession, user: AuthenticatedUser, *, ids: list[UUID] | None = None) -> list[EduAccessPoint]:
    stmt = select(EduAccessPoint).where(
        *scoped_conditions(EduAccessPoint, user, PERM),
        EduAccessPoint.deleted_at.is_(None),
    )
    if ids is not None:
        stmt = stmt.where(EduAccessPoint.id.in_(ids))
    return list((await session.exec(stmt.order_by(EduAccessPoint.point_no))).all())


async def active_rule(session: AsyncSession, org_ids: list[UUID], day: date, department_id: UUID | None) -> EduDutyRule | None:
    """命中某天的坐班规则：组织内、启用、日期落在生效区间，且（适用部门为空或等于教师部门）。

    规则按 `effective_from` 倒序取第一条：同一组织允许有历史规则，生效区间决定用哪一条。
    """
    stmt = (
        select(EduDutyRule)
        .where(
            EduDutyRule.org_id.in_(org_ids) if org_ids else EduDutyRule.org_id.is_(None),
            EduDutyRule.deleted_at.is_(None),
            EduDutyRule.is_active.is_(True),
            EduDutyRule.effective_from <= day,
            or_(EduDutyRule.effective_to.is_(None), EduDutyRule.effective_to >= day),
            or_(
                EduDutyRule.department_id.is_(None),
                EduDutyRule.department_id == department_id if department_id else EduDutyRule.id.is_(None),
            ),
        )
        .order_by(EduDutyRule.effective_from.desc(), EduDutyRule.rule_no)
    )
    return (await session.exec(stmt.limit(1))).first()


async def departments_of_teachers(session: AsyncSession, teacher_ids: set[UUID]) -> dict[UUID, UUID | None]:
    """教师 → 部门。教师与员工都不直接带部门，部门在「任职」`hr_position_assignment`（主岗、未结束）。

    取不到时返回 None（按坐班规则的「通用规则」处理）。
    """
    if not teacher_ids:
        return {}
    from app.modules.hr.models import HrPositionAssignment

    rows = (
        await session.exec(
            select(EduTeacher.id, HrPositionAssignment.department_id)
            .join(HrPositionAssignment, HrPositionAssignment.employee_id == EduTeacher.employee_id)
            .where(
                EduTeacher.id.in_(teacher_ids),
                HrPositionAssignment.is_primary.is_(True),
                HrPositionAssignment.valid_to.is_(None),
            )
        )
    ).all()
    result: dict[UUID, UUID | None] = {teacher_id: None for teacher_id in teacher_ids}
    for teacher_id, department_id in rows:
        if department_id is not None:
            result[teacher_id] = department_id
    return result


async def events_between(
    session: AsyncSession,
    *,
    org_ids: list[UUID],
    teacher_ids: set[UUID],
    start: datetime,
    end: datetime,
) -> list[EduAccessEvent]:
    """某区间内的**成功**打卡事件（按时间升序）。判定只用成功事件，失败事件只做留痕。"""
    if not teacher_ids or not org_ids:
        return []
    rows = (
        await session.exec(
            select(EduAccessEvent)
            .where(
                EduAccessEvent.org_id.in_(org_ids),
                EduAccessEvent.teacher_id.in_(teacher_ids),
                EduAccessEvent.result_code == "success",
                EduAccessEvent.deleted_at.is_(None),
                EduAccessEvent.occurred_at >= start,
                EduAccessEvent.occurred_at < end,
            )
            .order_by(EduAccessEvent.teacher_id, EduAccessEvent.occurred_at, EduAccessEvent.id)
        )
    ).all()
    return list(rows)


async def existing_external_nos(session: AsyncSession, org_ids: list[UUID], nos: set[str]) -> set[str]:
    """已存在的导入幂等键，用于跳过重复导入。"""
    if not nos or not org_ids:
        return set()
    rows = (
        await session.exec(
            select(EduAccessEvent.external_no).where(
                EduAccessEvent.org_id.in_(org_ids),
                EduAccessEvent.external_no.in_(nos),
                EduAccessEvent.deleted_at.is_(None),
            )
        )
    ).all()
    return {str(value) for value in rows if value}


async def lock_import_organizations(session, org_ids):
    for org_id in sorted(org_ids, key=str):
        await session.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
            {"key": f"education:duty-import:{org_id}"})


async def existing_external_events(session, org_ids, nos):
    if not nos:
        return {}
    rows = (await session.exec(select(EduAccessEvent).where(
        EduAccessEvent.org_id.in_(org_ids), EduAccessEvent.external_no.in_(nos),
        EduAccessEvent.deleted_at.is_(None)).with_for_update())).all()
    return {(UUID(str(row.org_id)), row.external_no): row for row in rows}


def event_statement(user: AuthenticatedUser, params: Any, permission: str = PERM):
    stmt = select(EduAccessEvent).where(
        *scoped_conditions(EduAccessEvent, user, permission),
        EduAccessEvent.deleted_at.is_(None),
    )
    if getattr(params, "teacher_id", None):
        stmt = stmt.where(EduAccessEvent.teacher_id == params.teacher_id)
    if getattr(params, "point_id", None):
        stmt = stmt.where(EduAccessEvent.point_id == params.point_id)
    if getattr(params, "direction_code", None):
        stmt = stmt.where(EduAccessEvent.direction_code == params.direction_code)
    if getattr(params, "method_code", None):
        stmt = stmt.where(EduAccessEvent.method_code == params.method_code)
    if getattr(params, "keyword", None):
        keyword = f"%{params.keyword.strip()}%"
        teachers = select(EduTeacher.id).join(MdPerson, MdPerson.party_id == EduTeacher.party_id).where(
            EduTeacher.deleted_at.is_(None), MdPerson.deleted_at.is_(None),
            or_(EduTeacher.teacher_no.ilike(keyword), MdPerson.full_name.ilike(keyword)))
        stmt = stmt.where(or_(EduAccessEvent.teacher_id.in_(teachers), EduAccessEvent.external_no.ilike(keyword), EduAccessEvent.note.ilike(keyword)))
    if getattr(params, "result_code", None):
        stmt = stmt.where(EduAccessEvent.result_code == params.result_code)
    if getattr(params, "date_from", None):
        stmt = stmt.where(EduAccessEvent.occurred_at >= datetime.combine(params.date_from, time.min, tzinfo=LOCAL_TIMEZONE))
    if getattr(params, "date_to", None):
        stmt = stmt.where(EduAccessEvent.occurred_at < datetime.combine(params.date_to + timedelta(days=1), time.min, tzinfo=LOCAL_TIMEZONE))
    return stmt


async def list_events(session: AsyncSession, user: AuthenticatedUser, params: Any, *, permission=PERM) -> dict[str, Any]:
    stmt = event_statement(user, params, permission)
    total = (await session.exec(select(func.count()).select_from(stmt.subquery()))).one()
    rows = (
        await session.exec(
            stmt.order_by(EduAccessEvent.occurred_at.desc(), EduAccessEvent.id)
            .offset((params.page - 1) * params.page_size)
            .limit(params.page_size)
        )
    ).all()
    names = await teacher_names(session, {row.teacher_id for row in rows})
    depts = await teacher_department_names(session, {row.teacher_id for row in rows})
    point_names = {
        row.id: row.point_name for row in await points(session, user, ids=list({r.point_id for r in rows if r.point_id}))
    }
    return {
        "items": [
            {
                "id": str(row.id),
                "teacher_id": str(row.teacher_id),
                "teacher_no": (names.get(row.teacher_id) or {}).get("teacher_no"),
                "teacher_name": (names.get(row.teacher_id) or {}).get("full_name"),
                "department_name": depts.get(row.teacher_id),
                "point_id": str(row.point_id) if row.point_id else None,
                "point_name": point_names.get(row.point_id),
                "occurred_at": format_display_datetime(row.occurred_at),
                "direction_code": row.direction_code,
                "method_code": row.method_code,
                "result_code": row.result_code,
                "source_code": row.source_code,
                "external_no": row.external_no,
                "confidence": row.confidence,
                "note": row.note,
            }
            for row in rows
        ],
        "total": total,
        "page": params.page,
        "page_size": params.page_size,
    }


async def soft_delete_event(session: AsyncSession, event_id: UUID, org_ids: list[UUID], actor: UUID) -> bool:
    row = (await session.exec(select(EduAccessEvent).where(EduAccessEvent.id == event_id))).first()
    if row is None or row.deleted_at is not None or (org_ids and row.org_id not in org_ids):
        return False
    row.deleted_at = utc_now()
    row.deleted_by = actor
    session.add(row)
    await session.flush()
    return True


async def published_teaching_intervals(
    session: AsyncSession, *, org_ids: list[UUID], teacher_id: UUID, day: date
) -> list[tuple[datetime, datetime]]:
    """某教师某天的**已发布课表**上课区间。

    用于把「上课时间不在工位」判定为有效例外（`normal_teaching`），而不是中途离岗。
    只认已发布（`status_code='published'`）且是当前方案的课表条目。
    """
    if not org_ids:
        return []
    rows = (
        await session.exec(
            select(EduScheduleEntry, EduTimeSlot)
            .join(EduSchedulePlan, EduSchedulePlan.id == EduScheduleEntry.plan_id)
            .join(EduTimeSlot, EduTimeSlot.id == EduScheduleEntry.start_slot_id)
            .join(EduOfferingTeacher, EduOfferingTeacher.offering_id == EduScheduleEntry.offering_id)
            .where(
                EduScheduleEntry.org_id.in_(org_ids),
                EduScheduleEntry.weekday == day.isoweekday(),
                EduOfferingTeacher.teacher_id == teacher_id,
                await effective_plan_condition(session, day),
                EduSchedulePlan.deleted_at.is_(None),
                EduOfferingTeacher.valid_to.is_(None),
                EduTimeSlot.deleted_at.is_(None),
            )
        )
    ).all()
    if not rows:
        return []
    slots = list(
        (
            await session.exec(
                select(EduTimeSlot)
                .where(EduTimeSlot.org_id.in_(org_ids), EduTimeSlot.deleted_at.is_(None))
                .order_by(EduTimeSlot.sort_no)
            )
        ).all()
    )
    order = {slot.id: index for index, slot in enumerate(slots)}
    intervals: list[tuple[datetime, datetime]] = []
    for entry, start_slot in rows:
        index = order.get(start_slot.id, 0)
        end_index = min(index + max(1, entry.consecutive_periods) - 1, len(slots) - 1)
        end_slot = slots[end_index] if slots else start_slot
        intervals.append(
            (
                datetime.combine(day, start_slot.start_time, tzinfo=LOCAL_TIMEZONE),
                datetime.combine(day, end_slot.end_time, tzinfo=LOCAL_TIMEZONE),
            )
        )
    return sorted(intervals)


async def published_teaching_intervals_bulk(
    session: AsyncSession, *, org_ids: list[UUID], teacher_ids: set[UUID], day: date
) -> dict[UUID, list[tuple[datetime, datetime]]]:
    """批量版 `published_teaching_intervals`：一次查回多名教师某天的上课区间。

    「今日监管」要实时补齐当天还没重算的教师，逐个查会把 N 名教师放大成 N 次
    查询；这里复用同一套判定口径，只是把 `teacher_id` 换成 `in_()` 后在内存里分组。
    """
    if not org_ids or not teacher_ids:
        return {}
    rows = (
        await session.exec(
            select(EduOfferingTeacher.teacher_id, EduScheduleEntry, EduTimeSlot)
            .join(EduSchedulePlan, EduSchedulePlan.id == EduScheduleEntry.plan_id)
            .join(EduTimeSlot, EduTimeSlot.id == EduScheduleEntry.start_slot_id)
            .join(EduOfferingTeacher, EduOfferingTeacher.offering_id == EduScheduleEntry.offering_id)
            .where(
                EduScheduleEntry.org_id.in_(org_ids),
                EduScheduleEntry.weekday == day.isoweekday(),
                EduOfferingTeacher.teacher_id.in_(teacher_ids),
                await effective_plan_condition(session, day),
                EduSchedulePlan.deleted_at.is_(None),
                EduOfferingTeacher.valid_to.is_(None),
                EduTimeSlot.deleted_at.is_(None),
            )
        )
    ).all()
    if not rows:
        return {}
    slots = list(
        (
            await session.exec(
                select(EduTimeSlot)
                .where(EduTimeSlot.org_id.in_(org_ids), EduTimeSlot.deleted_at.is_(None))
                .order_by(EduTimeSlot.sort_no)
            )
        ).all()
    )
    order = {slot.id: index for index, slot in enumerate(slots)}
    grouped: dict[UUID, list[tuple[datetime, datetime]]] = {}
    for teacher_id, entry, start_slot in rows:
        index = order.get(start_slot.id, 0)
        end_index = min(index + max(1, entry.consecutive_periods) - 1, len(slots) - 1)
        end_slot = slots[end_index] if slots else start_slot
        grouped.setdefault(UUID(str(teacher_id)), []).append(
            (
                datetime.combine(day, start_slot.start_time, tzinfo=LOCAL_TIMEZONE),
                datetime.combine(day, end_slot.end_time, tzinfo=LOCAL_TIMEZONE),
            )
        )
    return {key: sorted(value) for key, value in grouped.items()}


async def daily_map(
    session: AsyncSession,
    *,
    org_ids: list[UUID],
    teacher_ids: set[UUID],
    day: date,
) -> dict[UUID, EduDutyDaily]:
    """某天各教师现有的日汇总行（未软删）。"""
    if not org_ids or not teacher_ids:
        return {}
    rows = (
        await session.exec(
            select(EduDutyDaily).where(
                EduDutyDaily.org_id.in_(org_ids),
                EduDutyDaily.teacher_id.in_(teacher_ids),
                EduDutyDaily.duty_date == day,
                EduDutyDaily.deleted_at.is_(None),
            )
        )
    ).all()
    return {row.teacher_id: row for row in rows}


async def soft_delete_daily(session: AsyncSession, rows: list[EduDutyDaily], actor: UUID, moment: datetime) -> None:
    """软删旧日汇总行：重算时先撤旧再落新，避免与部分唯一索引冲突，也保留历史痕迹。"""
    for row in rows:
        row.deleted_at = moment
        row.deleted_by = actor
        session.add(row)
    if rows:
        await session.flush()


async def soft_delete_warnings(session: AsyncSession, rows: list[EduDutyWarning], actor: UUID, moment: datetime) -> None:
    """软删旧的**未处置**预警：已处置（`handled`）的预警保留，避免重算抹掉人工核实结论。

    被保留的已处置预警会占用 `(teacher_id, duty_date, warning_type_code)` 唯一键，
    因此调用方重算时不得再为同一组合插入新行——`insert_warnings` 会跳过已存在的组合。
    """
    for row in rows:
        if row.status_code == "handled":
            continue
        row.deleted_at = moment
        row.deleted_by = actor
        session.add(row)
    if rows:
        await session.flush()


async def live_warning_keys(
    session: AsyncSession, org_ids: list[UUID], teacher_ids: set[UUID], days: set[date]
) -> set[tuple[UUID, date, str]]:
    """仍然有效（未软删）的预警唯一键，用于重算时跳过、避免撞部分唯一索引。

    与 `warning_rows` 同样**不按 org 过滤**：漏掉一条旧行，重算插入时就会撞
    `(teacher_id, duty_date, warning_type_code)` 的部分唯一索引。
    """
    if not teacher_ids or not days:
        return set()
    rows = (
        await session.exec(
            select(EduDutyWarning.teacher_id, EduDutyWarning.duty_date, EduDutyWarning.warning_type_code).where(
                EduDutyWarning.teacher_id.in_(teacher_ids),
                EduDutyWarning.duty_date.in_(days),
                EduDutyWarning.deleted_at.is_(None),
            )
        )
    ).all()
    keys: set[tuple[UUID, date, str]] = set()
    for teacher_id, day, code in rows:
        # 数据库返回的类型未必与 Python 侧一致（asyncpg 的 UUID / datetime），
        # 统一成 `uuid.UUID` + `datetime.date`，否则 `key in live_keys` 会漏匹配。
        keys.add(
            (
                teacher_id if isinstance(teacher_id, UUID) else UUID(str(teacher_id)),
                day.date() if isinstance(day, datetime) else day,
                code,
            )
        )
    return keys


# 离岗预警编号前缀（YJ####）；坐班模块自己的取号口径。
WARNING_NO_PREFIX = "YJ"


async def next_warning_nos(session: AsyncSession, *, org_id: UUID, count: int) -> list[str]:
    """一次取 `count` 个连续的离岗预警编号（`YJ` + 序号）；坐班模块自己的取号口径。"""
    from .repository import next_entity_codes

    return await next_entity_codes(
        session,
        table=EduDutyWarning,
        field="warning_no",
        prefix=WARNING_NO_PREFIX,
        org_id=org_id,
        count=count,
    )


async def list_daily(session: AsyncSession, user: AuthenticatedUser, params: Any) -> dict[str, Any]:
    stmt = select(EduDutyDaily).where(
        *scoped_conditions(EduDutyDaily, user, PERM),
        EduDutyDaily.deleted_at.is_(None),
    )
    if getattr(params, "teacher_id", None):
        stmt = stmt.where(EduDutyDaily.teacher_id == params.teacher_id)
    if getattr(params, "status_code", None):
        stmt = stmt.where(EduDutyDaily.status_code == params.status_code)
    if getattr(params, "date_from", None):
        stmt = stmt.where(EduDutyDaily.duty_date >= params.date_from)
    if getattr(params, "date_to", None):
        stmt = stmt.where(EduDutyDaily.duty_date <= params.date_to)
    total = (await session.exec(select(func.count()).select_from(stmt.subquery()))).one()
    rows = (
        await session.exec(
            stmt.order_by(EduDutyDaily.duty_date.desc(), EduDutyDaily.teacher_id)
            .offset((params.page - 1) * params.page_size)
            .limit(params.page_size)
        )
    ).all()
    names = await teacher_names(session, {row.teacher_id for row in rows})
    depts = await teacher_department_names(session, {row.teacher_id for row in rows})
    return {
        "items": [
            {
                "id": str(row.id),
                "teacher_id": str(row.teacher_id),
                "teacher_no": (names.get(row.teacher_id) or {}).get("teacher_no"),
                "teacher_name": (names.get(row.teacher_id) or {}).get("full_name"),
                "department_name": depts.get(row.teacher_id),
                "duty_date": row.duty_date.isoformat(),
                "rule_id": str(row.rule_id) if row.rule_id else None,
                "status_code": row.status_code,
                "first_in_at": format_display_datetime(row.first_in_at),
                "last_out_at": format_display_datetime(row.last_out_at),
                "late_minutes": row.late_minutes,
                "early_leave_minutes": row.early_leave_minutes,
                "leave_minutes": row.leave_minutes,
                "punch_count": row.punch_count,
                "warning_count": row.warning_count,
                "exception_type_code": row.exception_type_code,
                "computed_at": format_display_datetime(row.computed_at),
                "remark": row.remark,
            }
            for row in rows
        ],
        "total": total,
        "page": params.page,
        "page_size": params.page_size,
    }


async def list_warnings(session: AsyncSession, user: AuthenticatedUser, params: Any) -> dict[str, Any]:
    stmt = select(EduDutyWarning).where(
        *scoped_conditions(EduDutyWarning, user, PERM),
        EduDutyWarning.deleted_at.is_(None),
    )
    if getattr(params, "keyword", ""):
        word = f"%{params.keyword.strip()}%"
        teacher_ids = select(EduTeacher.id).join(MdPerson, MdPerson.party_id == EduTeacher.party_id).where(
            EduTeacher.deleted_at.is_(None), MdPerson.deleted_at.is_(None),
            or_(EduTeacher.teacher_no.ilike(word), MdPerson.full_name.ilike(word)),
        )
        stmt = stmt.where(or_(EduDutyWarning.warning_no.ilike(word), EduDutyWarning.evidence.ilike(word),
                              EduDutyWarning.teacher_id.in_(teacher_ids)))
    if getattr(params, "department_id", None):
        from app.modules.hr.models import HrPositionAssignment
        from app.modules.department.models import SysDepartment
        department_teachers = select(EduTeacher.id).join(
            HrPositionAssignment, HrPositionAssignment.employee_id == EduTeacher.employee_id,
        ).join(SysDepartment, SysDepartment.id == HrPositionAssignment.department_id).where(
            EduTeacher.deleted_at.is_(None), SysDepartment.deleted_at.is_(None),
            HrPositionAssignment.department_id == params.department_id,
            HrPositionAssignment.is_primary.is_(True),
            HrPositionAssignment.valid_from <= date.today(),
            or_(HrPositionAssignment.valid_to.is_(None), HrPositionAssignment.valid_to > date.today()),
        )
        stmt = stmt.where(EduDutyWarning.teacher_id.in_(department_teachers))
    if getattr(params, "teacher_id", None):
        stmt = stmt.where(EduDutyWarning.teacher_id == params.teacher_id)
    if getattr(params, "warning_type_code", None):
        stmt = stmt.where(EduDutyWarning.warning_type_code == params.warning_type_code)
    if getattr(params, "severity_code", None):
        stmt = stmt.where(EduDutyWarning.severity_code == params.severity_code)
    if getattr(params, "status_code", None):
        stmt = stmt.where(EduDutyWarning.status_code == params.status_code)
    if getattr(params, "date_from", None):
        stmt = stmt.where(EduDutyWarning.duty_date >= params.date_from)
    if getattr(params, "date_to", None):
        stmt = stmt.where(EduDutyWarning.duty_date <= params.date_to)
    total = (await session.exec(select(func.count()).select_from(stmt.subquery()))).one()
    rows = (
        await session.exec(
            stmt.order_by(EduDutyWarning.duty_date.desc(), EduDutyWarning.triggered_at.desc())
            .offset((params.page - 1) * params.page_size)
            .limit(params.page_size)
        )
    ).all()
    names = await teacher_names(session, {row.teacher_id for row in rows})
    depts = await teacher_department_names(session, {row.teacher_id for row in rows})
    handlers = {
        row.id: row.display_name
        for row in (
            await session.exec(select(SysUser).where(SysUser.id.in_({r.handler_id for r in rows if r.handler_id})))
        ).all()
    } if any(r.handler_id for r in rows) else {}
    return {
        "items": [
            {
                "id": str(row.id),
                "warning_no": row.warning_no,
                "teacher_id": str(row.teacher_id),
                "teacher_no": (names.get(row.teacher_id) or {}).get("teacher_no"),
                "teacher_name": (names.get(row.teacher_id) or {}).get("full_name"),
                "department_name": depts.get(row.teacher_id),
                "duty_date": row.duty_date.isoformat(),
                "warning_type_code": row.warning_type_code,
                "severity_code": row.severity_code,
                "triggered_at": format_display_datetime(row.triggered_at),
                "duration_minutes": row.duration_minutes,
                "evidence": row.evidence,
                "status_code": row.status_code,
                "conclusion": row.conclusion,
                "handler_id": str(row.handler_id) if row.handler_id else None,
                "handler_name": handlers.get(row.handler_id),
                "handled_at": format_display_datetime(row.handled_at),
                "remark": row.remark,
            }
            for row in rows
        ],
        "total": total,
        "page": params.page,
        "page_size": params.page_size,
    }


async def warning_of(session: AsyncSession, user: AuthenticatedUser, warning_id: UUID) -> EduDutyWarning | None:
    return (
        await session.exec(
            select(EduDutyWarning).where(
                EduDutyWarning.id == warning_id,
                *scoped_conditions(EduDutyWarning, user, PERM),
                EduDutyWarning.deleted_at.is_(None),
            )
        )
    ).first()


async def daily_rows(
    session: AsyncSession,
    *,
    teacher_ids: set[UUID],
    date_from: date,
    date_to: date,
) -> list[EduDutyDaily]:
    # 只按教师与日期收口：**不再用 org_id 过滤**（与 `warning_rows` 同因）。
    # 日汇总的 org_id 取教师所属组织（校区），而操作人可能是根组织管理员
    # （`org_ids_of` 只返回根组织），按 org 过滤会让管理员/校长看不到任何
    # 校区数据，表现为「今日监管为空、应坐班教师 0」。教师集合本身已受
    # `scoped_conditions` 数据范围约束，不会再越权。
    if not teacher_ids:
        return []
    return list(
        (
            await session.exec(
                select(EduDutyDaily).where(
                    EduDutyDaily.teacher_id.in_(teacher_ids),
                    EduDutyDaily.deleted_at.is_(None),
                    EduDutyDaily.duty_date >= date_from,
                    EduDutyDaily.duty_date <= date_to,
                )
            )
        ).all()
    )


async def warning_rows(
    session: AsyncSession,
    *,
    teacher_ids: set[UUID],
    date_from: date,
    date_to: date,
) -> list[EduDutyWarning]:
    # 只按教师与日期收口：**不再用 org_id 过滤**。
    # 预警的 org_id 取教师所属组织，可能与操作人的可写组织不同（教师挂校区、
    # 操作人是根组织管理员），按 org 过滤会漏掉旧行 → 旧行不软删 → 新行撞
    # `uk_edu_att_duty_warning_teacher_date_type`。教师集合本身已受数据范围约束。
    if not teacher_ids:
        return []
    return list(
        (
            await session.exec(
                select(EduDutyWarning).where(
                    EduDutyWarning.teacher_id.in_(teacher_ids),
                    EduDutyWarning.deleted_at.is_(None),
                    EduDutyWarning.duty_date >= date_from,
                    EduDutyWarning.duty_date <= date_to,
                )
            )
        ).all()
    )


async def org_ids_of(user: AuthenticatedUser) -> list[UUID]:
    """当前用户可写的组织集合（写组织 + 可访问组织）。"""
    return sorted({UUID(str(value)) for value in [user.org_id, *user.org_ids] if value}, key=str)
