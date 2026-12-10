"""教学质量评估（需求 16 / P2-1）的唯一业务入口：任务、聚合、人工补录、发布、看板与导出。

## 分层

- 跨模块取数 → `metrics.py`（只读，Q-3 指标取数层）；
- SQL / ORM → `quality_repository.py`；
- 加权、等级、排名、告警与建议 → 本模块。

## 口径（与前端 `teaching-quality` 保持一致）

1. **六项教学质量指标**：`classroom`、`collaboration`、`homework`、`exam`、`lessonPlan`、`satisfaction`。
   其中 `collaboration` 是人工指标，聚合时留空，由教务在「待发布」阶段补录。
2. **教学质量综合分 = Σ(指标分 × 任务权重) / 100**；只要有一项缺失就**不出分**（`None`），
   完整度 < 100% 的任务不能发布。这样避免"数据不全也能出等级"。
3. **绩效辅助分**：`teachingQuality`（上一步的综合分）、`attendance`（坐班）、`employment`（就业）。
   就业指标不适用的教师（非班主任）按其**余下权重重新归一**，不拉低总分。
4. **等级**：A ≥ 90、B ≥ 80、C ≥ 70、D ≥ 60，其余 E。
5. **重聚合保守**：重聚合会**保留已补录的人工评分**（不会因为重算把教务填过的项清空），
   但会覆盖所有自动指标的分数与快照。
"""

from __future__ import annotations

import logging
from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlmodel import select

from app.auth.schemas import AuthenticatedUser
from app.auth.scope_filters import ensure_org_access
from app.core.exceptions import AppException
from app.framework.datetime_local import LOCAL_TIMEZONE, format_display_datetime
from app.framework.db.models import utc_now
from app.framework.db.session import get_session_context
from app.framework.export.xlsx_builder import build_xlsx_bytes

from . import metrics as metric_source
from . import quality_repository as repository
from .models import EduQualityMetric, EduQualityRecord, EduQualityTask, EduTerm
from .schemas import (
    QualityAggregatePayload,
    QualityExportQuery,
    QualityManualScorePayload,
    QualityMetricUpdate,
    QualityTaskCreate,
    QualityTaskUpdate,
)

logger = logging.getLogger(__name__)

PERM_VIEW = "education:quality:view"
PERM_MANAGE = "education:quality:manage"
PERM_AGGREGATE = "education:quality:aggregate"
PERM_PUBLISH = "education:quality:publish"
PERM_EXPORT = "education:quality:export"

QUALITY_KEYS: tuple[str, ...] = ("classroom", "collaboration", "homework", "exam", "lessonPlan", "satisfaction")
PERFORMANCE_KEYS: tuple[str, ...] = ("teachingQuality", "attendance", "employment")
AUTO_QUALITY_KEYS: tuple[str, ...] = tuple(key for key in QUALITY_KEYS if key != "collaboration")

W = Decimal
#: 指标定义种子：`org_id` 由租户初始化补，这里只描述口径与默认权重。
DEFAULT_METRICS: tuple[dict[str, Any], ...] = (
    {
        "metric_key": "classroom",
        "metric_name": "课堂质量（表现）",
        "short_name": "课堂质量",
        "metric_group_code": "quality",
        "source_code": "lesson_evaluation",
        "is_manual": False,
        "default_weight": W("25"),
        "description": "按已审核通过的听评课记录计算平均分，兼顾课堂组织、教学方法与目标达成。",
        "sort_no": 10,
    },
    {
        "metric_key": "collaboration",
        "metric_name": "平时工作配合",
        "short_name": "工作配合",
        "metric_group_code": "quality",
        "source_code": "manual",
        "is_manual": True,
        "default_weight": W("15"),
        "description": "由教务科结合会议、材料、临时任务及跨部门协作情况补录评分和说明。",
        "sort_no": 20,
    },
    {
        "metric_key": "homework",
        "metric_name": "作业完成质量",
        "short_name": "作业质量",
        "metric_group_code": "quality",
        "source_code": "homework",
        "is_manual": False,
        "default_weight": W("15"),
        "description": "综合学生按时提交率与教师批阅率（提交率 70% + 批阅率 30%）。",
        "sort_no": 30,
    },
    {
        "metric_key": "exam",
        "metric_name": "考试成绩质量",
        "short_name": "成绩质量",
        "metric_group_code": "quality",
        "source_code": "exam",
        "is_manual": False,
        "default_weight": W("20"),
        "description": "只取已发布成绩单，按平均得分率（50%）+ 及格率（35%）+ 优秀率（15%）折算。",
        "sort_no": 40,
    },
    {
        "metric_key": "lessonPlan",
        "metric_name": "教案撰写质量",
        "short_name": "教案质量",
        "metric_group_code": "quality",
        "source_code": "lesson_plan",
        "is_manual": False,
        "default_weight": W("15"),
        "description": "按已发布教案检查任务下「已提交 / 应交」的提交率折算。",
        "sort_no": 50,
    },
    {
        "metric_key": "satisfaction",
        "metric_name": "授课满意度",
        "short_name": "满意度",
        "metric_group_code": "quality",
        "source_code": "survey",
        "is_manual": False,
        "default_weight": W("10"),
        "description": "取已结束调查中有效问卷评价的平均分（非常满意 95、满意 85、不满意 60、非常不满意 30）。",
        "sort_no": 60,
    },
    {
        "metric_key": "teachingQuality",
        "metric_name": "教学质量综合分",
        "short_name": "教学质量",
        "metric_group_code": "performance",
        "source_code": "derived",
        "is_manual": False,
        "default_weight": W("70"),
        "description": "由六项教学质量指标按任务权重计算，作为绩效辅助分的主体。",
        "sort_no": 70,
    },
    {
        "metric_key": "attendance",
        "metric_name": "教师考勤",
        "short_name": "考勤",
        "metric_group_code": "performance",
        "source_code": "duty",
        "is_manual": False,
        "default_weight": W("20"),
        "description": "读教师坐班日汇总：出勤率并按迟到、早退、请假、未到岗扣分。",
        "sort_no": 80,
    },
    {
        "metric_key": "employment",
        "metric_name": "就业贡献",
        "short_name": "就业",
        "metric_group_code": "performance",
        "source_code": "employment",
        "is_manual": False,
        "default_weight": W("10"),
        "description": "仅适用于班主任：按其负责毕业班就业率（含灵活就业、自主创业）计算。",
        "sort_no": 90,
    },
)

