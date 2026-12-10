"""教师画像（需求 2 / P2-2）的唯一业务入口：维度/指标配置、画像计算、汇总统计、成长任务与导出。

## 需求口径（`docs/教务科、财务科需求文档.md` 需求 2）

> 将教师画像分为「教师个人画像」与「教务科汇总画像」两个页面并实行权限隔离：
> **教师仅能查看自己的画像、看不到考核打分**；同时调整汇总画像的布局与优先级排序，
> 将教师结构信息调整至页面下侧。

落实到本模块：

1. **本人视角**（`me()`）：只按登录人反查教师身份（`md_person.user_id` → `edu_teacher`），
   **不依赖数据范围**，因此教师哪怕只有 `related`/`self` 范围也一定能看到自己的画像。
2. **考核打分对教师隐藏**：`total_score` / `level_code` / `school_rank` / `department_rank`
   只有在 `visibility_code='full'` 时才回给教师本人；`scoreless`（默认）下这四个字段为 `None`
   且 `score_hidden=true`；`hidden` 下整个人像不展示。
3. **汇总画像**（`summary()`）：教师结构信息（职称、学历、年龄、教龄、部门）单独成块，
   供前端把「教师结构」放到页面下侧；能力维度均分与等级分布另成块。

## 评分口径（与前端 `teacher-portrait` 的雷达图轴对齐）

- **维度分** = Σ(指标分 × 维度内指标权重) / 100；某指标无数据时按**剩余权重重归一**，
  全部指标都没有数据时该维度不出分（`None`），避免"没数据也给分"。
- **综合分** = Σ(维度分 × 维度权重) / 100，缺维度时按剩余权重重归一。
- **取数只读**：所有自动指标都走 `education/metrics.py`（只取已发布/已截止数据）；
  教学质量综合分取**已发布**的评估记录。
"""

from __future__ import annotations

import logging
from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlmodel import select

from app.auth.scope_filters import ensure_org_access
from app.auth.schemas import AuthenticatedUser
from app.core.exceptions import AppException
from app.framework.datetime_local import format_display_datetime
from app.framework.db.models import utc_now
from app.framework.db.session import get_session_context
from app.framework.export.xlsx_builder import build_xlsx_bytes

from . import metrics as metric_source
from . import portrait_overview_repository
from . import portrait_repository as repository
from .models import (
    EduPortraitDimension,
    EduPortraitGrowth,
    EduPortraitMetric,
    EduPortraitSnapshot,
    EduTerm,
)
from .quality_service import level_of
from .schemas import (
    PortraitAggregatePayload,
    PortraitDimensionCreate,
    PortraitDimensionUpdate,
    PortraitGrowthCreate,
    PortraitGrowthUpdate,
    PortraitManualScore,
    PortraitMetricCreate,
    PortraitMetricUpdate,
    PortraitPublishPayload,
)

logger = logging.getLogger(__name__)

PERM_VIEW = "education:portrait:view"
PERM_MANAGE = "education:portrait:manage"
PERM_AGGREGATE = "education:portrait:aggregate"
PERM_SUMMARY = "education:portrait:summary"
PERM_EXPORT = "education:portrait:export"

W = Decimal

#: 缺分阈值：维度分低于该值时，重算会为该教师生成一条自动成长任务。
WATCH_SCORE = W("80")
#: 考核类字段（教师本人默认不可见）
SCORE_FIELDS = ("total_score", "level_code", "department_rank", "school_rank")

#: 维度种子：`org_id` 由租户初始化补。权重合计 100。
DEFAULT_DIMENSIONS: tuple[dict[str, Any], ...] = (
    {
        "dimension_key": "courseDesign",
        "dimension_name": "课程设计",
        "short_name": "课程设计",
        "dimension_group_code": "ability",
        "description": "教案撰写质量（60%）+ 课堂质量（40%），反映教学准备与设计能力。",
        "weight": W("25"),
        "color": "#2468a8",
        "sort_no": 10,
    },
    {
        "dimension_key": "classroomOrg",
        "dimension_name": "课堂组织",
        "short_name": "课堂组织",
        "dimension_group_code": "ability",
        "description": "课堂质量（50%）+ 授课满意度（50%），反映课堂实施与受学生认可程度。",
        "weight": W("25"),
        "color": "#4d8fd3",
        "sort_no": 20,
    },
    {
        "dimension_key": "studentGuide",
        "dimension_name": "学生指导",
        "short_name": "学生指导",
        "dimension_group_code": "ability",
        "description": "作业完成质量（60%）+ 就业贡献（40%，仅班主任适用，不适用时按剩余权重重归一）。",
        "weight": W("20"),
        "color": "#36a985",
        "sort_no": 30,
    },
    {
        "dimension_key": "research",
        "dimension_name": "教研创新",
        "short_name": "教研创新",
        "dimension_group_code": "ability",
        "description": "考试成绩质量（50%）+ 教案撰写质量（50%），反映教学成效与教研投入。",
        "weight": W("20"),
        "color": "#8a6adf",
        "sort_no": 40,
    },
    {
        "dimension_key": "digital",
        "dimension_name": "数字素养",
        "short_name": "数字素养",
        "dimension_group_code": "ability",
        "description": "取教学质量评估的已发布综合分（100%），体现多维数据下的整体表现。",
        "weight": W("10"),
        "color": "#e89a31",
        "sort_no": 50,
    },
)

#: 指标种子：`(dimension_key, metric_key, metric_name, source_code, weight, is_manual)`
DEFAULT_METRICS: tuple[dict[str, Any], ...] = (
    {"dimension_key": "courseDesign", "metric_key": "lessonPlan", "metric_name": "教案撰写质量", "source_code": "lesson_plan", "weight": W("60"), "sort_no": 10},
    {"dimension_key": "courseDesign", "metric_key": "classroom", "metric_name": "课堂质量", "source_code": "lesson_evaluation", "weight": W("40"), "sort_no": 20},
    {"dimension_key": "classroomOrg", "metric_key": "classroom", "metric_name": "课堂质量", "source_code": "lesson_evaluation", "weight": W("50"), "sort_no": 10},
    {"dimension_key": "classroomOrg", "metric_key": "satisfaction", "metric_name": "授课满意度", "source_code": "survey", "weight": W("50"), "sort_no": 20},
    {"dimension_key": "studentGuide", "metric_key": "homework", "metric_name": "作业完成质量", "source_code": "homework", "weight": W("60"), "sort_no": 10},
    {"dimension_key": "studentGuide", "metric_key": "employment", "metric_name": "就业贡献", "source_code": "employment", "weight": W("40"), "sort_no": 20},
    {"dimension_key": "research", "metric_key": "exam", "metric_name": "考试成绩质量", "source_code": "exam", "weight": W("50"), "sort_no": 10},
    {"dimension_key": "research", "metric_key": "lessonPlan", "metric_name": "教案撰写质量", "source_code": "lesson_plan", "weight": W("50"), "sort_no": 20},
    {"dimension_key": "digital", "metric_key": "teachingQuality", "metric_name": "教学质量综合分", "source_code": "quality", "weight": W("100"), "sort_no": 10},
)

