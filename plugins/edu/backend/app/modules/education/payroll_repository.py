"""教师薪酬与工资核算数据访问（需求 84 后半段 / B-1）。

分层约定：本层只做查询与写入组织，业务规则在 ``payroll_service`` /
``payroll_calculation``。跨模块取数（考勤、课表、请假）也走这里，
这样「工资数据从哪来」在一处可查。
"""

from __future__ import annotations

from .schedule_release_repository import effective_plan_condition
from datetime import date
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import func, or_
from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

from app.auth.schemas import AuthenticatedUser
from app.auth.scope_filters import accessible_org_ids
from app.framework.db.tenant import use_tenant_schema

from .models import (
    EduCourseOffering,
    EduDutyDaily,
    EduScheduleEntry,
    EduSchedulePlan,
    EduTeacher,
    EduTerm,
)
from .payroll_models import (
    HrPayrollDeductRule,
    HrPayrollSalaryStandard,
    HrPayrollSheet,
    HrPayrollSheetItem,
)


async def teacher_names(session: AsyncSession, teacher_ids: list[UUID]) -> dict[UUID, dict[str, Any]]:
    """教师 → {teacher_no, full_name}（带姓名，列表与导出都要显示人名）。"""
    ids = [value for value in teacher_ids if value]
    if not ids:
        return {}
    # 复用坐班模块的取数（教师 + 人员姓名），避免同一口径写两遍
    from .duty_repository import teacher_names as _names

    return await _names(session, set(ids))


async def teacher_org_ids(session: AsyncSession) -> set[UUID]:
    """实际有教师的组织集合。

    「不限组织」时不能用 ``user.org_id``兜底：管理员主组织是根组织，
    而教师挂在学校/校区侧，直接按主组织过滤会查不到人。
    """
    rows = (
        await session.exec(
            select(EduTeacher.org_id).where(
                EduTeacher.deleted_at.is_(None),
                EduTeacher.is_active.is_(True),
            )
        )
    ).all()
    return set(rows)


async def salary_standard_org_ids(session: AsyncSession) -> set[UUID]:
    """实际存在薪酬标准的组织集合（不限组织时按此取范围，别按 user.org_id 兜底）。"""
    rows = (
        await session.exec(
            select(HrPayrollSalaryStandard.org_id).where(
                HrPayrollSalaryStandard.deleted_at.is_(None)
            )
        )
    ).all()
    return set(rows)


async def deduct_rule_org_ids(session: AsyncSession) -> set[UUID]:
    """实际存在扣款规则的组织集合。"""
    rows = (
        await session.exec(
            select(HrPayrollDeductRule.org_id).where(HrPayrollDeductRule.deleted_at.is_(None))
        )
    ).all()
    return set(rows)


async def teacher_options(session: AsyncSession, org_id: UUID) -> list[dict[str, Any]]:
    """薪酬相关的教师下拉：``[{teacher_id, teacher_no, full_name}]``。

    ⚠️ 刻意**不 join** ``hr_payroll_salary_standard``：薪酬标准的「新增」表单要选的
    恰恰是**还没有标准**的教师，只列已配置的会让下拉空掉（需求反馈的死循环 bug）。

    ⚠️ 也不要 join ``sys_user``：演示库多数教师没有登录账号，内连接会把人过滤掉。
    与 ``teacher_leave_repository.teachers_for_substitute`` 同一口径。
    """
    from app.modules.masterdata.models import MdPerson

    rows = (
        await session.exec(
            select(EduTeacher, MdPerson)
            .join(MdPerson, MdPerson.party_id == EduTeacher.party_id)
            .where(
                EduTeacher.org_id == org_id,
                EduTeacher.deleted_at.is_(None),
                EduTeacher.is_active.is_(True),
                MdPerson.deleted_at.is_(None),
            )
        )
    ).all()
    return [
        {
            "teacher_id": teacher.id,
            "teacher_no": teacher.teacher_no,
            "full_name": (person.full_name if person else "") or teacher.teacher_no,
        }
        for teacher, person in rows
    ]


async def writable_org_ids(
    session: AsyncSession, user: AuthenticatedUser, permission: str
) -> set[UUID] | None:
    """当前用户在该权限下可写的组织集合；``None`` 表示不限（管理员全组织）。"""
    if getattr(user, "org_access_mode_code", "") == "all":
        return None
    try:
        return set(accessible_org_ids(user))
    except Exception:
        return None


# ─────────────────────────── 薪酬标准 ───────────────────────────