_DEFAULT_QUALITY_WEIGHTS = {item["metric_key"]: item["default_weight"] for item in DEFAULT_METRICS if item["metric_group_code"] == "quality"}
_DEFAULT_PERFORMANCE_WEIGHTS = {item["metric_key"]: item["default_weight"] for item in DEFAULT_METRICS if item["metric_group_code"] == "performance"}

_TASK_LOCKED = ("published", "archived")

EXPORT_HEADERS: dict[str, str] = {
    "teacher_no": "工号",
    "teacher_name": "姓名",
    "department_name": "部门",
    "classroom": "课堂质量",
    "collaboration": "工作配合",
    "homework": "作业质量",
    "exam": "成绩质量",
    "lessonPlan": "教案质量",
    "satisfaction": "满意度",
    "teaching_quality_score": "教学质量综合分",
    "attendance_score": "教师考勤",
    "employment_score": "就业贡献",
    "performance_score": "绩效辅助分",
    "level_code": "等级",
    "department_rank": "部门排名",
    "school_rank": "全校排名",
    "completeness": "完整度(%)",
    "alerts": "数据提示",
}


def _dec(value: Any) -> Decimal:
    if value is None or value == "":
        return W("0")
    return W(str(value))


def _score(value: Any) -> Decimal | None:
    if value is None or value == "":
        return None
    return _dec(value).quantize(W("0.1"))


def _weighted(scores: dict[str, Decimal | None], weights: dict[str, Decimal], keys: tuple[str, ...]) -> Decimal | None:
    """按权重加权求分；任一项缺失即返回 None（与前端「数据不全不出分」一致）。"""
    total = W("0")
    for key in keys:
        value = scores.get(key)
        if value is None:
            return None
        total += value * _dec(weights.get(key))
    return (total / W("100")).quantize(W("0.1"))


def _normalized(scores: dict[str, Decimal | None], weights: dict[str, Decimal], keys: tuple[str, ...]) -> Decimal | None:
    """按**实际可用指标**的权重重新归一（用于就业不适用的教师）。"""
    numerator = W("0")
    denominator = W("0")
    for key in keys:
        value = scores.get(key)
        if value is None:
            continue
        numerator += value * _dec(weights.get(key))
        denominator += _dec(weights.get(key))
    if denominator <= 0:
        return None
    return (numerator / denominator).quantize(W("0.1"))


def level_of(score: Decimal | None) -> str | None:
    if score is None:
        return None
    if score >= 90:
        return "A"
    if score >= 80:
        return "B"
    if score >= 70:
        return "C"
    if score >= 60:
        return "D"
    return "E"


def validate_weights(weights: dict[str, Decimal], keys: tuple[str, ...], *, label: str) -> dict[str, Decimal]:
    missing = [key for key in keys if key not in weights]
    if missing:
        raise AppException(f"{label}缺少指标权重：{'、'.join(missing)}")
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