EXPORT_HEADERS: dict[str, str] = {
    "teacher_no": "工号",
    "teacher_name": "姓名",
    "department_name": "部门",
    "subject_name": "任教学科",
    "period_label": "周期",
    "courseDesign": "课程设计",
    "classroomOrg": "课堂组织",
    "studentGuide": "学生指导",
    "research": "教研创新",
    "digital": "数字素养",
    "total_score": "画像综合分",
    "level_code": "等级",
    "department_rank": "部门排名",
    "school_rank": "全校排名",
    "completeness": "完整度(%)",
    "title_level": "职称",
    "highest_education": "学历",
    "teaching_age": "教龄(年)",
    "is_head_teacher": "是否班主任",
}

_TITLE_LABELS = {"senior": "正高级", "associate_senior": "副高级", "intermediate": "中级", "junior": "初级"}
_EDUCATION_LABELS = {"master": "硕士及以上", "bachelor": "本科", "college": "专科及其他"}


def _dec(value: Any) -> Decimal:
    if value is None or value == "":
        return W("0")
    return W(str(value))


def _score(value: Any) -> Decimal | None:
    if value is None or value == "":
        return None
    return _dec(value).quantize(W("0.1"))


def _normalized(scores: dict[str, Decimal | None], weights: dict[str, Decimal], keys: tuple[str, ...]) -> Decimal | None:
    """按**实际可用项**的权重重新归一；全部缺失返回 `None`。"""
    numerator = W("0")
    denominator = W("0")
    for key in keys:
        value = scores.get(key)
        if value is None:
            continue
        weight = _dec(weights.get(key))
        numerator += value * weight
        denominator += weight
    if denominator <= 0:
        return None
    return (numerator / denominator).quantize(W("0.1"))


def validate_weights(weights: dict[str, Decimal], keys: tuple[str, ...], *, label: str) -> dict[str, Decimal]:
    """校验一组权重：必须齐项、在 0～100 之间、合计 100。"""
    missing = [key for key in keys if key not in weights]
    if missing:
        raise AppException(f"{label}缺少权重：{'、'.join(missing)}")
    cleaned: dict[str, Decimal] = {}
    for key in keys:
        value = _dec(weights.get(key))
        if value < 0 or value > 100:
            raise AppException(f"{label}的权重必须在 0 到 100 之间：{key}")
        cleaned[key] = value
    total = sum(cleaned.values(), W("0"))
    if total != W("100"):
        raise AppException(f"{label}的权重合计必须为 100，当前为 {total}")
    return cleaned


def _teaching_age(hire_date: str | None, today: date) -> float | None:
    if not hire_date:
        return None
    try:
        started = date.fromisoformat(hire_date)
    except ValueError:
        return None
    return round((today - started).days / 365.25, 1)


def _age(birth_date: str | None, today: date) -> int | None:
    if not birth_date:
        return None
    try:
        born = date.fromisoformat(birth_date)
    except ValueError:
        return None
    return int((today - born).days / 365.25)


def _age_bucket(age: int | None) -> str:
    if age is None:
        return "未填写"
    if age <= 30:
        return "30岁及以下"
    if age <= 40:
        return "31—40岁"
    if age <= 50:
        return "41—50岁"
    return "51岁及以上"