async def salary_standards(
    session: AsyncSession, *, org_id: UUID, params: Any | None = None
) -> list[HrPayrollSalaryStandard]:
    query = select(HrPayrollSalaryStandard).where(
        HrPayrollSalaryStandard.org_id == org_id,
        HrPayrollSalaryStandard.deleted_at.is_(None),
    )
    if params is not None:
        if getattr(params, "teacher_id", None):
            query = query.where(HrPayrollSalaryStandard.teacher_id == params.teacher_id)
        if getattr(params, "is_active", None) is not None:
            query = query.where(HrPayrollSalaryStandard.is_active.is_(params.is_active))
    rows = (
        await session.exec(
            query.order_by(
                HrPayrollSalaryStandard.teacher_id, HrPayrollSalaryStandard.valid_from.desc()
            )
        )
    ).all()
    return list(rows)


async def salary_standard_by_id(
    session: AsyncSession, standard_id: UUID
) -> HrPayrollSalaryStandard | None:
    return (
        await session.exec(
            select(HrPayrollSalaryStandard).where(
                HrPayrollSalaryStandard.id == standard_id,
                HrPayrollSalaryStandard.deleted_at.is_(None),
            )
        )
    ).first()


async def salary_standard(
    session: AsyncSession, teacher_id: UUID, valid_from: date
) -> HrPayrollSalaryStandard | None:
    """某教师在指定日期生效的薪酬标准（左闭右开，取 ``valid_from`` 最大且未失效的一条）。"""
    rows = (
        await session.exec(
            select(HrPayrollSalaryStandard)
            .where(
                HrPayrollSalaryStandard.teacher_id == teacher_id,
                HrPayrollSalaryStandard.deleted_at.is_(None),
                HrPayrollSalaryStandard.valid_from <= valid_from,
                or_(
                    HrPayrollSalaryStandard.valid_to.is_(None),
                    HrPayrollSalaryStandard.valid_to > valid_from,
                ),
            )
            .order_by(HrPayrollSalaryStandard.valid_from.desc())
        )
    ).all()
    return rows[0] if rows else None


async def latest_calculated_period_start(
    session: AsyncSession, teacher_id: UUID
) -> date | None:
    """最近一次**已核算**的工资单起始日（用于挡住「改标准影响历史工资」）。"""
    value = (
        await session.exec(
            select(func.max(HrPayrollSheet.period_start)).where(
                HrPayrollSheet.teacher_id == teacher_id,
                HrPayrollSheet.status_code.not_in(("voided",)),
            )
        )
    ).one()
    return value


# ─────────────────────────── 扣款规则 ───────────────────────────


async def deduct_rules(
    session: AsyncSession, *, org_id: UUID, only_active: bool = False
) -> list[HrPayrollDeductRule]:
    query = select(HrPayrollDeductRule).where(
        HrPayrollDeductRule.org_id == org_id, HrPayrollDeductRule.deleted_at.is_(None)
    )
    if only_active:
        query = query.where(HrPayrollDeductRule.is_active.is_(True))
    rows = (await session.exec(query.order_by(HrPayrollDeductRule.rule_no))).all()
    return list(rows)


async def deduct_rule_by_id(session: AsyncSession, rule_id: UUID) -> HrPayrollDeductRule | None:
    return (
        await session.exec(
            select(HrPayrollDeductRule).where(
                HrPayrollDeductRule.id == rule_id, HrPayrollDeductRule.deleted_at.is_(None)
            )
        )
    ).first()


# ─────────────────────────── 工资单 ───────────────────────────


async def sheets(
    session: AsyncSession, *, org_id: UUID, params: Any, org_ids: list[UUID] | None = None
) -> tuple[list[HrPayrollSheet], int]:
    """工资单查询。

    ``org_ids`` 显式给多组织时优先（管理员不限组织，需跨学校/校区合并查）；
    否则按 ``org_id`` 过滤。
    """
    query = select(HrPayrollSheet).where(HrPayrollSheet.status_code != "voided")
    if org_ids:
        query = query.where(HrPayrollSheet.org_id.in_(org_ids))
    else:
        query = query.where(HrPayrollSheet.org_id == org_id)
    if getattr(params, "status_code", None):
        query = query.where(HrPayrollSheet.status_code == params.status_code)
    if getattr(params, "teacher_id", None):
        query = query.where(HrPayrollSheet.teacher_id == params.teacher_id)
    if getattr(params, "period_start", None):
        query = query.where(HrPayrollSheet.period_end >= params.period_start)
    if getattr(params, "period_end", None):
        query = query.where(HrPayrollSheet.period_start <= params.period_end)
    if getattr(params, "period_label", None):
        query = query.where(HrPayrollSheet.period_label == params.period_label)
    keyword = getattr(params, "keyword", None)
    if keyword:
        query = query.where(
            or_(
                HrPayrollSheet.sheet_no.ilike(f"%{keyword.strip()}%"),
                HrPayrollSheet.teacher_name_snapshot.ilike(f"%{keyword.strip()}%"),
            )
        )
    total = int((await session.exec(select(func.count()).select_from(query.subquery()))).one())
    rows = (
        await session.exec(
            query.order_by(HrPayrollSheet.period_start.desc(), HrPayrollSheet.sheet_no)
            .offset((params.page - 1) * params.page_size)
            .limit(params.page_size)
        )
    ).all()
    return list(rows), total