class QualityService:
    """教学质量评估的唯一业务入口。"""

    # ───────── 选项与指标定义 ─────────
    async def options(self, user: AuthenticatedUser) -> dict[str, Any]:
        async with get_session_context() as session:
            rows = await repository.metrics(session)
            return {
                "organizations": await repository.organizations(
                    session, user, PERM_MANAGE if PERM_MANAGE in user.permissions else PERM_VIEW
                ),
                "teachers": await repository.teachers(
                    session, user, permission=PERM_MANAGE if PERM_MANAGE in user.permissions else PERM_VIEW
                ),
                "departments": await repository.departments(session),
                "metrics": [self._metric_view(row) for row in rows],
                "period_types": await metric_source_dicts(session, "edu_quality_period_type"),
                "task_statuses": await metric_source_dicts(session, "edu_quality_task_status"),
                "metric_groups": await metric_source_dicts(session, "edu_quality_metric_group"),
                "metric_sources": await metric_source_dicts(session, "edu_quality_metric_source"),
                "levels": await metric_source_dicts(session, "edu_quality_level"),
                "quality_metric_keys": list(QUALITY_KEYS),
                "performance_metric_keys": list(PERFORMANCE_KEYS),
                "default_quality_weights": {key: float(value) for key, value in _DEFAULT_QUALITY_WEIGHTS.items()},
                "default_performance_weights": {key: float(value) for key, value in _DEFAULT_PERFORMANCE_WEIGHTS.items()},
            }

    @staticmethod
    def _metric_view(row: EduQualityMetric) -> dict[str, Any]:
        return {
            "id": str(row.id),
            "metric_key": row.metric_key,
            "metric_name": row.metric_name,
            "short_name": row.short_name,
            "metric_group_code": row.metric_group_code,
            "source_code": row.source_code,
            "is_manual": row.is_manual,
            "default_weight": float(row.default_weight),
            "description": row.description,
            "sort_no": row.sort_no,
            "is_active": row.is_active,
        }

    async def save_metric(self, user: AuthenticatedUser, metric_key: str, payload: QualityMetricUpdate) -> dict[str, Any]:
        if PERM_MANAGE not in user.permissions:
            raise AppException(f"缺少权限：{PERM_MANAGE}", status_code=403)
        if not isinstance(payload, QualityMetricUpdate):
            payload = QualityMetricUpdate.model_validate(payload)
        async with get_session_context() as session:
            row = await repository.metric_of(session, metric_key)
            if row is None:
                raise AppException("评估指标不存在", status_code=404)
            for field, value in payload.model_dump(exclude_unset=True).items():
                setattr(row, field, value)
            session.add(row)
            await session.commit()
            return self._metric_view(row)

    # ───────── 评估任务 ─────────
    async def list_tasks(self, user: AuthenticatedUser, params: Any) -> dict[str, Any]:
        async with get_session_context() as session:
            return await repository.list_tasks(session, user, params)

    async def task_detail(self, user: AuthenticatedUser, task_id: UUID) -> dict[str, Any]:
        async with get_session_context() as session:
            task = await repository.task_of(session, user, task_id)
            if task is None:
                raise AppException("评估任务不存在", status_code=404)
            return await repository.task_view(session, task)

    async def create_task(self, user: AuthenticatedUser, payload: QualityTaskCreate) -> dict[str, Any]:
        if PERM_MANAGE not in user.permissions:
            raise AppException(f"缺少权限：{PERM_MANAGE}", status_code=403)
        if not isinstance(payload, QualityTaskCreate):
            payload = QualityTaskCreate.model_validate(payload)
        org_ids = await repository.org_ids_of(user)
        org_id = UUID(str(payload.org_id)) if payload.org_id else (org_ids[0] if org_ids else None)
        if org_id is None:
            raise AppException("当前账号没有可写入的组织", status_code=403)
        org_id = ensure_org_access(user, org_id, PERM_MANAGE)
        quality_weights = (
            validate_weights(payload.quality_weights, QUALITY_KEYS, label="教学质量指标权重")
            if payload.quality_weights
            else dict(_DEFAULT_QUALITY_WEIGHTS)
        )
        performance_weights = (
            validate_weights(payload.performance_weights, PERFORMANCE_KEYS, label="绩效辅助指标权重")
            if payload.performance_weights
            else dict(_DEFAULT_PERFORMANCE_WEIGHTS)
        )
        async with get_session_context() as session:
            await self._validate_task_org(session, user, org_id)
            task = EduQualityTask(
                org_id=org_id,
                task_no=(payload.task_no or "").strip() or await repository.next_task_no(session, org_id),
                title=payload.title,
                period_type_code=payload.period_type_code,
                period_label=payload.period_label,
                period_start=payload.period_start,
                period_end=payload.period_end,
                department_id=payload.department_id,
                status_code="draft",
                quality_weights={key: str(value) for key, value in quality_weights.items()},
                performance_weights={key: str(value) for key, value in performance_weights.items()},
                remark=payload.remark,
            )
            session.add(task)
            await session.flush()
            await self._write_task_teachers(session, user, task, payload.teacher_ids or [])
            await session.commit()
            return await repository.task_view(session, task)

    async def update_task(self, user: AuthenticatedUser, task_id: UUID, payload: QualityTaskUpdate) -> dict[str, Any]:
        if PERM_MANAGE not in user.permissions:
            raise AppException(f"缺少权限：{PERM_MANAGE}", status_code=403)
        if not isinstance(payload, QualityTaskUpdate):
            payload = QualityTaskUpdate.model_validate(payload)
        async with get_session_context() as session:
            task = await repository.task_of(session, user, task_id)
            if task is None:
                raise AppException("评估任务不存在", status_code=404)
            data = payload.model_dump(exclude_unset=True)
            org_changed = "org_id" in data and data["org_id"] != task.org_id
            if org_changed:
                if task.status_code != "draft":
                    raise AppException("仅草稿任务可以修改归属机构，请新建评估任务")
                data["org_id"] = await self._validate_task_org(session, user, data["org_id"])
            teacher_ids = data.pop("teacher_ids", None)
            quality_weights = data.pop("quality_weights", None)
            performance_weights = data.pop("performance_weights", None)
            if (teacher_ids is not None or "department_id" in data) and task.status_code in _TASK_LOCKED:
                raise AppException("已发布或已归档的任务不能调整教师范围", status_code=400)
            for field, value in data.items():
                setattr(task, field, value)
            if quality_weights:
                weights = validate_weights(quality_weights, QUALITY_KEYS, label="教学质量指标权重")
                task.quality_weights = {key: str(value) for key, value in weights.items()}
            if performance_weights:
                weights = validate_weights(performance_weights, PERFORMANCE_KEYS, label="绩效辅助指标权重")
                task.performance_weights = {key: str(value) for key, value in weights.items()}
            session.add(task)
            if teacher_ids is not None or "department_id" in data or org_changed:
                await self._write_task_teachers(session, user, task, teacher_ids or [])
            await session.commit()
            return await repository.task_view(session, task)

    async def delete_task(self, user: AuthenticatedUser, task_id: UUID) -> dict[str, Any]:
        if PERM_MANAGE not in user.permissions:
            raise AppException(f"缺少权限：{PERM_MANAGE}", status_code=403)
        async with get_session_context() as session:
            task = await repository.task_of(session, user, task_id)
            if task is None:
                raise AppException("评估任务不存在", status_code=404)
            if task.status_code in _TASK_LOCKED:
                raise AppException("已发布或已归档的任务不能删除", status_code=400)
            moment = utc_now()
            actor = UUID(str(user.user_id)) if user.user_id else None
            task.deleted_at = moment
            task.deleted_by = actor
            session.add(task)
            await repository.soft_delete_records(session, await repository.records_of_task(session, task.id), actor, moment)
            await session.commit()
            return {"id": str(task.id), "deleted": True}

    async def _validate_task_org(self, session, user: AuthenticatedUser, org_id: UUID | None) -> UUID:
        if org_id is None:
            raise AppException("请选择归属机构")
        org_id = ensure_org_access(user, org_id, PERM_MANAGE)
        choices = await repository.organizations(session, user, PERM_MANAGE)
        if str(org_id) not in {item["value"] for item in choices}:
            raise AppException("归属机构不存在、已停用或不在授权范围内", status_code=403)
        return org_id

    async def _write_task_teachers(
        self, session, user: AuthenticatedUser, task: EduQualityTask, teacher_ids: list[UUID]
    ) -> None:
        available = await repository.teachers(session, user, permission=PERM_MANAGE)
        allowed = {UUID(item["id"]): item for item in available
                   if item.get("org_id") == str(task.org_id)}
        unique_ids = {UUID(str(item)) for item in teacher_ids} if teacher_ids else set(allowed)
        if unique_ids - allowed.keys():
            raise AppException("所选教师不存在、已停用、不在当前评估权限范围内或不属于任务归属机构", status_code=403)
        if task.department_id:
            filtered = {teacher_id for teacher_id in unique_ids
                if allowed[teacher_id].get("department_id") == str(task.department_id)}
            if teacher_ids and filtered != unique_ids:
                raise AppException("所选教师不属于指定部门范围")
            unique_ids = filtered
        if not unique_ids:
            raise AppException("当前范围内没有可参与评估的教师，请调整范围或选择教师")
        profiles = await repository.teacher_profiles(session, unique_ids)
        dept_map = await repository.departments_of_teachers(session, unique_ids)
        dept_names = await repository.department_names(session, {value for value in dept_map.values() if value})
        rows = []
        for teacher_id in unique_ids:
            profile = profiles.get(teacher_id)
            if profile is None:
                continue
            department_id = dept_map.get(teacher_id)
            rows.append(
                {
                    "org_id": task.org_id,
                    "teacher_id": teacher_id,
                    "department_id": department_id,
                    "teacher_no_snapshot": profile["teacher_no"],
                    "teacher_name_snapshot": profile["full_name"],
                    "department_name_snapshot": dept_names.get(department_id, "") if department_id else "",
                }
            )
        await repository.replace_task_teachers(session, task.id, rows)
        task.teacher_count = len(rows)

    # ───────── 聚合 ─────────
    async def aggregate(self, user: AuthenticatedUser, task_id: UUID, payload: QualityAggregatePayload) -> dict[str, Any]:
        if PERM_AGGREGATE not in user.permissions:
            raise AppException(f"缺少权限：{PERM_AGGREGATE}", status_code=403)
        if not isinstance(payload, QualityAggregatePayload):
            payload = QualityAggregatePayload.model_validate(payload or {})
        async with get_session_context() as session:
            task = await repository.task_of(session, user, task_id)
            if task is None:
                raise AppException("评估任务不存在", status_code=404)
            if task.status_code in _TASK_LOCKED:
                raise AppException("已发布或已归档的任务不能重新聚合", status_code=400)

            teacher_ids = (
                {UUID(str(item)) for item in payload.teacher_ids}
                if payload.teacher_ids
                else {UUID(str(item)) for item in await repository.task_teacher_ids(session, task.id)}
            )
            available = await repository.teachers(session, user, permission=PERM_AGGREGATE)
            allowed = {UUID(item["id"]) for item in available if item.get("org_id") == str(task.org_id)}
            if not teacher_ids:
                teacher_ids = allowed
            if teacher_ids - allowed:
                raise AppException("任务教师不属于归属机构或超出汇总权限范围，请在任务管理中核对教师范围", status_code=403)
            if not teacher_ids:
                raise AppException("没有可纳入评估的教师", status_code=400)

            dept_map = await repository.departments_of_teachers(session, teacher_ids)
            if task.department_id is not None:
                teacher_ids = {
                    teacher_id
                    for teacher_id in teacher_ids
                    if dept_map.get(teacher_id) == task.department_id
                }
                if not teacher_ids:
                    raise AppException("所选部门下没有可纳入评估的教师", status_code=400)

            start, end = await self._resolve_window(session, task, payload)
            profiles = await repository.teacher_profiles(session, teacher_ids)
            dept_names = await repository.department_names(
                session, {value for value in dept_map.values() if value}
            )
            collected = await metric_source.collect(
                session, teacher_ids=teacher_ids, start=start, end=end
            )
            existing = {row.teacher_id: row for row in await repository.records_of_task(session, task.id)}
            actor = UUID(str(user.user_id)) if user.user_id else None
            moment = utc_now()
            await repository.soft_delete_records(session, list(existing.values()), actor, moment)

            quality_weights = {key: _dec((task.quality_weights or {}).get(key)) for key in QUALITY_KEYS}
            performance_weights = {key: _dec((task.performance_weights or {}).get(key)) for key in PERFORMANCE_KEYS}
            records: list[EduQualityRecord] = []
            for teacher_id in sorted(teacher_ids, key=str):
                profile = profiles.get(teacher_id)
                if profile is None:
                    continue
                rows = collected.get(teacher_id, {})
                scores: dict[str, Decimal | None] = {key: None for key in QUALITY_KEYS}
                snapshots: dict[str, Any] = {}
                for key in AUTO_QUALITY_KEYS:
                    source = rows.get(key)
                    if source is not None:
                        scores[key] = _score(source.score)
                        snapshots[key] = source.as_snapshot(source=_source_label(key))
                # 人工指标：重聚合时保留上一次补录的分数与说明
                previous = existing.get(teacher_id)
                if previous is not None:
                    manual = (previous.metric_scores or {}).get("collaboration")
                    if manual is not None:
                        scores["collaboration"] = _score(manual)
                        snapshots["collaboration"] = (previous.source_snapshots or {}).get("collaboration") or {
                            "score": float(manual),
                            "source": "manual",
                            "sampleSize": 1,
                            "summary": previous.collaboration_remark or "",
                            "updatedAt": format_display_datetime(previous.updated_at),
                        }
                attendance = _snapshot_of(rows.get(metric_source.METRIC_ATTENDANCE)) or {}
                employment = _snapshot_of(rows.get(metric_source.METRIC_EMPLOYMENT)) or {}
                if not employment:
                    employment = {"applicable": False, "score": None, "role": "", "summary": "当前岗位不承担毕业生就业归属，就业指标不适用。"}
                derived = self._derive(scores, attendance, employment, quality_weights, performance_weights)
                record = EduQualityRecord(
                    org_id=task.org_id,
                    task_id=task.id,
                    teacher_id=teacher_id,
                    teacher_no_snapshot=profile["teacher_no"],
                    teacher_name_snapshot=profile["full_name"],
                    department_id=dept_map.get(teacher_id),
                    department_name_snapshot=dept_names.get(dept_map.get(teacher_id), "") if dept_map.get(teacher_id) else "",
                    metric_scores={key: (float(value) if value is not None else None) for key, value in scores.items()},
                    source_snapshots=snapshots,
                    collaboration_remark=(previous.collaboration_remark if previous is not None else None),
                    attendance=attendance,
                    employment=employment,
                    computed_at=moment,
                    **derived,
                )
                records.append(record)

            self._apply_ranks(records)
            for record in records:
                session.add(record)

            teacher_rows = []
            for teacher_id in sorted(teacher_ids, key=str):
                profile = profiles.get(teacher_id)
                if profile is None:
                    continue
                department_id = dept_map.get(teacher_id)
                teacher_rows.append(
                    {
                        "org_id": task.org_id,
                        "teacher_id": teacher_id,
                        "department_id": department_id,
                        "teacher_no_snapshot": profile["teacher_no"],
                        "teacher_name_snapshot": profile["full_name"],
                        "department_name_snapshot": dept_names.get(department_id, "") if department_id else "",
                    }
                )
            await repository.replace_task_teachers(session, task.id, teacher_rows)

            task.teacher_count = len(teacher_rows)
            task.status_code = "pending"
            task.aggregated_at = moment
            if task.period_start is None:
                task.period_start = start
            if task.period_end is None:
                task.period_end = end
            session.add(task)
            await session.commit()
            return {
                "task_id": str(task.id),
                "teacher_count": len(teacher_rows),
                "record_count": len(records),
                "period_start": start.isoformat(),
                "period_end": end.isoformat(),
                "status_code": task.status_code,
            }

    async def _resolve_window(self, session, task: EduQualityTask, payload: QualityAggregatePayload) -> tuple[date, date]:
        start = payload.date_from or task.period_start
        end = payload.date_to or task.period_end
        if start is not None and end is not None:
            if end < start:
                raise AppException("取数区间结束日期不能早于开始日期", status_code=400)
            return start, end
        term = (
            await session.exec(
                select(EduTerm)
                .where(EduTerm.is_current.is_(True), EduTerm.deleted_at.is_(None))
                .order_by(EduTerm.start_date.desc())
            )
        ).first()
        if term is None:
            raise AppException("请先在评估任务上填写取数区间（或用系统当前学期）", status_code=400)
        return term.start_date, term.end_date

    def _derive(
        self,
        scores: dict[str, Decimal | None],
        attendance: dict[str, Any],
        employment: dict[str, Any],
        quality_weights: dict[str, Decimal],
        performance_weights: dict[str, Decimal],
    ) -> dict[str, Any]:
        """由指标分推出综合分、等级、完整度、提示与建议（纯函数，便于复核）。"""
        present = [key for key in QUALITY_KEYS if scores.get(key) is not None]
        completeness = int(round(len(present) * 100 / len(QUALITY_KEYS)))
        teaching_score = _weighted(scores, quality_weights, QUALITY_KEYS)

        applicable = bool(employment.get("applicable")) and employment.get("score") is not None
        performance_scores: dict[str, Decimal | None] = {
            "teachingQuality": teaching_score,
            "attendance": _score(attendance.get("score")),
            "employment": _score(employment.get("score")) if applicable else None,
        }
        performance_score = _normalized(performance_scores, performance_weights, PERFORMANCE_KEYS)

        alerts: list[str] = []
        missing = [key for key in QUALITY_KEYS if scores.get(key) is None]
        if missing:
            alerts.append(f"缺少{'、'.join(_short_label(key) for key in missing)}数据")
        rate = attendance.get("attendanceRate")
        if isinstance(rate, (int, float)) and rate < 95:
            alerts.append("教师出勤率低于 95%")
        employment_rate = employment.get("employmentRate")
        if applicable and isinstance(employment_rate, (int, float)) and employment_rate < 90:
            alerts.append("所负责毕业班就业率低于 90%")

        low = [key for key in QUALITY_KEYS if scores.get(key) is not None and scores[key] < 80]
        suggestions = (
            [f"建议围绕“{_short_label(key)}”制定专项改进计划。" for key in low]
            if low
            else ["各项指标表现稳定，建议沉淀优秀案例并开展校内分享。"]
        )
        if employment and not applicable:
            suggestions.append("就业指标不适用，绩效辅助分已按其余指标权重比例折算。")

        return {
            "teaching_quality_score": teaching_score,
            "performance_score": performance_score,
            "level_code": level_of(teaching_score),
            "completeness": completeness,
            "alerts": alerts,
            "suggestions": suggestions,
        }

    @staticmethod
    def _apply_ranks(records: list[EduQualityRecord]) -> None:
        ranked = sorted(
            (row for row in records if row.teaching_quality_score is not None),
            key=lambda row: (-float(row.teaching_quality_score), row.teacher_no_snapshot),
        )
        for index, row in enumerate(ranked, start=1):
            row.school_rank = index
        by_department: dict[str, list[EduQualityRecord]] = {}
        for row in ranked:
            by_department.setdefault(row.department_name_snapshot or "未分部门", []).append(row)
        for items in by_department.values():
            for index, row in enumerate(items, start=1):
                row.department_rank = index
        for row in records:
            if row.teaching_quality_score is None:
                row.school_rank = None
                row.department_rank = None

    # ───────── 评估记录 ─────────
    async def list_records(self, user: AuthenticatedUser, params: Any) -> dict[str, Any]:
        async with get_session_context() as session:
            return await repository.list_records(session, user, params)

    async def record_detail(self, user: AuthenticatedUser, record_id: UUID) -> dict[str, Any]:
        async with get_session_context() as session:
            row = await repository.record_of(session, user, record_id)
            if row is None:
                raise AppException("评估记录不存在", status_code=404)
            return repository.record_view(row)

    async def save_manual(self, user: AuthenticatedUser, payload: QualityManualScorePayload) -> dict[str, Any]:
        if PERM_AGGREGATE not in user.permissions:
            raise AppException(f"缺少权限：{PERM_AGGREGATE}", status_code=403)
        if not isinstance(payload, QualityManualScorePayload):
            payload = QualityManualScorePayload.model_validate(payload)
        async with get_session_context() as session:
            record = await repository.record_of(session, user, payload.record_id)
            if record is None:
                raise AppException("评估记录不存在", status_code=404)
            task = await repository.task_of(session, user, record.task_id)
            if task is None:
                raise AppException("评估任务不存在", status_code=404)
            if task.status_code in _TASK_LOCKED:
                raise AppException("已发布或已归档的任务不能再修改人工评分", status_code=400)

            moment = utc_now()
            score = _score(payload.score)
            metric_scores = dict(record.metric_scores or {})
            metric_scores["collaboration"] = float(score) if score is not None else None
            snapshots = dict(record.source_snapshots or {})
            snapshots["collaboration"] = {
                "score": float(score) if score is not None else None,
                "source": "manual",
                "sourceLabel": "教务人工评分",
                "sampleSize": 1 if score is not None else 0,
                "summary": payload.remark or "",
                "updatedAt": moment.astimezone(LOCAL_TIMEZONE).strftime("%Y-%m-%d %H:%M"),
            }
            record.metric_scores = metric_scores
            record.source_snapshots = snapshots
            record.collaboration_remark = payload.remark
            attendance = record.attendance or {}
            employment = record.employment or {}
            derived = self._derive(
                {key: _score(metric_scores.get(key)) for key in QUALITY_KEYS},
                attendance,
                employment,
                {key: _dec((task.quality_weights or {}).get(key)) for key in QUALITY_KEYS},
                {key: _dec((task.performance_weights or {}).get(key)) for key in PERFORMANCE_KEYS},
            )
            for field, value in derived.items():
                setattr(record, field, value)
            record.computed_at = moment
            session.add(record)

            peers = await repository.records_of_task(session, task.id)
            self._apply_ranks(peers)
            for peer in peers:
                session.add(peer)
            await session.commit()
            return repository.record_view(record)

    async def save_weights(self, user: AuthenticatedUser, task_id: UUID, payload: Any) -> dict[str, Any]:
        if PERM_MANAGE not in user.permissions:
            raise AppException(f"缺少权限：{PERM_MANAGE}", status_code=403)
        from .schemas import QualityWeights

        if not isinstance(payload, QualityWeights):
            payload = QualityWeights.model_validate(payload)
        async with get_session_context() as session:
            task = await repository.task_of(session, user, task_id)
            if task is None:
                raise AppException("评估任务不存在", status_code=404)
            if task.status_code in _TASK_LOCKED:
                raise AppException("已发布或已归档的任务不能再调整权重", status_code=400)
            quality_weights = validate_weights(payload.quality_weights, QUALITY_KEYS, label="教学质量指标权重")
            performance_weights = validate_weights(payload.performance_weights, PERFORMANCE_KEYS, label="绩效辅助指标权重")
            task.quality_weights = {key: str(value) for key, value in quality_weights.items()}
            task.performance_weights = {key: str(value) for key, value in performance_weights.items()}
            session.add(task)
            records = await repository.records_of_task(session, task.id)
            for record in records:
                derived = self._derive(
                    {key: _score((record.metric_scores or {}).get(key)) for key in QUALITY_KEYS},
                    record.attendance or {},
                    record.employment or {},
                    quality_weights,
                    performance_weights,
                )
                for field, value in derived.items():
                    setattr(record, field, value)
                session.add(record)
            self._apply_ranks(records)
            for record in records:
                session.add(record)
            await session.commit()
            return {"task_id": str(task.id), "record_count": len(records)}

    # ───────── 发布与归档 ─────────
    async def publish(self, user: AuthenticatedUser, task_id: UUID) -> dict[str, Any]:
        if PERM_PUBLISH not in user.permissions:
            raise AppException(f"缺少权限：{PERM_PUBLISH}", status_code=403)
        async with get_session_context() as session:
            task = await repository.task_of(session, user, task_id)
            if task is None:
                raise AppException("评估任务不存在", status_code=404)
            if task.status_code not in ("pending", "draft"):
                raise AppException("只有草稿或待发布的任务可以发布", status_code=400)
            records = await repository.records_of_task(session, task.id)
            if not records:
                raise AppException("请先聚合评估数据再发布", status_code=400)
            incomplete = [row.teacher_name_snapshot for row in records if row.completeness < 100]
            if incomplete:
                preview = "、".join(incomplete[:5])
                raise AppException(
                    f"还有 {len(incomplete)} 位教师的指标不完整（{preview}…），请先补齐人工评分再发布",
                    status_code=400,
                )
            moment = utc_now()
            task.status_code = "published"
            task.published_at = moment
            task.published_by = UUID(str(user.user_id)) if user.user_id else None
            session.add(task)
            await session.commit()
            return {"id": str(task.id), "status_code": task.status_code}

    async def archive(self, user: AuthenticatedUser, task_id: UUID) -> dict[str, Any]:
        if PERM_PUBLISH not in user.permissions:
            raise AppException(f"缺少权限：{PERM_PUBLISH}", status_code=403)
        async with get_session_context() as session:
            task = await repository.task_of(session, user, task_id)
            if task is None:
                raise AppException("评估任务不存在", status_code=404)
            if task.status_code != "published":
                raise AppException("只有已发布的任务可以归档", status_code=400)
            task.status_code = "archived"
            task.archived_at = utc_now()
            session.add(task)
            await session.commit()
            return {"id": str(task.id), "status_code": task.status_code}

    # ───────── 看板与导出 ─────────
    async def dashboard(self, user: AuthenticatedUser, params: Any) -> dict[str, Any]:
        from .schemas import QualityDashboardQuery
        from .duty_repository import current_teacher_ids

        if not isinstance(params, QualityDashboardQuery):
            params = QualityDashboardQuery.model_validate(params)
        async with get_session_context() as session:
            task = await repository.task_of(session, user, params.task_id)
            if task is None:
                raise AppException("评估任务不存在", status_code=404)
            records = await repository.records_of_task(session, task.id)
            if params.mine:
                # 教师本人入口：只回本人那一条（不暴露同事的分数与排名差距）
                mine = set(await current_teacher_ids(session, user))
                records = [row for row in records if row.teacher_id in mine]
            scored = [row for row in records if row.teaching_quality_score is not None]
            ranked = sorted(scored, key=lambda row: (-float(row.teaching_quality_score), row.teacher_no_snapshot))
            levels: dict[str, int] = {}
            for row in scored:
                levels[row.level_code or "-"] = levels.get(row.level_code or "-", 0) + 1
            metric_keys = list(QUALITY_KEYS)
            metric_averages: dict[str, float | None] = {}
            for key in metric_keys:
                values = [
                    float((row.metric_scores or {})[key])
                    for row in records
                    if (row.metric_scores or {}).get(key) is not None
                ]
                metric_averages[key] = round(sum(values) / len(values), 1) if values else None
            for key, field in (("attendance", "attendance"), ("employment", "employment")):
                values = [
                    float((getattr(row, field) or {})["score"])
                    for row in records
                    if (getattr(row, field) or {}).get("score") is not None
                ]
                metric_averages[key] = round(sum(values) / len(values), 1) if values else None
            departments: dict[str, dict[str, Any]] = {}
            for row in scored:
                name = row.department_name_snapshot or "未分部门"
                bucket = departments.setdefault(name, {"count": 0, "total": 0.0})
                bucket["count"] += 1
                bucket["total"] += float(row.teaching_quality_score)
            return {
                "task": await repository.task_view(session, task),
                "teacher_count": len(records),
                "scored_count": len(scored),
                "average_score": round(sum(float(row.teaching_quality_score) for row in scored) / len(scored), 1)
                if scored
                else None,
                "average_completeness": round(sum(row.completeness for row in records) / len(records), 1) if records else 0,
                "levels": levels,
                "metric_averages": metric_averages,
                "departments": [
                    {
                        "department_name": name,
                        "teacher_count": bucket["count"],
                        "average_score": round(bucket["total"] / bucket["count"], 1),
                    }
                    for name, bucket in sorted(
                        departments.items(), key=lambda item: -item[1]["total"] / item[1]["count"]
                    )
                ],
                "top": [repository.record_view(row) for row in ranked[:10]],
                "bottom": [repository.record_view(row) for row in ranked[-10:][::-1]] if len(ranked) > 10 else [],
            }

    async def export(self, user: AuthenticatedUser, query: QualityExportQuery) -> tuple[str, bytes]:
        if PERM_EXPORT not in user.permissions:
            raise AppException(f"缺少权限：{PERM_EXPORT}", status_code=403)
        if not isinstance(query, QualityExportQuery):
            query = QualityExportQuery.model_validate(query)
        async with get_session_context() as session:
            task = await repository.task_of(session, user, query.task_id)
            if task is None:
                raise AppException("评估任务不存在", status_code=404)
            records = await repository.records_of_task(session, task.id)
            if query.department_id is not None:
                records = [row for row in records if row.department_id == query.department_id]
            if query.level_code:
                records = [row for row in records if row.level_code == query.level_code]
            records.sort(
                key=lambda row: (
                    row.teaching_quality_score is None,
                    -(float(row.teaching_quality_score) if row.teaching_quality_score is not None else 0),
                    row.teacher_no_snapshot,
                )
            )
            rows: list[dict[str, Any]] = []
            for row in records:
                scores = row.metric_scores or {}
                rows.append(
                    {
                        "teacher_no": row.teacher_no_snapshot,
                        "teacher_name": row.teacher_name_snapshot,
                        "department_name": row.department_name_snapshot,
                        **{key: scores.get(key) for key in QUALITY_KEYS},
                        "teaching_quality_score": _float(row.teaching_quality_score),
                        "attendance_score": (row.attendance or {}).get("score"),
                        "employment_score": (row.employment or {}).get("score"),
                        "performance_score": _float(row.performance_score),
                        "level_code": row.level_code or "",
                        "department_rank": row.department_rank,
                        "school_rank": row.school_rank,
                        "completeness": row.completeness,
                        "alerts": "；".join(str(item) for item in (row.alerts or [])),
                    }
                )
            filename = f"教学质量评估_{task.task_no}_{task.period_label}.xlsx"
            content = build_xlsx_bytes(rows, sheet_title="教学质量评估", header_lookup=EXPORT_HEADERS)
            return filename, content


def _float(value: Decimal | None) -> float | None:
    return float(value) if value is not None else None


def _snapshot_of(result: Any) -> dict[str, Any] | None:
    if result is None:
        return None
    return result.as_snapshot(source="")


_SHORT_LABELS: dict[str, str] = {item["metric_key"]: item["short_name"] for item in DEFAULT_METRICS}
_SOURCE_LABELS: dict[str, str] = {
    item["metric_key"]: item["source_code"] for item in DEFAULT_METRICS
}


def _short_label(metric_key: str) -> str:
    return _SHORT_LABELS.get(metric_key, metric_key)


def _source_label(metric_key: str) -> str:
    return _SOURCE_LABELS.get(metric_key, "")


async def metric_source_dicts(session, dict_code: str) -> list[dict[str, str]]:
    """字典取值（`{value, label}`）。与坐班模块同一实现口径。"""
    from .duty_repository import dictionaries

    return await dictionaries(session, dict_code)


service = QualityService()

__all__ = ["QualityService", "service", "DEFAULT_METRICS", "level_of", "validate_weights", "QUALITY_KEYS", "PERFORMANCE_KEYS"]
