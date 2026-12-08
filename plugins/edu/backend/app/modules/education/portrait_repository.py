"""教师画像（需求 2 / P2-2）的 SQL/ORM 层：维度、指标、快照、成长任务与教师结构信息。

分层约定：本模块只做 SQL 与 ORM，**不做业务判定与评分**；维度/指标权重校验、
画像合成、结构统计与权限过滤在 `portrait_service.py`，跨模块取数在 `metrics.py`。

软删列：`edu_eval_portrait_dimension` / `_metric` / `_snapshot` / `_growth` **都有** `deleted_at`。
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import and_, func, or_
from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

from app.auth.scope_filters import scoped_conditions
from app.auth.schemas import AuthenticatedUser
from app.framework.datetime_local import format_display_datetime
from app.framework.db.models import utc_now
from app.modules.masterdata.models import MdPerson

from .models import (
    EduClassHeadTeacher,
    EduCourse,
    EduCourseOffering,
    EduOfferingTeacher,
    EduPortraitDimension,
    EduPortraitGrowth,
    EduPortraitMetric,
    EduPortraitSnapshot,
    EduTeacher,
)

PERM = "education:portrait:view"


def _key(value: Any) -> UUID:
    """驱动层返回的是 `asyncpg.pgproto.UUID`，与 `uuid.UUID` 不能互相 hash，必须归一。"""
    return value if isinstance(value, UUID) else UUID(str(value))


def now() -> datetime:
    return utc_now()


# ───────── 维度 ─────────
async def dimensions(
    session: AsyncSession, *, active_only: bool = False, group_code: str | None = None
) -> list[EduPortraitDimension]:
    stmt = select(EduPortraitDimension).where(EduPortraitDimension.deleted_at.is_(None))
    if active_only:
        stmt = stmt.where(EduPortraitDimension.is_active.is_(True))
    if group_code:
        stmt = stmt.where(EduPortraitDimension.dimension_group_code == group_code)
    return list(
        (await session.exec(stmt.order_by(EduPortraitDimension.sort_no, EduPortraitDimension.dimension_key))).all()
    )


async def dimension_of(session: AsyncSession, dimension_id: UUID) -> EduPortraitDimension | None:
    return (
        await session.exec(
            select(EduPortraitDimension).where(
                EduPortraitDimension.id == dimension_id, EduPortraitDimension.deleted_at.is_(None)
            )
        )
    ).first()


async def dimension_of_key(session: AsyncSession, dimension_key: str) -> EduPortraitDimension | None:
    return (
        await session.exec(
            select(EduPortraitDimension).where(
                EduPortraitDimension.dimension_key == dimension_key,
                EduPortraitDimension.deleted_at.is_(None),
            )
        )
    ).first()


# ───────── 指标 ─────────
async def metrics(
    session: AsyncSession, *, dimension_id: UUID | None = None, active_only: bool = False
) -> list[EduPortraitMetric]:
    stmt = select(EduPortraitMetric).where(EduPortraitMetric.deleted_at.is_(None))
    if dimension_id is not None:
        stmt = stmt.where(EduPortraitMetric.dimension_id == dimension_id)
    if active_only:
        stmt = stmt.where(EduPortraitMetric.is_active.is_(True))
    return list((await session.exec(stmt.order_by(EduPortraitMetric.sort_no, EduPortraitMetric.metric_key))).all())


async def metric_of(session: AsyncSession, metric_id: UUID) -> EduPortraitMetric | None:
    return (
        await session.exec(
            select(EduPortraitMetric).where(
                EduPortraitMetric.id == metric_id, EduPortraitMetric.deleted_at.is_(None)
            )
        )
    ).first()


async def metric_of_key(
    session: AsyncSession, dimension_id: UUID, metric_key: str
) -> EduPortraitMetric | None:
    """某个维度下是否已挂同一个取数 key（同一个 key 可在不同维度各挂一行）。"""
    return (
        await session.exec(
            select(EduPortraitMetric).where(
                EduPortraitMetric.dimension_id == dimension_id,
                EduPortraitMetric.metric_key == metric_key,
                EduPortraitMetric.deleted_at.is_(None),
            )
        )
    ).first()


async def metrics_of_keys(
    session: AsyncSession, dimension_id: UUID, metric_keys: set[str]
) -> dict[str, EduPortraitMetric]:
    if not metric_keys:
        return {}
    rows = (
        await session.exec(
            select(EduPortraitMetric).where(
                EduPortraitMetric.dimension_id == dimension_id,
                EduPortraitMetric.metric_key.in_(metric_keys),
                EduPortraitMetric.deleted_at.is_(None),
            )
        )
    ).all()
    return {row.metric_key: row for row in rows}


# ───────── 教师与结构信息 ─────────
async def teacher_of_user(session: AsyncSession, user_id: UUID | None) -> EduTeacher | None:
    """当前登录人对应的教师身份（本人画像的入口，**不依赖数据范围**）。"""
    if user_id is None:
        return None
    return (
        await session.exec(
            select(EduTeacher)
            .join(MdPerson, MdPerson.party_id == EduTeacher.party_id)
            .where(
                MdPerson.user_id == _key(user_id),
                MdPerson.deleted_at.is_(None),
                EduTeacher.deleted_at.is_(None),
            )
        )
    ).first()


async def teacher_ids_of_user(session: AsyncSession, user_id: UUID | None) -> list[UUID]:
    """当前登录人绑定过的全部教师身份（跨租户多身份时用不到，这里保持单值语义）。"""
    row = await teacher_of_user(session, user_id)
    return [_key(row.id)] if row is not None else []


async def teachers(
    session: AsyncSession,
    user: AuthenticatedUser,
    *,
    permission: str = PERM,
    ids: list[UUID] | None = None,
    keyword: str = "",
    department_id: UUID | None = None,
) -> list[dict[str, Any]]:
    """可纳入画像的教师清单（在任 + 未删除），带工号、姓名、部门与结构信息。"""
    from . import quality_repository

    rows = await quality_repository.teachers(
        session, user, permission=permission, ids=ids, keyword=keyword
    )
    if department_id is not None:
        target = str(_key(department_id))
        rows = [row for row in rows if row.get("department_id") == target]
    if not rows:
        return rows
    structures = await teacher_structures(session, {_key(row["id"]) for row in rows})
    for row in rows:
        row["structure"] = structures.get(_key(row["id"]), {})
    return rows


async def teacher_profiles(session: AsyncSession, ids: set[UUID]) -> dict[UUID, dict[str, Any]]:
    """教师 → 工号 / 姓名 / 组织。"""
    from . import quality_repository

    profiles = await quality_repository.teacher_profiles(session, ids)
    return {_key(key): value for key, value in profiles.items()}


async def department_names(session: AsyncSession, ids: set[UUID]) -> dict[UUID, str]:
    from . import quality_repository

    return await quality_repository.department_names(session, ids)


async def departments_of_teachers(session: AsyncSession, teacher_ids: set[UUID]) -> dict[UUID, UUID | None]:
    from . import quality_repository

    return await quality_repository.departments_of_teachers(session, teacher_ids)


async def teacher_structures(session: AsyncSession, teacher_ids: set[UUID]) -> dict[UUID, dict[str, Any]]:
    """教师 → 结构信息（职称 / 学历 / 教龄 / 年龄 / 班主任 / 任课门数 / 主教学科）。

    数据来源：`hr_employee`（职称、学历、入职）+ `md_person`（出生日期、性别）
    + `hr_position_assignment`（主岗部门）+ `edu_class_head_teacher`（班主任）
    + `edu_sched_offering_teacher` → `edu_sched_course_offering` → `edu_course`（任课）。
    """
    if not teacher_ids:
        return {}
    from app.modules.hr.models import HrEmployee

    result: dict[UUID, dict[str, Any]] = {_key(item): {} for item in teacher_ids}
    rows = (
        await session.exec(
            select(EduTeacher, MdPerson, HrEmployee)
            .join(MdPerson, MdPerson.party_id == EduTeacher.party_id, isouter=True)
            .join(HrEmployee, HrEmployee.id == EduTeacher.employee_id, isouter=True)
            .where(EduTeacher.id.in_(teacher_ids))
        )
    ).all()
    for teacher, person, employee in rows:
        result[_key(teacher.id)] = {
            "teacher_type_code": teacher.teacher_type_code,
            "is_active": teacher.is_active,
            "title_level_code": employee.title_level_code if employee else None,
            "title_series_code": employee.title_series_code if employee else None,
            "highest_education_code": employee.highest_education_code if employee else None,
            "hire_date": employee.hire_date.isoformat() if employee and employee.hire_date else None,
            "employment_status_code": employee.employment_status_code if employee else None,
            "birth_date": person.birth_date.isoformat() if person and person.birth_date else None,
            "gender_code": person.gender_code if person else None,
            "full_name": (person.full_name if person else None) or teacher.teacher_no,
        }
    head_counts = await head_teacher_class_counts(session, teacher_ids)
    courses = await teacher_courses(session, teacher_ids)
    for teacher_id, payload in result.items():
        payload["head_teacher_class_count"] = head_counts.get(teacher_id, 0)
        payload["is_head_teacher"] = payload["head_teacher_class_count"] > 0
        payload["course_count"] = courses.get(teacher_id, {}).get("course_count", 0)
        payload["subject_name"] = courses.get(teacher_id, {}).get("subject_name")
    return result


async def head_teacher_class_counts(session: AsyncSession, teacher_ids: set[UUID]) -> dict[UUID, int]:
    """教师 → 在任班主任班级数（`valid_to` 为空表示仍在任）。"""
    if not teacher_ids:
        return {}
    rows = (
        await session.exec(
            select(EduClassHeadTeacher.teacher_id, func.count())
            .where(
                EduClassHeadTeacher.teacher_id.in_(teacher_ids),
                EduClassHeadTeacher.valid_to.is_(None),
            )
            .group_by(EduClassHeadTeacher.teacher_id)
        )
    ).all()
    return {_key(row[0]): int(row[1]) for row in rows}


async def teacher_courses(session: AsyncSession, teacher_ids: set[UUID]) -> dict[UUID, dict[str, Any]]:
    """教师 → 任课门数 + 主教学科（课时最多的一门课程）。

    `edu_sched_offering_teacher` 与 `edu_sched_course_offering` **都没有 `deleted_at`**。
    """
    if not teacher_ids:
        return {}
    rows = (
        await session.exec(
            select(
                EduOfferingTeacher.teacher_id,
                EduCourse.course_name,
                EduCourseOffering.weekly_periods,
                EduCourseOffering.id,
            )
            .join(EduCourseOffering, EduCourseOffering.id == EduOfferingTeacher.offering_id)
            .join(EduCourse, EduCourse.id == EduCourseOffering.course_id)
            .where(EduOfferingTeacher.teacher_id.in_(teacher_ids))
        )
    ).all()
    offerings: dict[UUID, set[str]] = {}
    tally: dict[UUID, dict[str, float]] = {}
    for teacher_id, course_name, weekly_periods, offering_id in rows:
        key = _key(teacher_id)
        offerings.setdefault(key, set()).add(str(offering_id))
        tally.setdefault(key, {})
        tally[key][course_name] = tally[key].get(course_name, 0.0) + float(weekly_periods or 1)
    result: dict[UUID, dict[str, Any]] = {}
    for teacher_id, courses in tally.items():
        subject = max(courses.items(), key=lambda item: item[1])[0] if courses else None
        result[teacher_id] = {"course_count": len(offerings.get(teacher_id, set())), "subject_name": subject}
    return result


# ───────── 画像快照 ─────────
def snapshot_statement(user: AuthenticatedUser, params: Any, permission: str = PERM):
    stmt = select(EduPortraitSnapshot).where(
        *scoped_conditions(EduPortraitSnapshot, user, permission),
        EduPortraitSnapshot.deleted_at.is_(None),
    )
    if getattr(params, "period_type_code", None):
        stmt = stmt.where(EduPortraitSnapshot.period_type_code == params.period_type_code)
    if getattr(params, "period_label", None):
        stmt = stmt.where(EduPortraitSnapshot.period_label == params.period_label)
    if getattr(params, "department_id", None):
        stmt = stmt.where(EduPortraitSnapshot.department_id == params.department_id)
    if getattr(params, "level_code", None):
        stmt = stmt.where(EduPortraitSnapshot.level_code == params.level_code)
    if getattr(params, "status_code", None):
        stmt = stmt.where(EduPortraitSnapshot.status_code == params.status_code)
    if getattr(params, "visibility_code", None):
        stmt = stmt.where(EduPortraitSnapshot.visibility_code == params.visibility_code)
    if getattr(params, "teacher_id", None):
        stmt = stmt.where(EduPortraitSnapshot.teacher_id == params.teacher_id)
    if getattr(params, "keyword", None):
        stmt = stmt.where(
            or_(
                EduPortraitSnapshot.teacher_name_snapshot.ilike(f"%{params.keyword}%"),
                EduPortraitSnapshot.teacher_no_snapshot.ilike(f"%{params.keyword}%"),
                EduPortraitSnapshot.period_label.ilike(f"%{params.keyword}%"),
            )
        )
    return stmt


async def list_snapshots(session: AsyncSession, user: AuthenticatedUser, params: Any) -> dict[str, Any]:
    stmt = snapshot_statement(user, params)
    total = (await session.exec(select(func.count()).select_from(stmt.subquery()))).one()
    rows = (
        await session.exec(
            stmt.order_by(
                EduPortraitSnapshot.total_score.is_(None),
                EduPortraitSnapshot.total_score.desc(),
                EduPortraitSnapshot.teacher_no_snapshot,
            )
            .offset((params.page - 1) * params.page_size)
            .limit(params.page_size)
        )
    ).all()
    return {
        "items": [snapshot_view(row) for row in rows],
        "total": total,
        "page": params.page,
        "page_size": params.page_size,
    }


async def snapshots_of_period(
    session: AsyncSession,
    *,
    period_type_code: str,
    period_label: str,
    teacher_ids: set[UUID] | None = None,
) -> list[EduPortraitSnapshot]:
    stmt = select(EduPortraitSnapshot).where(
        EduPortraitSnapshot.period_type_code == period_type_code,
        EduPortraitSnapshot.period_label == period_label,
        EduPortraitSnapshot.deleted_at.is_(None),
    )
    if teacher_ids:
        stmt = stmt.where(EduPortraitSnapshot.teacher_id.in_(teacher_ids))
    return list((await session.exec(stmt)).all())


async def snapshot_of(session: AsyncSession, user: AuthenticatedUser, snapshot_id: UUID) -> EduPortraitSnapshot | None:
    return (
        await session.exec(
            select(EduPortraitSnapshot).where(
                EduPortraitSnapshot.id == snapshot_id,
                *scoped_conditions(EduPortraitSnapshot, user, PERM),
                EduPortraitSnapshot.deleted_at.is_(None),
            )
        )
    ).first()


async def snapshot_of_teacher(
    session: AsyncSession, *, teacher_id: UUID, period_type_code: str, period_label: str, published_only: bool = False
) -> EduPortraitSnapshot | None:
    stmt = select(EduPortraitSnapshot).where(
        EduPortraitSnapshot.teacher_id == teacher_id,
        EduPortraitSnapshot.period_type_code == period_type_code,
        EduPortraitSnapshot.period_label == period_label,
        EduPortraitSnapshot.deleted_at.is_(None),
    )
    if published_only:
        stmt = stmt.where(EduPortraitSnapshot.status_code == "published")
    return (await session.exec(stmt)).first()


async def latest_snapshot_of_teacher(session: AsyncSession, teacher_id: UUID) -> EduPortraitSnapshot | None:
    return (await session.exec(select(EduPortraitSnapshot).where(
        EduPortraitSnapshot.teacher_id == teacher_id, EduPortraitSnapshot.deleted_at.is_(None),
    ).order_by(EduPortraitSnapshot.period_end.desc(), EduPortraitSnapshot.updated_at.desc()).limit(1))).first()


async def soft_delete_snapshots(
    session: AsyncSession, rows: list[EduPortraitSnapshot], actor: UUID | None, moment: datetime
) -> None:
    """软删旧快照：重算先撤旧再落新，保持既有周期口径唯一（`uk_..._teacher_period`）。"""
    for row in rows:
        row.deleted_at = moment
        row.deleted_by = actor
        session.add(row)
    if rows:
        await session.flush()


async def periods(session: AsyncSession, user: AuthenticatedUser) -> list[dict[str, Any]]:
    """已产生快照的周期清单（供筛选下拉）。"""
    rows = (
        await session.exec(
            select(EduPortraitSnapshot.period_type_code, EduPortraitSnapshot.period_label)
            .where(
                *scoped_conditions(EduPortraitSnapshot, user, PERM),
                EduPortraitSnapshot.deleted_at.is_(None),
            )
            .group_by(EduPortraitSnapshot.period_type_code, EduPortraitSnapshot.period_label)
            .order_by(EduPortraitSnapshot.period_label.desc())
        )
    ).all()
    return [{"period_type_code": row[0], "period_label": row[1]} for row in rows]


def snapshot_view(row: EduPortraitSnapshot) -> dict[str, Any]:
    return {
        "id": str(row.id),
        "org_id": str(row.org_id),
        "teacher_id": str(row.teacher_id),
        "teacher_no": row.teacher_no_snapshot,
        "teacher_name": row.teacher_name_snapshot,
        "department_id": str(row.department_id) if row.department_id else None,
        "department_name": row.department_name_snapshot,
        "subject_name": row.subject_name,
        "period_type_code": row.period_type_code,
        "period_label": row.period_label,
        "period_start": row.period_start.isoformat() if row.period_start else None,
        "period_end": row.period_end.isoformat() if row.period_end else None,
        "structure": row.structure or {},
        "dimension_scores": row.dimension_scores or {},
        "metric_scores": row.metric_scores or {},
        "source_snapshots": row.source_snapshots or {},
        "total_score": _decimal(row.total_score),
        "level_code": row.level_code,
        "department_rank": row.department_rank,
        "school_rank": row.school_rank,
        "highlights": row.highlights or [],
        "risks": row.risks or [],
        "suggestions": row.suggestions or [],
        "completeness": row.completeness,
        "visibility_code": row.visibility_code,
        "status_code": row.status_code,
        "computed_at": format_display_datetime(row.computed_at),
        "published_at": format_display_datetime(row.published_at),
        "updated_at": format_display_datetime(row.updated_at),
        "remark": row.remark,
    }


def _decimal(value: Decimal | None) -> float | None:
    return float(value) if value is not None else None


# ───────── 成长任务 ─────────
async def list_growths(session: AsyncSession, user: AuthenticatedUser, params: Any, *, org_id: UUID | None = None) -> dict[str, Any]:
    stmt = select(EduPortraitGrowth).where(
        *scoped_conditions(EduPortraitGrowth, user, PERM),
        EduPortraitGrowth.deleted_at.is_(None),
    )
    if getattr(params, "teacher_id", None):
        stmt = stmt.where(EduPortraitGrowth.teacher_id == params.teacher_id)
    if org_id is not None:
        stmt = stmt.where(EduPortraitGrowth.org_id == org_id)
    if getattr(params, "dimension_key", None):
        stmt = stmt.where(EduPortraitGrowth.dimension_key == params.dimension_key)
    if getattr(params, "status_code", None):
        stmt = stmt.where(EduPortraitGrowth.status_code == params.status_code)
    if getattr(params, "source_code", None):
        stmt = stmt.where(EduPortraitGrowth.source_code == params.source_code)
    if getattr(params, "keyword", None):
        stmt = stmt.where(EduPortraitGrowth.title.ilike(f"%{params.keyword}%"))
    total = (await session.exec(select(func.count()).select_from(stmt.subquery()))).one()
    rows = (
        await session.exec(
            stmt.order_by(
                EduPortraitGrowth.status_code,
                EduPortraitGrowth.due_date.is_(None),
                EduPortraitGrowth.due_date,
                EduPortraitGrowth.created_at.desc(),
            )
            .offset((params.page - 1) * params.page_size)
            .limit(params.page_size)
        )
    ).all()
    names = {key: value["full_name"] for key, value in (await teacher_profiles(session, {_key(row.teacher_id) for row in rows})).items()}
    return {
        "items": [growth_view(row, names.get(_key(row.teacher_id))) for row in rows],
        "total": total,
        "page": params.page,
        "page_size": params.page_size,
    }


async def growths_of_teachers(
    session: AsyncSession, teacher_ids: set[UUID], *, source_code: str | None = None
) -> list[EduPortraitGrowth]:
    if not teacher_ids:
        return []
    stmt = select(EduPortraitGrowth).where(
        EduPortraitGrowth.teacher_id.in_(teacher_ids),
        EduPortraitGrowth.deleted_at.is_(None),
    )
    if source_code:
        stmt = stmt.where(EduPortraitGrowth.source_code == source_code)
    return list((await session.exec(stmt)).all())


async def personal_growths(session: AsyncSession, teacher_id: UUID, org_id: UUID) -> list[EduPortraitGrowth]:
    """Unattached tasks and tasks linked to visible snapshots of this teacher."""
    stmt = select(EduPortraitGrowth).outerjoin(
        EduPortraitSnapshot, EduPortraitGrowth.snapshot_id == EduPortraitSnapshot.id,
    ).where(
        EduPortraitGrowth.teacher_id == teacher_id, EduPortraitGrowth.org_id == org_id,
        EduPortraitGrowth.deleted_at.is_(None),
        or_(EduPortraitGrowth.snapshot_id.is_(None), and_(
            EduPortraitSnapshot.teacher_id == teacher_id, EduPortraitSnapshot.org_id == org_id,
            EduPortraitSnapshot.deleted_at.is_(None), EduPortraitSnapshot.visibility_code != "hidden",
        )),
    ).order_by(EduPortraitGrowth.due_date.asc().nulls_last(), EduPortraitGrowth.created_at.desc())
    return list((await session.exec(stmt)).all())


async def growth_snapshot_matches(session: AsyncSession, snapshot_id: UUID, teacher_id: UUID, org_id: UUID) -> bool:
    return (await session.exec(select(EduPortraitSnapshot.id).where(
        EduPortraitSnapshot.id == snapshot_id, EduPortraitSnapshot.teacher_id == teacher_id,
        EduPortraitSnapshot.org_id == org_id, EduPortraitSnapshot.deleted_at.is_(None),
    ))).first() is not None


async def growth_of(session: AsyncSession, user: AuthenticatedUser, growth_id: UUID) -> EduPortraitGrowth | None:
    return (
        await session.exec(
            select(EduPortraitGrowth).where(
                EduPortraitGrowth.id == growth_id,
                *scoped_conditions(EduPortraitGrowth, user, PERM),
                EduPortraitGrowth.deleted_at.is_(None),
            )
        )
    ).first()


def growth_view(row: EduPortraitGrowth, teacher_name: str | None = None) -> dict[str, Any]:
    return {
        "id": str(row.id),
        "org_id": str(row.org_id),
        "snapshot_id": str(row.snapshot_id) if row.snapshot_id else None,
        "teacher_id": str(row.teacher_id),
        "teacher_name": teacher_name,
        "dimension_key": row.dimension_key,
        "title": row.title,
        "content": row.content,
        "source_code": row.source_code,
        "due_date": row.due_date.isoformat() if row.due_date else None,
        "status_code": row.status_code,
        "progress": row.progress,
        "completed_at": format_display_datetime(row.completed_at),
        "remark": row.remark,
        "updated_at": format_display_datetime(row.updated_at),
    }


async def org_ids_of(user: AuthenticatedUser) -> list[UUID]:
    """当前用户可写的组织集合（写组织 + 可访问组织）。"""
    return sorted({_key(value) for value in [user.org_id, *user.org_ids] if value}, key=str)


async def published_quality_scores(session: AsyncSession, teacher_ids: set[UUID]) -> dict[UUID, dict[str, Any]]:
    """教师 → 最近一次**已发布**教学质量评估记录的综合分与取数快照。

    画像的「数字素养」维度取这个值；只认 `status_code='published'` 的任务，
    与 `metrics.py` 的「只取已发布数据」口径一致。同一教师多次评估取发布时间最新的一条。
    """
    if not teacher_ids:
        return {}
    from .models import EduQualityRecord, EduQualityTask

    rows = (
        await session.exec(
            select(EduQualityRecord, EduQualityTask)
            .join(EduQualityTask, EduQualityTask.id == EduQualityRecord.task_id)
            .where(
                EduQualityRecord.teacher_id.in_(teacher_ids),
                EduQualityRecord.deleted_at.is_(None),
                EduQualityTask.deleted_at.is_(None),
                EduQualityTask.status_code == "published",
            )
            .order_by(EduQualityTask.published_at.desc().nullslast(), EduQualityTask.updated_at.desc())
        )
    ).all()
    result: dict[UUID, dict[str, Any]] = {}
    for record, task in rows:
        key = _key(record.teacher_id)
        if key in result:
            continue
        result[key] = {
            "score": float(record.teaching_quality_score) if record.teaching_quality_score is not None else None,
            "snapshot": {
                "score": float(record.teaching_quality_score) if record.teaching_quality_score is not None else None,
                "source": "quality",
                "sampleSize": 1,
                "summary": f"取自教学质量评估「{task.period_label}」（任务号 {task.task_no}）的已发布综合分。",
                "levelCode": record.level_code,
                "updatedAt": format_display_datetime(record.computed_at),
            },
        }
    return result


def today() -> date:
    return datetime.now().date()