class PortraitService:
    """教师画像的唯一业务入口。"""

    # ───────── 选项与配置 ─────────
    async def options(self, user: AuthenticatedUser) -> dict[str, Any]:
        async with get_session_context() as session:
            dimensions = await repository.dimensions(session)
            metrics = await repository.metrics(session)
            return {
                "dimensions": [self._dimension_view(row) for row in dimensions],
                "metrics": [self._metric_view(row) for row in metrics],
                "period_types": await self._dicts(session, "edu_quality_period_type"),
                "dimension_groups": await self._dicts(session, "edu_portrait_dimension_group"),
                "metric_sources": await self._dicts(session, "edu_portrait_metric_source"),
                "visibilities": await self._dicts(session, "edu_portrait_visibility"),
                "statuses": await self._dicts(session, "edu_portrait_status"),
                "growth_sources": await self._dicts(session, "edu_portrait_growth_source"),
                "growth_statuses": await self._dicts(session, "edu_portrait_growth_status"),
                "levels": await self._dicts(session, "edu_quality_level"),
                "title_levels": await self._dicts(session, "hr_title_level"),
                "education_levels": await self._dicts(session, "hr_education_level"),
                "departments": await self._departments(session),
                "periods": await repository.periods(session, user),
                "watch_score": float(WATCH_SCORE),
            }

    async def _departments(self, session) -> list[dict[str, Any]]:
        from . import quality_repository

        return await quality_repository.departments(session)

    @staticmethod
    async def _dicts(session, dict_code: str) -> list[dict[str, Any]]:
        from .duty_repository import dictionaries

        return await dictionaries(session, dict_code)

    @staticmethod
    def _dimension_view(row: EduPortraitDimension) -> dict[str, Any]:
        return {
            "id": str(row.id),
            "org_id": str(row.org_id),
            "dimension_key": row.dimension_key,
            "dimension_name": row.dimension_name,
            "short_name": row.short_name or row.dimension_name,
            "dimension_group_code": row.dimension_group_code,
            "description": row.description,
            "weight": float(row.weight),
            "color": row.color,
            "sort_no": row.sort_no,
            "is_active": row.is_active,
            "visible_to_teacher": row.visible_to_teacher,
        }

    @staticmethod
    def _metric_view(row: EduPortraitMetric) -> dict[str, Any]:
        return {
            "id": str(row.id),
            "org_id": str(row.org_id),
            "dimension_id": str(row.dimension_id),
            "metric_key": row.metric_key,
            "metric_name": row.metric_name,
            "source_code": row.source_code,
            "weight": float(row.weight),
            "is_manual": row.is_manual,
            "visible_to_teacher": row.visible_to_teacher,
            "description": row.description,
            "sort_no": row.sort_no,
            "is_active": row.is_active,
        }

    # ───────── 维度与指标维护 ─────────
    async def list_dimensions(self, user: AuthenticatedUser) -> dict[str, Any]:
        async with get_session_context() as session:
            return {"items": [self._dimension_view(row) for row in await repository.dimensions(session)]}

    async def save_dimension(
        self, user: AuthenticatedUser, payload: PortraitDimensionCreate | PortraitDimensionUpdate, dimension_id: UUID | None = None
    ) -> dict[str, Any]:
        if PERM_MANAGE not in user.permissions:
            raise AppException(f"缺少权限：{PERM_MANAGE}", status_code=403)
        async with get_session_context() as session:
            if dimension_id is None:
                model = PortraitDimensionCreate.model_validate(payload)
                org_ids = await repository.org_ids_of(user)
                org_id = UUID(str(model.org_id)) if model.org_id else (org_ids[0] if org_ids else None)
                if org_id is None:
                    raise AppException("当前账号没有可写入的组织", status_code=403)
                if await repository.dimension_of_key(session, model.dimension_key) is not None:
                    raise AppException(f"维度标识已存在：{model.dimension_key}", status_code=409)
                row = EduPortraitDimension(**model.model_dump(exclude={"org_id"}), org_id=org_id)
            else:
                row = await repository.dimension_of(session, dimension_id)
                if row is None:
                    raise AppException("画像维度不存在", status_code=404)
                update = PortraitDimensionUpdate.model_validate(payload)
                for field, value in update.model_dump(exclude_unset=True).items():
                    setattr(row, field, value)
            session.add(row)
            await session.commit()
            return self._dimension_view(row)

    async def delete_dimension(self, user: AuthenticatedUser, dimension_id: UUID) -> dict[str, Any]:
        if PERM_MANAGE not in user.permissions:
            raise AppException(f"缺少权限：{PERM_MANAGE}", status_code=403)
        async with get_session_context() as session:
            row = await repository.dimension_of(session, dimension_id)
            if row is None:
                raise AppException("画像维度不存在", status_code=404)
            children = await repository.metrics(session, dimension_id=dimension_id)
            if children:
                raise AppException("该维度下还有指标，请先删除或改挂指标", status_code=400)
            await self._soft_delete(session, row, user)
            await session.commit()
            return {"id": str(row.id), "deleted": True}

    async def save_metric(
        self, user: AuthenticatedUser, payload: PortraitMetricCreate | PortraitMetricUpdate, metric_id: UUID | None = None
    ) -> dict[str, Any]:
        if PERM_MANAGE not in user.permissions:
            raise AppException(f"缺少权限：{PERM_MANAGE}", status_code=403)
        async with get_session_context() as session:
            if metric_id is None:
                model = PortraitMetricCreate.model_validate(payload)
                org_ids = await repository.org_ids_of(user)
                org_id = UUID(str(model.org_id)) if model.org_id else (org_ids[0] if org_ids else None)
                if org_id is None:
                    raise AppException("当前账号没有可写入的组织", status_code=403)
                if await repository.dimension_of(session, model.dimension_id) is None:
                    raise AppException("所属维度不存在", status_code=404)
                if await repository.metric_of_key(session, model.dimension_id, model.metric_key) is not None:
                    raise AppException(
                        f"该维度下已有相同指标标识：{model.metric_key}（同一取数 key 可在不同维度各挂一行，但同一维度内不可重复）",
                        status_code=409,
                    )
                row = EduPortraitMetric(**model.model_dump(exclude={"org_id"}), org_id=org_id)
            else:
                row = await repository.metric_of(session, metric_id)
                if row is None:
                    raise AppException("画像指标不存在", status_code=404)
                update = PortraitMetricUpdate.model_validate(payload)
                for field, value in update.model_dump(exclude_unset=True).items():
                    setattr(row, field, value)
            session.add(row)
            await session.commit()
            return self._metric_view(row)

    async def delete_metric(self, user: AuthenticatedUser, metric_id: UUID) -> dict[str, Any]:
        if PERM_MANAGE not in user.permissions:
            raise AppException(f"缺少权限：{PERM_MANAGE}", status_code=403)
        async with get_session_context() as session:
            row = await repository.metric_of(session, metric_id)
            if row is None:
                raise AppException("画像指标不存在", status_code=404)
            await self._soft_delete(session, row, user)
            await session.commit()
            return {"id": str(row.id), "deleted": True}

    @staticmethod
    async def _soft_delete(session, row, user: AuthenticatedUser) -> None:
        row.deleted_at = utc_now()
        row.deleted_by = UUID(str(user.user_id)) if user.user_id else None
        session.add(row)
        await session.flush()

    # ───────── 教师清单 ─────────
    async def teachers(self, user: AuthenticatedUser, params: Any) -> dict[str, Any]:
        async with get_session_context() as session:
            rows = await repository.teachers(
                session,
                user,
                permission=PERM_SUMMARY if PERM_SUMMARY in user.permissions else PERM_VIEW,
                keyword=getattr(params, "keyword", "") or "",
                department_id=getattr(params, "department_id", None),
            )
            return {"items": rows, "total": len(rows)}

    # ───────── 画像计算 ─────────
    async def aggregate(self, user: AuthenticatedUser, payload: PortraitAggregatePayload) -> dict[str, Any]:
        if PERM_AGGREGATE not in user.permissions:
            raise AppException(f"缺少权限：{PERM_AGGREGATE}", status_code=403)
        if not isinstance(payload, PortraitAggregatePayload):
            payload = PortraitAggregatePayload.model_validate(payload or {})
        async with get_session_context() as session:
            dimensions = [row for row in await repository.dimensions(session, active_only=True)]
            if not dimensions:
                raise AppException("画像维度未配置，请先初始化或维护维度", status_code=400)
            metric_rows = await repository.metrics(session, active_only=True)
            period_type, period_label, start, end = await self._resolve_window(session, payload)
            teacher_ids = await self._resolve_teachers(session, user, payload)
            if not teacher_ids:
                raise AppException("没有可纳入画像的教师", status_code=400)

            profiles = await repository.teacher_profiles(session, teacher_ids)
            dept_map = await repository.departments_of_teachers(session, teacher_ids)
            dept_names = await repository.department_names(session, {value for value in dept_map.values() if value})
            structures = await repository.teacher_structures(session, teacher_ids)
            collected = await metric_source.collect(session, teacher_ids=teacher_ids, start=start, end=end)
            quality = await repository.published_quality_scores(session, teacher_ids)
            previous = {
                UUID(str(row.teacher_id)): row
                for row in await repository.snapshots_of_period(
                    session, period_type_code=period_type, period_label=period_label
                )
            }

            actor = UUID(str(user.user_id)) if user.user_id else None
            moment = utc_now()
            await repository.soft_delete_snapshots(session, list(previous.values()), actor, moment)

            metrics_by_dimension: dict[str, list[EduPortraitMetric]] = {}
            for row in metric_rows:
                metrics_by_dimension.setdefault(str(row.dimension_id), []).append(row)
            dimension_rows: list[tuple[EduPortraitDimension, list[EduPortraitMetric]]] = [
                (dimension, metrics_by_dimension.get(str(dimension.id), [])) for dimension in dimensions
            ]
            dimension_weights = {row.dimension_key: _dec(row.weight) for row in dimensions}

            snapshots: list[EduPortraitSnapshot] = []
            auto_growths: list[EduPortraitGrowth] = []
            for teacher_id in sorted(teacher_ids, key=str):
                profile = profiles.get(teacher_id)
                if profile is None:
                    continue
                row_set = collected.get(teacher_id, {})
                quality_row = quality.get(teacher_id)
                previous_row = previous.get(teacher_id)
                snapshot = self._build_snapshot(
                    org_id=UUID(str(profile["org_id"])),
                    teacher_id=teacher_id,
                    profile=profile,
                    department_id=dept_map.get(teacher_id),
                    department_name=dept_names.get(dept_map.get(teacher_id), "") if dept_map.get(teacher_id) else "",
                    structure=structures.get(teacher_id, {}),
                    dimension_rows=dimension_rows,
                    row_set=row_set,
                    quality_row=quality_row,
                    previous_row=previous_row,
                    period_type=period_type,
                    period_label=period_label,
                    start=start,
                    end=end,
                    visibility_code=payload.visibility_code or (previous_row.visibility_code if previous_row else "scoreless"),
                    moment=moment,
                    today=repository.today(),
                    remark=payload.remark or (previous_row.remark if previous_row else None),
                )
                snapshots.append(snapshot)

            self._apply_ranks(snapshots)
            for snapshot in snapshots:
                session.add(snapshot)
            await session.flush()
            for snapshot in snapshots:
                auto_growths.extend(self._auto_growths(snapshot, dimension_rows, dimension_weights))
            await self._rebuild_auto_growths(session, teacher_ids, auto_growths, actor)

            await session.commit()
            return {
                "period_type_code": period_type,
                "period_label": period_label,
                "snapshot_count": len(snapshots),
                "growth_count": len(auto_growths),
                "teachers": len(teacher_ids),
                "items": [repository.snapshot_view(row) for row in snapshots],
            }

    def _build_snapshot(
        self,
        *,
        org_id: UUID,
        teacher_id: UUID,
        profile: dict[str, Any],
        department_id: UUID | None,
        department_name: str,
        structure: dict[str, Any],
        dimension_rows: list[tuple[EduPortraitDimension, list[EduPortraitMetric]]],
        row_set: dict[str, Any],
        quality_row: dict[str, Any] | None,
        previous_row: EduPortraitSnapshot | None,
        period_type: str,
        period_label: str,
        start: date,
        end: date,
        visibility_code: str,
        moment: datetime,
        today: date,
        remark: str | None,
    ) -> EduPortraitSnapshot:
        metric_scores: dict[str, Any] = {}
        source_snapshots: dict[str, Any] = {}
        previous_metrics = (previous_row.metric_scores or {}) if previous_row is not None else {}
        previous_sources = (previous_row.source_snapshots or {}) if previous_row is not None else {}

        def _take(metric: EduPortraitMetric) -> Decimal | None:
            key = metric.metric_key
            if key in metric_scores:
                return _score(metric_scores[key])
            if metric.is_manual or key == "manual":
                value = _score(previous_metrics.get(key))
                metric_scores[key] = float(value) if value is not None else None
                if key in previous_sources:
                    source_snapshots[key] = previous_sources[key]
                return value
            if key == "teachingQuality":
                if quality_row is None:
                    metric_scores[key] = None
                    return None
                value = _score(quality_row.get("score"))
                metric_scores[key] = float(value) if value is not None else None
                source_snapshots[key] = quality_row.get("snapshot") or {}
                return value
            source = row_set.get(key)
            if source is None or source.score is None:
                metric_scores[key] = None
                return None
            value = _score(source.score)
            metric_scores[key] = float(value) if value is not None else None
            source_snapshots[key] = source.as_snapshot(source=metric.source_code)
            return value

        dimension_scores: dict[str, Any] = {}
        dimension_raw: dict[str, Decimal | None] = {}
        for dimension, metrics in dimension_rows:
            keys = tuple(row.metric_key for row in metrics)
            weights = {row.metric_key: _dec(row.weight) for row in metrics}
            values = {key: _take(next(row for row in metrics if row.metric_key == key)) for key in keys}
            computed = _normalized(values, weights, keys) if keys else None
            dimension_raw[dimension.dimension_key] = computed
            dimension_scores[dimension.dimension_key] = float(computed) if computed is not None else None

        dimension_keys = tuple(row.dimension_key for row, _metrics in dimension_rows)
        total = _normalized(dimension_raw, {key: _dec(value) for key, value in self._dimension_weight_map(dimension_rows).items()}, dimension_keys)
        available = [value for value in dimension_raw.values() if value is not None]
        total_metrics = sum(1 for value in metric_scores.values() if value is not None)
        completeness = int(round(total_metrics * 100 / len(metric_scores))) if metric_scores else 0
        highlights, risks = self._highlights(dimension_rows, dimension_raw)

        structure_payload = dict(structure)
        structure_payload["teaching_age"] = _teaching_age(structure.get("hire_date"), today)
        structure_payload["age"] = _age(structure.get("birth_date"), today)

        return EduPortraitSnapshot(
            org_id=org_id,
            teacher_id=teacher_id,
            teacher_no_snapshot=profile["teacher_no"],
            teacher_name_snapshot=profile["full_name"],
            department_id=department_id,
            department_name_snapshot=department_name,
            subject_name=structure.get("subject_name"),
            period_type_code=period_type,
            period_label=period_label,
            period_start=start,
            period_end=end,
            structure=structure_payload,
            dimension_scores=dimension_scores,
            metric_scores=metric_scores,
            source_snapshots=source_snapshots,
            total_score=total,
            level_code=level_of(total),
            highlights=highlights,
            risks=risks,
            suggestions=self._suggestions(dimension_rows, dimension_raw, structure_payload),
            completeness=completeness,
            visibility_code=visibility_code,
            status_code=previous_row.status_code if previous_row is not None and previous_row.status_code in ("published", "archived") else "draft",
            computed_at=moment,
            published_at=previous_row.published_at if previous_row is not None else None,
            published_by=previous_row.published_by if previous_row is not None else None,
            remark=remark,
        )

    @staticmethod
    def _dimension_weight_map(
        dimension_rows: list[tuple[EduPortraitDimension, list[EduPortraitMetric]]]
    ) -> dict[str, Decimal]:
        return {row.dimension_key: _dec(row.weight) for row, _metrics in dimension_rows}

    @staticmethod
    def _highlights(
        dimension_rows: list[tuple[EduPortraitDimension, list[EduPortraitMetric]]],
        dimension_raw: dict[str, Decimal | None],
    ) -> tuple[list[Any], list[Any]]:
        names = {row.dimension_key: row.dimension_name for row, _metrics in dimension_rows}
        scored = [(key, value) for key, value in dimension_raw.items() if value is not None]
        if not scored:
            return [], [{"key": key, "name": names.get(key, key), "reason": "该维度本期没有可用数据"} for key in dimension_raw]
        scored.sort(key=lambda item: item[1], reverse=True)
        highlights = [
            {"key": key, "name": names.get(key, key), "score": float(value)}
            for key, value in scored[:2]
            if value >= W("85")
        ]
        risks = [
            {"key": key, "name": names.get(key, key), "score": float(value), "reason": "得分低于关注线"}
            for key, value in scored
            if value < WATCH_SCORE
        ]
        missing = [
            {"key": key, "name": names.get(key, key), "reason": "该维度本期没有可用数据"}
            for key, value in dimension_raw.items()
            if value is None
        ]
        return highlights, risks + missing

    @staticmethod
    def _suggestions(
        dimension_rows: list[tuple[EduPortraitDimension, list[EduPortraitMetric]]],
        dimension_raw: dict[str, Decimal | None],
        structure: dict[str, Any],
    ) -> list[Any]:
        names = {row.dimension_key: row.dimension_name for row, _metrics in dimension_rows}
        suggestions: list[Any] = []
        for key, value in dimension_raw.items():
            if value is None:
                suggestions.append(f"「{names.get(key, key)}」本期数据缺失，请核对听评课 / 教案 / 成绩 / 作业等来源是否已发布。")
            elif value < WATCH_SCORE:
                suggestions.append(f"「{names.get(key, key)}」得分 {float(value)}，低于关注线 {float(WATCH_SCORE)}，建议安排针对性的教研与听课指导。")
        if not structure.get("is_head_teacher"):
            suggestions.append("非班主任岗位，就业贡献指标不适用，绩效类数据按其余指标权重折算。")
        if not structure.get("title_level_code"):
            suggestions.append("职称信息未登记，建议补齐员工档案中的职称等级，便于结构统计与画像口径统一。")
        return suggestions

    @staticmethod
    def _apply_ranks(snapshots: list[EduPortraitSnapshot]) -> None:
        ranked = [row for row in snapshots if row.total_score is not None]
        for index, row in enumerate(sorted(ranked, key=lambda item: item.total_score, reverse=True), start=1):
            row.school_rank = index
        by_department: dict[str, list[EduPortraitSnapshot]] = {}
        for row in ranked:
            by_department.setdefault(str(row.department_id) if row.department_id else "", []).append(row)
        for rows in by_department.values():
            for index, row in enumerate(sorted(rows, key=lambda item: item.total_score, reverse=True), start=1):
                row.department_rank = index

    @staticmethod
    def _auto_growths(
        snapshot: EduPortraitSnapshot,
        dimension_rows: list[tuple[EduPortraitDimension, list[EduPortraitMetric]]],
        dimension_weights: dict[str, Decimal],
    ) -> list[EduPortraitGrowth]:
        """维度分低于关注线或数据缺失时，生成自动成长任务（重算会被整体重建）。"""
        names = {row.dimension_key: row.dimension_name for row, _metrics in dimension_rows}
        scores = snapshot.dimension_scores or {}
        tasks: list[EduPortraitGrowth] = []
        for key, value in scores.items():
            if value is None:
                tasks.append(
                    EduPortraitGrowth(
                        org_id=snapshot.org_id,
                        snapshot_id=snapshot.id,
                        teacher_id=snapshot.teacher_id,
                        dimension_key=key,
                        title=f"补齐「{names.get(key, key)}」数据",
                        content="本期该维度没有可用数据。请确认听评课、教案、成绩、作业等来源是否已在周期内发布，必要时由教务补录。",
                        source_code="auto",
                        status_code="pending",
                        progress=0,
                    )
                )
            elif _dec(value) < WATCH_SCORE:
                tasks.append(
                    EduPortraitGrowth(
                        org_id=snapshot.org_id,
                        snapshot_id=snapshot.id,
                        teacher_id=snapshot.teacher_id,
                        dimension_key=key,
                        title=f"提升「{names.get(key, key)}」",
                        content=f"本期得分 {value}，低于关注线 {float(WATCH_SCORE)}。建议参加对应教研活动、完成一次公开课并归档材料。",
                        source_code="auto",
                        status_code="pending",
                        progress=0,
                    )
                )
        return tasks

    @staticmethod
    async def _rebuild_auto_growths(
        session, teacher_ids: set[UUID], rows: list[EduPortraitGrowth], actor: UUID | None
    ) -> None:
        existing = await repository.growths_of_teachers(session, teacher_ids, source_code="auto")
        moment = utc_now()
        for row in existing:
            row.deleted_at = moment
            row.deleted_by = actor
            session.add(row)
        if existing:
            await session.flush()
        for row in rows:
            session.add(row)
        if rows:
            await session.flush()

    async def _resolve_window(
        self, session, payload: PortraitAggregatePayload
    ) -> tuple[str, str, date, date]:
        """周期窗口：入参优先 → 当前学期 → 兜底为当前学年。"""
        if payload.period_type_code and payload.period_label and payload.period_start and payload.period_end:
            return payload.period_type_code, payload.period_label, payload.period_start, payload.period_end
        term = (
            await session.exec(select(EduTerm).where(EduTerm.is_current.is_(True), EduTerm.deleted_at.is_(None)))
        ).first()
        if term is not None:
            from app.modules.education.models import EduAcademicYear

            year = (
                await session.exec(select(EduAcademicYear).where(EduAcademicYear.id == term.academic_year_id))
            ).first()
            label = payload.period_label or (f"{year.academic_year_no} 学年{term.term_name}" if year else term.term_name)
            return (
                payload.period_type_code or "semester",
                label,
                payload.period_start or term.start_date,
                payload.period_end or term.end_date,
            )
        today = repository.today()
        return (
            payload.period_type_code or "academic_year",
            payload.period_label or f"{today.year} 学年",
            payload.period_start or date(today.year, 1, 1),
            payload.period_end or date(today.year, 12, 31),
        )

    async def _resolve_teachers(
        self, session, user: AuthenticatedUser, payload: PortraitAggregatePayload
    ) -> set[UUID]:
        permission = PERM_SUMMARY if PERM_SUMMARY in user.permissions else PERM_VIEW
        if payload.teacher_ids:
            ids = [UUID(str(item)) for item in payload.teacher_ids]
            rows = await repository.teachers(session, user, permission=permission, ids=ids)
        else:
            rows = await repository.teachers(
                session, user, permission=permission, department_id=payload.department_id
            )
        return {UUID(str(row["id"])) for row in rows}

    # ───────── 查询 ─────────
    async def list_snapshots(self, user: AuthenticatedUser, params: Any) -> dict[str, Any]:
        async with get_session_context() as session:
            payload = await repository.list_snapshots(session, user, params)
        if PERM_SUMMARY in user.permissions:
            return payload
        teacher_ids = set(await self._self_teacher_ids(user))
        payload["items"] = [
            self._redact(item)
            for item in payload["items"]
            if UUID(str(item["teacher_id"])) in teacher_ids
        ]
        payload["total"] = len(payload["items"])
        return payload

    async def snapshot_detail(self, user: AuthenticatedUser, snapshot_id: UUID) -> dict[str, Any]:
        async with get_session_context() as session:
            row = await repository.snapshot_of(session, user, snapshot_id)
            if row is None:
                raise AppException("画像快照不存在", status_code=404)
            payload = repository.snapshot_view(row)
        if PERM_SUMMARY in user.permissions:
            return payload
        teacher_ids = set(await self._self_teacher_ids(user))
        if UUID(str(payload["teacher_id"])) not in teacher_ids:
            raise AppException("只能查看本人的教师画像", status_code=403)
        return self._redact(payload)

    async def me(self, user: AuthenticatedUser, params: Any) -> dict[str, Any]:
        """教师本人画像：**不依赖数据范围**，只按登录人的教师身份取。"""
        async with get_session_context() as session:
            teacher = await repository.teacher_of_user(session, user.user_id)
            if teacher is None:
                return {"visible": False, "reason": "当前账号未绑定教师身份", "teacher": None, "snapshot": None, "growths": []}
            teacher_id = teacher.id
            period_type = getattr(params, "period_type_code", None) or "semester"
            period_label = getattr(params, "period_label", None)
            if period_label:
                row = await repository.snapshot_of_teacher(
                    session,
                    teacher_id=teacher_id,
                    period_type_code=period_type,
                    period_label=period_label,
                    published_only=False,
                )
            else:
                row = await repository.latest_snapshot_of_teacher(session, teacher_id)
            profile = (await repository.teacher_profiles(session, {teacher_id})).get(teacher_id) or {}
            growths = await repository.personal_growths(session, teacher_id, teacher.org_id)
            visible_growths = []
            for item in growths:
                task = repository.growth_view(item)
                if item.source_code == "auto":
                    task["content"] = "请根据任务主题补充教学材料或安排改进实践。"
                task["remark"] = None
                visible_growths.append(task)
            snapshot = self._redact(repository.snapshot_view(row), visibility=row.visibility_code) if (
                row is not None and row.visibility_code != "hidden"
            ) else None
            return {
                "visible": row is None or snapshot is not None,
                "reason": "",
                "teacher": {"id": str(teacher_id), "teacher_no": profile.get("teacher_no"), "full_name": profile.get("full_name")},
                "snapshot": snapshot,
                "growths": visible_growths,
            }

    @staticmethod
    def _redact(payload: dict[str, Any], visibility: str | None = None) -> dict[str, Any]:
        """按 `visibility_code` 抹掉考核打分（需求 2：教师看不到考核打分）。"""
        code = visibility or payload.get("visibility_code") or "scoreless"
        if code == "full":
            payload["score_hidden"] = False
            return payload
        for field in SCORE_FIELDS:
            payload[field] = None
        payload["score_hidden"] = True
        return payload

    async def _self_teacher_ids(self, user: AuthenticatedUser) -> list[UUID]:
        async with get_session_context() as session:
            return await repository.teacher_ids_of_user(session, user.user_id)

    # ───────── 汇总画像 ─────────
    async def summary(self, user: AuthenticatedUser, params: Any) -> dict[str, Any]:
        if PERM_SUMMARY not in user.permissions:
            raise AppException(f"缺少权限：{PERM_SUMMARY}", status_code=403)
        async with get_session_context() as session:
            rows = await repository.teachers(
                session, user, permission=PERM_SUMMARY, department_id=getattr(params, "department_id", None)
            )
            teacher_ids = {UUID(str(row["id"])) for row in rows}
            structures = await repository.teacher_structures(session, teacher_ids)
            period_type = getattr(params, "period_type_code", None)
            period_label = getattr(params, "period_label", None)
            if not (period_type and period_label):
                periods = await repository.periods(session, user)
                if periods:
                    period_type, period_label = periods[0]["period_type_code"], periods[0]["period_label"]
            snapshots: list[EduPortraitSnapshot] = []
            if period_type and period_label:
                snapshots = await repository.snapshots_of_period(
                    session,
                    period_type_code=period_type,
                    period_label=period_label,
                    teacher_ids=teacher_ids,
                )
            dimensions = await repository.dimensions(session, active_only=True)
            names = {UUID(str(row["id"])): row for row in rows}
            today = repository.today()

            structure = self._structure_stats(rows, structures, today)
            dimension_averages = self._dimension_averages(dimensions, snapshots)
            levels = self._level_distribution(snapshots)
            ranked = [row for row in snapshots if row.total_score is not None]
            ranked.sort(key=lambda item: item.total_score, reverse=True)
            top = [
                {
                    "teacher_id": str(row.teacher_id),
                    "teacher_no": row.teacher_no_snapshot,
                    "teacher_name": row.teacher_name_snapshot,
                    "department_name": row.department_name_snapshot,
                    "total_score": float(row.total_score),
                    "level_code": row.level_code,
                }
                for row in ranked[:5]
            ]
            watch = [
                {
                    "teacher_id": str(row.teacher_id),
                    "teacher_no": row.teacher_no_snapshot,
                    "teacher_name": row.teacher_name_snapshot,
                    "department_name": row.department_name_snapshot,
                    "total_score": float(row.total_score) if row.total_score is not None else None,
                    "level_code": row.level_code,
                    "risks": row.risks or [],
                }
                for row in sorted(ranked, key=lambda item: item.total_score)[:5]
            ]
            pending_growth = len(
                [row for row in await repository.growths_of_teachers(session, teacher_ids) if row.status_code in ("pending", "doing")]
            )
            return {
                "period_type_code": period_type,
                "period_label": period_label,
                "teacher_count": len(rows),
                "snapshot_count": len(snapshots),
                "pending_growth_count": pending_growth,
                "uncovered_teachers": [
                    {"teacher_id": str(row["id"]), "teacher_name": row["full_name"], "teacher_no": row["teacher_no"]}
                    for row in rows
                    if UUID(str(row["id"])) not in {UUID(str(item.teacher_id)) for item in snapshots}
                ][:20],
                "structure": structure,
                "dimension_averages": dimension_averages,
                "level_distribution": levels,
                "top_teachers": top,
                "watch_teachers": watch,
                "teacher_ids_in_scope": [str(key) for key in sorted(names, key=str)],
            }

    @staticmethod
    def _structure_stats(
        rows: list[dict[str, Any]], structures: dict[UUID, dict[str, Any]], today: date
    ) -> dict[str, Any]:
        def _bucket(counter: dict[str, int], key: str | None) -> None:
            counter[key or "未填写"] = counter.get(key or "未填写", 0) + 1

        titles: dict[str, int] = {}
        educations: dict[str, int] = {}
        departments: dict[str, int] = {}
        ages: dict[str, int] = {}
        teacher_types: dict[str, int] = {}
        ages_value: list[int] = []
        teaching_ages: list[float] = []
        head_teachers = 0
        for row in rows:
            payload = structures.get(UUID(str(row["id"])), {})
            _bucket(titles, payload.get("title_level_code"))
            _bucket(educations, payload.get("highest_education_code"))
            _bucket(departments, payload.get("department_name") or row.get("department_name") or "未分配部门")
            _bucket(teacher_types, payload.get("teacher_type_code"))
            age = _age(payload.get("birth_date"), today)
            _bucket(ages, _age_bucket(age))
            if age is not None:
                ages_value.append(age)
            teaching_age = _teaching_age(payload.get("hire_date"), today)
            if teaching_age is not None:
                teaching_ages.append(teaching_age)
            if payload.get("is_head_teacher"):
                head_teachers += 1
        return {
            "total": len(rows),
            "head_teacher_count": head_teachers,
            "average_age": round(sum(ages_value) / len(ages_value), 1) if ages_value else None,
            "average_teaching_age": round(sum(teaching_ages) / len(teaching_ages), 1) if teaching_ages else None,
            "title_distribution": [
                {"code": key, "label": _TITLE_LABELS.get(key, key), "value": value} for key, value in sorted(titles.items(), key=lambda item: -item[1])
            ],
            "education_distribution": [
                {"code": key, "label": _EDUCATION_LABELS.get(key, key), "value": value} for key, value in sorted(educations.items(), key=lambda item: -item[1])
            ],
            "department_distribution": [
                {"code": key, "label": key, "value": value} for key, value in sorted(departments.items(), key=lambda item: -item[1])
            ],
            "age_distribution": [{"code": key, "label": key, "value": value} for key, value in ages.items()],
            "teacher_type_distribution": [
                {"code": key, "label": key, "value": value} for key, value in sorted(teacher_types.items(), key=lambda item: -item[1])
            ],
        }

    @staticmethod
    def _dimension_averages(dimensions: list[EduPortraitDimension], snapshots: list[EduPortraitSnapshot]) -> list[dict[str, Any]]:
        result: list[dict[str, Any]] = []
        for dimension in dimensions:
            values = [
                float((row.dimension_scores or {})[dimension.dimension_key])
                for row in snapshots
                if (row.dimension_scores or {}).get(dimension.dimension_key) is not None
            ]
            result.append(
                {
                    "key": dimension.dimension_key,
                    "name": dimension.dimension_name,
                    "short_name": dimension.short_name or dimension.dimension_name,
                    "weight": float(dimension.weight),
                    "color": dimension.color,
                    "average": round(sum(values) / len(values), 1) if values else None,
                    "sample_size": len(values),
                }
            )
        return result

    @staticmethod
    def _level_distribution(snapshots: list[EduPortraitSnapshot]) -> list[dict[str, Any]]:
        counter: dict[str, int] = {}
        for row in snapshots:
            key = row.level_code or "未出分"
            counter[key] = counter.get(key, 0) + 1
        return [{"code": key, "label": key, "value": value} for key, value in sorted(counter.items())]

    # ───────── 人工补录 ─────────
    async def save_manual(self, user: AuthenticatedUser, payload: PortraitManualScore) -> dict[str, Any]:
        if PERM_AGGREGATE not in user.permissions:
            raise AppException(f"缺少权限：{PERM_AGGREGATE}", status_code=403)
        if not isinstance(payload, PortraitManualScore):
            payload = PortraitManualScore.model_validate(payload)
        async with get_session_context() as session:
            teacher_id = UUID(str(payload.teacher_id))
            period_type = payload.period_type_code or "semester"
            period_label = payload.period_label
            if not period_label:
                periods = await repository.periods(session, user)
                period_label = periods[0]["period_label"] if periods else None
            row = (
                await repository.snapshot_of_teacher(
                    session, teacher_id=teacher_id, period_type_code=period_type, period_label=period_label or ""
                )
                if period_label
                else None
            )
            if row is None:
                raise AppException("该教师本周期还没有画像快照，请先计算画像", status_code=404)
            scores = dict(row.metric_scores or {})
            scores[payload.metric_key] = float(_dec(payload.score))
            row.metric_scores = scores
            dimension_rows = await self._dimension_rows(session)
            dimension_scores, total, highlights, risks = self._recompute_from_metrics(
                row.metric_scores or {}, dimension_rows
            )
            row.dimension_scores = dimension_scores
            row.total_score = total
            row.level_code = level_of(total)
            row.highlights = highlights
            row.risks = risks
            row.computed_at = utc_now()
            row.remark = payload.remark or row.remark
            session.add(row)
            await self._rerank(session, row)
            await session.commit()
            return repository.snapshot_view(row)

    async def _dimension_rows(self, session) -> list[tuple[EduPortraitDimension, list[EduPortraitMetric]]]:
        dimensions = await repository.dimensions(session, active_only=True)
        metrics = await repository.metrics(session, active_only=True)
        grouped: dict[str, list[EduPortraitMetric]] = {}
        for row in metrics:
            grouped.setdefault(str(row.dimension_id), []).append(row)
        return [(row, grouped.get(str(row.id), [])) for row in dimensions]

    @staticmethod
    def _recompute_from_metrics(
        metric_scores: dict[str, Any],
        dimension_rows: list[tuple[EduPortraitDimension, list[EduPortraitMetric]]],
    ) -> tuple[dict[str, Any], Decimal | None, list[Any], list[Any]]:
        """人工补录后按当前指标分重算维度分与综合分（不重新取数）。"""
        dimension_raw: dict[str, Decimal | None] = {}
        dimension_scores: dict[str, Any] = {}
        for dimension, metrics in dimension_rows:
            keys = tuple(row.metric_key for row in metrics)
            weights = {row.metric_key: _dec(row.weight) for row in metrics}
            values = {key: _score(metric_scores.get(key)) for key in keys}
            computed = _normalized(values, weights, keys) if keys else None
            dimension_raw[dimension.dimension_key] = computed
            dimension_scores[dimension.dimension_key] = float(computed) if computed is not None else None
        weights = {row.dimension_key: _dec(row.weight) for row, _metrics in dimension_rows}
        total = _normalized(dimension_raw, weights, tuple(dimension_raw))
        highlights, risks = PortraitService._highlights(dimension_rows, dimension_raw)
        return dimension_scores, total, highlights, risks

    @staticmethod
    async def _rerank(session, row: EduPortraitSnapshot) -> None:
        rows = await repository.snapshots_of_period(
            session, period_type_code=row.period_type_code, period_label=row.period_label
        )
        ranked = [item for item in rows if item.total_score is not None]
        for index, item in enumerate(sorted(ranked, key=lambda value: value.total_score, reverse=True), start=1):
            item.school_rank = index
            session.add(item)
        peers = [item for item in ranked if item.department_id == row.department_id]
        for index, item in enumerate(sorted(peers, key=lambda value: value.total_score, reverse=True), start=1):
            item.department_rank = index
            session.add(item)

    # ───────── 发布 / 归档 ─────────
    async def publish(self, user: AuthenticatedUser, payload: PortraitPublishPayload) -> dict[str, Any]:
        if PERM_AGGREGATE not in user.permissions:
            raise AppException(f"缺少权限：{PERM_AGGREGATE}", status_code=403)
        if not isinstance(payload, PortraitPublishPayload):
            payload = PortraitPublishPayload.model_validate(payload or {})
        async with get_session_context() as session:
            rows = await self._publish_targets(session, user, payload)
            if not rows:
                raise AppException("没有可发布的画像快照", status_code=400)
            incomplete = [
                row
                for row in rows
                if row.completeness < 100 and (payload.visibility_code or row.visibility_code) == "full"
            ]
            if incomplete:
                names = "、".join(row.teacher_name_snapshot for row in incomplete[:5])
                raise AppException(
                    f"有 {len(incomplete)} 位教师的画像数据不完整（{names} 等），无法以「完整画像（含考核打分）」发布，"
                    "请先补齐数据或改为「不含考核打分」再发布",
                    status_code=400,
                )
            moment = utc_now()
            actor = UUID(str(user.user_id)) if user.user_id else None
            for row in rows:
                row.status_code = "published"
                row.published_at = moment
                row.published_by = actor
                if payload.visibility_code:
                    row.visibility_code = payload.visibility_code
                session.add(row)
            await session.commit()
            return {"published": len(rows), "snapshot_ids": [str(row.id) for row in rows]}

    async def _publish_targets(self, session, user: AuthenticatedUser, payload: PortraitPublishPayload) -> list[EduPortraitSnapshot]:
        if payload.snapshot_ids:
            ids = {UUID(str(item)) for item in payload.snapshot_ids}
            rows = []
            for snapshot_id in ids:
                row = await repository.snapshot_of(session, user, snapshot_id)
                if row is not None:
                    rows.append(row)
            return rows
        period_type = payload.period_type_code
        period_label = payload.period_label
        if not (period_type and period_label):
            periods = await repository.periods(session, user)
            if not periods:
                return []
            period_type, period_label = periods[0]["period_type_code"], periods[0]["period_label"]
        return [
            row
            for row in await repository.snapshots_of_period(
                session, period_type_code=period_type, period_label=period_label
            )
            if row.status_code == "draft"
        ]

    async def archive(self, user: AuthenticatedUser, payload: PortraitPublishPayload) -> dict[str, Any]:
        if PERM_AGGREGATE not in user.permissions:
            raise AppException(f"缺少权限：{PERM_AGGREGATE}", status_code=403)
        if not isinstance(payload, PortraitPublishPayload):
            payload = PortraitPublishPayload.model_validate(payload or {})
        async with get_session_context() as session:
            rows = await self._publish_targets(session, user, payload)
            rows = [row for row in rows if row.status_code == "published"] or rows
            for row in rows:
                row.status_code = "archived"
                session.add(row)
            await session.commit()
            return {"archived": len(rows), "snapshot_ids": [str(row.id) for row in rows]}

    # ───────── 成长任务 ─────────
    async def list_growths(self, user: AuthenticatedUser, params: Any) -> dict[str, Any]:
        async with get_session_context() as session:
            org_id = None
            if params.teacher_id and PERM_SUMMARY in user.permissions:
                teacher = await portrait_overview_repository.teacher_for_user(
                    session, user, params.teacher_id, permission=PERM_SUMMARY,
                )
                if teacher is None:
                    raise AppException("教师不存在或不在可查看范围内", status_code=404)
                org_id = ensure_org_access(user, teacher.org_id, PERM_SUMMARY)
            return await repository.list_growths(session, user, params, org_id=org_id)

    async def create_growth(self, user: AuthenticatedUser, payload: PortraitGrowthCreate) -> dict[str, Any]:
        permission = next((key for key in (PERM_AGGREGATE, PERM_MANAGE) if key in user.permissions), None)
        if permission is None:
            raise AppException(f"缺少权限：{PERM_MANAGE}", status_code=403)
        model = PortraitGrowthCreate.model_validate(payload)
        async with get_session_context() as session:
            teacher = await portrait_overview_repository.teacher_for_user(session, user, model.teacher_id, permission=permission)
            if teacher is None:
                raise AppException("教师不存在或不在可维护范围内", status_code=404)
            org_id = ensure_org_access(user, teacher.org_id, permission)
            if model.org_id is not None and model.org_id != org_id:
                raise AppException("成长任务所属组织须与教师所属组织一致", status_code=422)
            if model.snapshot_id and not await repository.growth_snapshot_matches(session, model.snapshot_id, teacher.id, org_id):
                raise AppException("关联画像须属于该教师", status_code=422)
            row = EduPortraitGrowth(
                **model.model_dump(exclude={"org_id"}), org_id=org_id, created_by=user.user_id, updated_by=user.user_id,
            )
            session.add(row)
            await session.commit()
            names = await repository.teacher_profiles(session, {UUID(str(row.teacher_id))})
            return repository.growth_view(row, (names.get(UUID(str(row.teacher_id))) or {}).get("full_name"))

    async def update_growth(self, user: AuthenticatedUser, growth_id: UUID, payload: PortraitGrowthUpdate) -> dict[str, Any]:
        if PERM_MANAGE not in user.permissions and PERM_AGGREGATE not in user.permissions:
            raise AppException(f"缺少权限：{PERM_MANAGE}", status_code=403)
        if not isinstance(payload, PortraitGrowthUpdate):
            payload = PortraitGrowthUpdate.model_validate(payload)
        async with get_session_context() as session:
            row = await repository.growth_of(session, user, growth_id)
            if row is None:
                raise AppException("成长任务不存在", status_code=404)
            for field, value in payload.model_dump(exclude_unset=True).items():
                setattr(row, field, value)
            if row.status_code == "done" and row.completed_at is None:
                row.completed_at = utc_now()
            session.add(row)
            await session.commit()
            names = await repository.teacher_profiles(session, {UUID(str(row.teacher_id))})
            return repository.growth_view(row, (names.get(UUID(str(row.teacher_id))) or {}).get("full_name"))

    # ───────── 导出 ─────────
    async def export(self, user: AuthenticatedUser, query: Any) -> tuple[str, bytes]:
        if PERM_EXPORT not in user.permissions:
            raise AppException(f"缺少权限：{PERM_EXPORT}", status_code=403)
        async with get_session_context() as session:
            params = PortraitPublishPayload(
                period_type_code=getattr(query, "period_type_code", None),
                period_label=getattr(query, "period_label", None),
            )
            rows = await self._publish_targets(session, user, params)
            if not rows and getattr(query, "department_id", None) is None:
                rows = []
                periods = await repository.periods(session, user)
                if periods:
                    rows = await repository.snapshots_of_period(
                        session,
                        period_type_code=periods[0]["period_type_code"],
                        period_label=periods[0]["period_label"],
                    )
            if getattr(query, "department_id", None):
                target = str(UUID(str(query.department_id)))
                rows = [row for row in rows if str(row.department_id) == target]
            export_rows = []
            for row in rows:
                structure = row.structure or {}
                payload = {
                    "teacher_no": row.teacher_no_snapshot,
                    "teacher_name": row.teacher_name_snapshot,
                    "department_name": row.department_name_snapshot,
                    "subject_name": row.subject_name,
                    "period_label": row.period_label,
                    "total_score": float(row.total_score) if row.total_score is not None else None,
                    "level_code": row.level_code,
                    "department_rank": row.department_rank,
                    "school_rank": row.school_rank,
                    "completeness": row.completeness,
                    "title_level": structure.get("title_level_code"),
                    "highest_education": structure.get("highest_education_code"),
                    "teaching_age": structure.get("teaching_age"),
                    "is_head_teacher": "是" if structure.get("is_head_teacher") else "否",
                }
                payload.update(row.dimension_scores or {})
                export_rows.append(payload)
            filename = f"教师画像_{query.period_label or '本期'}.xlsx"
            content = build_xlsx_bytes(export_rows, sheet_title="教师画像", header_lookup=EXPORT_HEADERS)
            return filename, content


service = PortraitService()

__all__ = ["PortraitService", "service", "DEFAULT_DIMENSIONS", "DEFAULT_METRICS", "validate_weights", "WATCH_SCORE"]