async def sheet_by_id(
    session: AsyncSession, sheet_id: UUID, *, for_update: bool = False
) -> HrPayrollSheet | None:
    statement = select(HrPayrollSheet).where(HrPayrollSheet.id == sheet_id)
    if for_update:
        statement = statement.with_for_update()
    return (await session.exec(statement)).first()


async def sheet_by_period(
    session: AsyncSession, teacher_id: UUID, period_start: date
) -> HrPayrollSheet | None:
    """同一教师同一核算起始日只有一张单（唯一索引保证）。"""
    return (
        await session.exec(
            select(HrPayrollSheet).where(
                HrPayrollSheet.teacher_id == teacher_id,
                HrPayrollSheet.period_start == period_start,
            )
        )
    ).first()


async def sheet_items(session: AsyncSession, sheet_id: UUID) -> list[HrPayrollSheetItem]:
    rows = (
        await session.exec(
            select(HrPayrollSheetItem)
            .where(HrPayrollSheetItem.sheet_id == sheet_id)
            .order_by(HrPayrollSheetItem.rule_no_snapshot)
        )
    ).all()
    return list(rows)


async def delete_sheet_items(session: AsyncSession, sheet_id: UUID) -> None:
    for row in await sheet_items(session, sheet_id):
        await session.delete(row)
    await session.flush()


# ─────────────────────────── 跨模块取数 ───────────────────────────


async def duty_daily_between(
    session: AsyncSession, teacher_id: UUID, start: date, end: date
) -> list[EduDutyDaily]:
    """核算期内的坐班日汇总（未软删）。考勤扣款的取数基础。"""
    rows = (
        await session.exec(
            select(EduDutyDaily).where(
                EduDutyDaily.teacher_id == teacher_id,
                EduDutyDaily.duty_date >= start,
                EduDutyDaily.duty_date <= end,
                EduDutyDaily.deleted_at.is_(None),
            )
        )
    ).all()
    return list(rows)


async def published_entries_of_teacher(
    session: AsyncSession, org_id: UUID, teacher_id: UUID
) -> list[tuple[EduScheduleEntry, EduTerm]]:
    """该教师在**已发布课表**里的课表条目 → 所属学期。

    工资的「排课数量」只认已发布课表：草稿课表随时会改，拿它算工资毫无意义。
    任课关系用「未失效」判定（``valid_to`` 为空表示持续在岗），
    具体日期是否真的由他上，由 ``occurrence_dates`` 按周次展开后再过滤。
    """
    from .models import EduOfferingTeacher

    assignment = (
        select(EduOfferingTeacher.offering_id)
        .where(EduOfferingTeacher.teacher_id == teacher_id, EduOfferingTeacher.valid_to.is_(None))
        .correlate(None)
        .scalar_subquery()
    )
    rows = (
        await session.exec(
            select(EduScheduleEntry, EduTerm)
            .join(EduSchedulePlan, EduSchedulePlan.id == EduScheduleEntry.plan_id)
            .join(EduCourseOffering, EduCourseOffering.id == EduScheduleEntry.offering_id)
            .join(EduTerm, EduTerm.id == EduCourseOffering.term_id)
            .where(
                EduScheduleEntry.org_id == org_id,
                await effective_plan_condition(session),
                EduScheduleEntry.offering_id.in_(assignment),
                EduTerm.deleted_at.is_(None),
            )
        )
    ).all()
    return [(row[0], row[1]) for row in rows]


__all__ = [
    "deduct_rule_by_id",
    "deduct_rules",
    "delete_sheet_items",
    "duty_daily_between",
    "latest_calculated_period_start",
    "published_entries_of_teacher",
    "salary_standard",
    "salary_standard_by_id",
    "salary_standards",
    "sheet_by_id",
    "sheet_by_period",
    "sheet_items",
    "sheets",
    "teacher_names",
    "teacher_names",
    "teacher_options",
    "teacher_org_ids",
    "salary_standard_org_ids",
    "deduct_rule_org_ids",
    "writable_org_ids",
]