"""教学质量评估（需求 16 / P2-1）的 SQL/ORM 层：指标、任务、教师范围、评估记录。

分层约定：本模块只做 SQL 与 ORM，**不做业务判定与聚合**；加权、等级、排名、
告警与建议在 `quality_service.py`，跨模块取数在 `metrics.py`。

软删列不统一（本项目通病）：
- `edu_eval_quality_metric` / `_task` / `_record` **有** `deleted_at`；
- `edu_eval_quality_task_teacher` **没有**（子记录表，重聚合物理重建）。
写 `deleted_at.is_(None)` 前先确认模型确实有该列。
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import delete, func, or_
from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

from app.auth.scope_filters import scoped_conditions
from app.auth.schemas import AuthenticatedUser
from app.framework.datetime_local import format_display_datetime
from app.framework.db.models import utc_now
from app.modules.department.models import SysDepartment
from app.modules.organization.models import SysOrg
from app.modules.masterdata.models import MdPerson

from .models import (
    EduQualityMetric,
    EduQualityRecord,
    EduQualityTask,
    EduQualityTaskTeacher,
    EduTeacher,
)

PERM = "education:quality:view"


async def organizations(session: AsyncSession, user: AuthenticatedUser, permission: str) -> list[dict[str, str]]:
    """与教育基础资料一致，仅返回授权范围内有效的学校归属机构。"""
    from app.auth.scope_filters import org_column_scope_condition
    from .organization_rules import SCHOOL_LEVEL_TYPES

    statement = select(SysOrg).where(
        SysOrg.deleted_at.is_(None), SysOrg.is_active.is_(True),
        SysOrg.org_type_code.in_(tuple(SCHOOL_LEVEL_TYPES)),
    )
    condition = org_column_scope_condition(SysOrg.id, user, permission)
    if condition is not None:
        statement = statement.where(condition)
    rows = (await session.exec(statement.order_by(SysOrg.sort_no, SysOrg.org_name))).all()
    return [{"value": str(row.id), "label": row.org_name} for row in rows]


async def departments(session: AsyncSession) -> list[dict[str, Any]]:
    rows = (
        await session.exec(
            select(SysDepartment).where(SysDepartment.deleted_at.is_(None)).order_by(SysDepartment.department_name)
        )
    ).all()
    return [{"id": str(row.id), "department_name": row.department_name} for row in rows]


async def department_names(session: AsyncSession, ids: set[UUID]) -> dict[UUID, str]:
    """部门 id → 名称。键统一成 `uuid.UUID`：驱动层返回的 UUID 不能与 `uuid.UUID` 互相 hash。"""
    if not ids:
        return {}
    rows = (
        await session.exec(select(SysDepartment.id, SysDepartment.department_name).where(SysDepartment.id.in_(ids)))
    ).all()
    return {UUID(str(row[0])): row[1] for row in rows}


async def teachers(
    session: AsyncSession,
    user: AuthenticatedUser,
    *,
    permission: str = PERM,
    ids: list[UUID] | None = None,
    keyword: str = "",
) -> list[dict[str, Any]]:
    """可纳入评估的教师清单（在任 + 未删除），带工号与姓名。"""
    stmt = (
        select(EduTeacher, MdPerson)
        .join(MdPerson, MdPerson.party_id == EduTeacher.party_id, isouter=True)
        .where(
            *scoped_conditions(EduTeacher, user, permission),
            EduTeacher.deleted_at.is_(None),
            EduTeacher.is_active.is_(True),
        )
    )
    if ids is not None:
        stmt = stmt.where(EduTeacher.id.in_(ids))
    if keyword:
        stmt = stmt.where(
            or_(MdPerson.full_name.ilike(f"%{keyword}%"), EduTeacher.teacher_no.ilike(f"%{keyword}%"))
        )
    rows = (await session.exec(stmt.order_by(EduTeacher.teacher_no).limit(1000))).all()
    teacher_ids = {UUID(str(teacher.id)) for teacher, _person in rows}
    dept_map = await departments_of_teachers(session, teacher_ids)
    dept_names = await department_names(session, {value for value in dept_map.values() if value})
    return [
        {
            "id": str(teacher.id),
            "teacher_no": teacher.teacher_no,
            "full_name": (person.full_name if person else None) or teacher.teacher_no,
            "org_id": str(teacher.org_id),
            "department_id": str(dept_map[UUID(str(teacher.id))]) if dept_map.get(UUID(str(teacher.id))) else None,
            "department_name": dept_names.get(dept_map.get(UUID(str(teacher.id))), "") if dept_map.get(UUID(str(teacher.id))) else "",
        }
        for teacher, person in rows
    ]


async def teacher_profiles(session: AsyncSession, ids: set[UUID]) -> dict[UUID, dict[str, Any]]:
    """教师 → 工号 / 姓名 / 组织。"""
    if not ids:
        return {}
    rows = (
        await session.exec(
            select(EduTeacher, MdPerson)
            .join(MdPerson, MdPerson.party_id == EduTeacher.party_id, isouter=True)
            .where(EduTeacher.id.in_(ids))
        )
    ).all()
    return {
        UUID(str(teacher.id)): {
            "teacher_no": teacher.teacher_no,
            "full_name": (person.full_name if person else None) or teacher.teacher_no,
            "org_id": teacher.org_id,
        }
        for teacher, person in rows
    }


async def departments_of_teachers(session: AsyncSession, teacher_ids: set[UUID]) -> dict[UUID, UUID | None]:
    """教师 → 部门（主岗、未结束的任职，与坐班模块同一口径）。"""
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
    result: dict[UUID, UUID | None] = {UUID(str(teacher_id)): None for teacher_id in teacher_ids}
    for teacher_id, department_id in rows:
        if department_id is not None:
            result[UUID(str(teacher_id))] = UUID(str(department_id))
    return result


# ───────── 指标定义 ─────────
async def metrics(session: AsyncSession, *, active_only: bool = False) -> list[EduQualityMetric]:
    stmt = select(EduQualityMetric).where(EduQualityMetric.deleted_at.is_(None))
    if active_only:
        stmt = stmt.where(EduQualityMetric.is_active.is_(True))
    return list((await session.exec(stmt.order_by(EduQualityMetric.sort_no, EduQualityMetric.metric_key))).all())


async def metric_of(session: AsyncSession, metric_key: str) -> EduQualityMetric | None:
    return (
        await session.exec(
            select(EduQualityMetric).where(
                EduQualityMetric.metric_key == metric_key, EduQualityMetric.deleted_at.is_(None)
            )
        )
    ).first()


# ───────── 评估任务 ─────────
def task_statement(user: AuthenticatedUser, params: Any, permission: str = PERM):
    stmt = select(EduQualityTask).where(
        *scoped_conditions(EduQualityTask, user, permission),
        EduQualityTask.deleted_at.is_(None),
    )
    if getattr(params, "status_code", None):
        stmt = stmt.where(EduQualityTask.status_code == params.status_code)
    if getattr(params, "department_id", None):
        stmt = stmt.where(EduQualityTask.department_id == params.department_id)
    if getattr(params, "period_type_code", None):
        stmt = stmt.where(EduQualityTask.period_type_code == params.period_type_code)
    if getattr(params, "keyword", None):
        stmt = stmt.where(
            or_(
                EduQualityTask.title.ilike(f"%{params.keyword}%"),
                EduQualityTask.task_no.ilike(f"%{params.keyword}%"),
                EduQualityTask.period_label.ilike(f"%{params.keyword}%"),
            )
        )
    return stmt


async def list_tasks(session: AsyncSession, user: AuthenticatedUser, params: Any) -> dict[str, Any]:
    stmt = task_statement(user, params)
    total = (await session.exec(select(func.count()).select_from(stmt.subquery()))).one()
    rows = (
        await session.exec(
            stmt.order_by(EduQualityTask.created_at.desc())
            .offset((params.page - 1) * params.page_size)
            .limit(params.page_size)
        )
    ).all()
    return {
        "items": [await _task_view(session, row) for row in rows],
        "total": total,
        "page": params.page,
        "page_size": params.page_size,
    }


async def _task_view(session: AsyncSession, row: EduQualityTask) -> dict[str, Any]:
    names = await department_names(session, {row.department_id} if row.department_id else set())
    org = await session.get(SysOrg, row.org_id)
    teacher_ids = list(
        (
            await session.exec(
                select(EduQualityTaskTeacher.teacher_id).where(EduQualityTaskTeacher.task_id == row.id)
            )
        ).all()
    )
    record_count = (
        await session.exec(
            select(func.count())
            .select_from(EduQualityRecord)
            .where(EduQualityRecord.task_id == row.id, EduQualityRecord.deleted_at.is_(None))
        )
    ).one()
    incomplete_count = (
        await session.exec(
            select(func.count())
            .select_from(EduQualityRecord)
            .where(
                EduQualityRecord.task_id == row.id,
                EduQualityRecord.deleted_at.is_(None),
                EduQualityRecord.completeness < 100,
            )
        )
    ).one()
    return {
        "id": str(row.id),
        "org_id": str(row.org_id),
        "org_name": org.org_name if org and org.deleted_at is None else "机构已停用",
        "task_no": row.task_no,
        "title": row.title,
        "period_type_code": row.period_type_code,
        "period_label": row.period_label,
        "period_start": row.period_start.isoformat() if row.period_start else None,
        "period_end": row.period_end.isoformat() if row.period_end else None,
        "department_id": str(row.department_id) if row.department_id else None,
        "department_name": names.get(row.department_id) if row.department_id else None,
        "status_code": row.status_code,
        "quality_weights": row.quality_weights or {},
        "performance_weights": row.performance_weights or {},
        "teacher_count": row.teacher_count,
        "teacher_ids": [str(item) for item in teacher_ids],
        "record_count": record_count,
        "incomplete_count": incomplete_count,
        "aggregated_at": format_display_datetime(row.aggregated_at),
        "published_at": format_display_datetime(row.published_at),
        "archived_at": format_display_datetime(row.archived_at),
        "created_at": format_display_datetime(row.created_at),
        "updated_at": format_display_datetime(row.updated_at),
        "remark": row.remark,
    }


async def task_of(session: AsyncSession, user: AuthenticatedUser, task_id: UUID) -> EduQualityTask | None:
    return (
        await session.exec(
            select(EduQualityTask).where(
                EduQualityTask.id == task_id,
                *scoped_conditions(EduQualityTask, user, PERM),
                EduQualityTask.deleted_at.is_(None),
            )
        )
    ).first()


async def task_view(session: AsyncSession, row: EduQualityTask) -> dict[str, Any]:
    return await _task_view(session, row)


# ───────── 任务教师范围 ─────────
async def task_teacher_ids(session: AsyncSession, task_id: UUID) -> list[UUID]:
    rows = (
        await session.exec(
            select(EduQualityTaskTeacher.teacher_id).where(EduQualityTaskTeacher.task_id == task_id)
        )
    ).all()
    return [UUID(str(value)) for value in rows]


async def replace_task_teachers(session: AsyncSession, task_id: UUID, rows: list[dict[str, Any]]) -> None:
    """重建任务教师范围（子记录表无软删列，直接物理重建）。"""
    await session.exec(delete(EduQualityTaskTeacher).where(EduQualityTaskTeacher.task_id == task_id))
    for row in rows:
        session.add(EduQualityTaskTeacher(task_id=task_id, **row))
    if rows:
        await session.flush()


# ───────── 评估记录 ─────────
def record_statement(user: AuthenticatedUser, params: Any, permission: str = PERM):
    stmt = select(EduQualityRecord).where(
        *scoped_conditions(EduQualityRecord, user, permission),
        EduQualityRecord.deleted_at.is_(None),
    )
    if getattr(params, "task_id", None):
        stmt = stmt.where(EduQualityRecord.task_id == params.task_id)
    if getattr(params, "department_id", None):
        stmt = stmt.where(EduQualityRecord.department_id == params.department_id)
    if getattr(params, "level_code", None):
        stmt = stmt.where(EduQualityRecord.level_code == params.level_code)
    if getattr(params, "min_score", None) is not None:
        stmt = stmt.where(EduQualityRecord.teaching_quality_score >= params.min_score)
    if getattr(params, "max_score", None) is not None:
        stmt = stmt.where(EduQualityRecord.teaching_quality_score <= params.max_score)
    if getattr(params, "keyword", None):
        stmt = stmt.where(
            or_(
                EduQualityRecord.teacher_name_snapshot.ilike(f"%{params.keyword}%"),
                EduQualityRecord.teacher_no_snapshot.ilike(f"%{params.keyword}%"),
            )
        )
    return stmt


async def list_records(session: AsyncSession, user: AuthenticatedUser, params: Any) -> dict[str, Any]:
    stmt = record_statement(user, params)
    total = (await session.exec(select(func.count()).select_from(stmt.subquery()))).one()
    rows = (
        await session.exec(
            stmt.order_by(
                EduQualityRecord.teaching_quality_score.is_(None),
                EduQualityRecord.teaching_quality_score.desc(),
                EduQualityRecord.teacher_no_snapshot,
            )
            .offset((params.page - 1) * params.page_size)
            .limit(params.page_size)
        )
    ).all()
    return {
        "items": [record_view(row) for row in rows],
        "total": total,
        "page": params.page,
        "page_size": params.page_size,
    }


def record_view(row: EduQualityRecord) -> dict[str, Any]:
    return {
        "id": str(row.id),
        "task_id": str(row.task_id),
        "teacher_id": str(row.teacher_id),
        "teacher_no": row.teacher_no_snapshot,
        "teacher_name": row.teacher_name_snapshot,
        "department_id": str(row.department_id) if row.department_id else None,
        "department_name": row.department_name_snapshot,
        "subject_name": row.subject_name,
        "metric_scores": row.metric_scores or {},
        "source_snapshots": row.source_snapshots or {},
        "collaboration_remark": row.collaboration_remark,
        "attendance": row.attendance or {},
        "employment": row.employment or {},
        "teaching_quality_score": _decimal(row.teaching_quality_score),
        "performance_score": _decimal(row.performance_score),
        "level_code": row.level_code,
        "department_rank": row.department_rank,
        "school_rank": row.school_rank,
        "completeness": row.completeness,
        "alerts": row.alerts or [],
        "suggestions": row.suggestions or [],
        "computed_at": format_display_datetime(row.computed_at),
        "updated_at": format_display_datetime(row.updated_at),
    }


def _decimal(value: Decimal | None) -> float | None:
    return float(value) if value is not None else None


async def records_of_task(session: AsyncSession, task_id: UUID) -> list[EduQualityRecord]:
    return list(
        (
            await session.exec(
                select(EduQualityRecord).where(
                    EduQualityRecord.task_id == task_id, EduQualityRecord.deleted_at.is_(None)
                )
            )
        ).all()
    )


async def record_of(
    session: AsyncSession, user: AuthenticatedUser, record_id: UUID
) -> EduQualityRecord | None:
    return (
        await session.exec(
            select(EduQualityRecord).where(
                EduQualityRecord.id == record_id,
                *scoped_conditions(EduQualityRecord, user, PERM),
                EduQualityRecord.deleted_at.is_(None),
            )
        )
    ).first()


async def soft_delete_records(session: AsyncSession, rows: list[EduQualityRecord], actor: UUID, moment: datetime) -> None:
    """软删旧评估记录：重聚合先撤旧再落新，保留历史痕迹且避开部分唯一索引。"""
    for row in rows:
        row.deleted_at = moment
        row.deleted_by = actor
        session.add(row)
    if rows:
        await session.flush()


# 评估任务编号前缀（ZL####）；质量评估模块自己的取号口径。
TASK_NO_PREFIX = "ZL"


async def next_task_no(session: AsyncSession, org_id: UUID) -> str:
    """评估任务编号（`ZL` + 序号）；质量评估模块自己的取号口径。"""
    from .repository import next_entity_code

    return await next_entity_code(
        session, table=EduQualityTask, field="task_no", prefix=TASK_NO_PREFIX, org_id=org_id
    )


async def org_ids_of(user: AuthenticatedUser) -> list[UUID]:
    """当前用户可写的组织集合（写组织 + 可访问组织）。"""
    return sorted({UUID(str(value)) for value in [user.org_id, *user.org_ids] if value}, key=str)


def now() -> datetime:
    return utc_now()
