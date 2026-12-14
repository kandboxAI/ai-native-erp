"""跨模块指标取数层（Q-3）：只读聚合各业务数据源，供教学质量评估与教师画像使用。

## 为什么要单独一层

需求 16（教学质量评估）要综合 6 路数据（听评课 / 满意度 / 教案 / 成绩 / 作业 / 坐班），
需求 2（教师画像）还要再加就业贡献。如果让评估服务与画像服务各自写 SQL，就会出现
「同一个"教案完成率"两处口径不一致」的问题，且任一路数据源调整都要改多处。

因此把跨模块取数收成本模块：**只读、不改各业务模块内部**，输入是
`(教师集合, 起止日期, 组织)`，输出是「每教师每指标一个 0-100 分 + 取数明细」。

## 铁律

1. **只读**：本模块不写任何表；调用方（评估 / 画像服务）拿到结果后再落自己的快照表。
2. **带过滤的中间态不算数**（任务书 §3.2「关口缺失」第 5 条）：
   - 听评课：任务与评课记录都必须是 `approved`（已审核通过）；
   - 满意度：调查必须是 `closed`（已结束）；
   - 教案：只统计 `published` / `closed` 月份任务下的应交教案；
   - 成绩：成绩单必须是 `published`（已发布）；
   - 作业：任务必须是 `published` / `closed`；
   - 坐班：只读 `edu_att_duty_daily`（已经过日汇总重算的结果）。
   未发布 / 进行中的中间态数据不进评估，避免「边录边评」。
3. **软删列不统一**：本模块用 `alive()` 只对**确实有 `deleted_at` 的模型**加软删条件
   （子记录表如 `edu_eval_lesson_assignment`、`edu_exam_score`、`edu_homework_recipient`
   没有该列；`edu_eval_lesson_task`、`edu_lesson_plan_requirement` 也没有）。
4. **结论可解释**：每个指标都回带 `sample_size` 与中文 `summary`，落到评估记录的
   `source_snapshots` 里，评审时能直接看到"这个分数是怎么来的"。

## 与 L2（ar）的关系

本模块属于 L3 教育域，可以自由 join `edu_*`；反过来 `ar/` 永不 import 本模块（已有守卫）。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import func
from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

from app.framework.datetime_local import LOCAL_TIMEZONE

from .employment_service import EMPLOYED_TYPES
from .evaluation_support import alive
from .grade_models import EduScore, EduScoreSheet
from .homework_models import EduHomeworkRecipient, EduHomeworkTask
from .lesson_evaluation_models import EduLessonEvaluationAssignment, EduLessonEvaluationTask
from .lesson_plan_models import EduLessonPlanCheckTask, EduLessonPlanRequirement
from .models import EduClassHeadTeacher, EduDutyDaily
from .satisfaction_models import EduSurvey, EduSurveyAnswer, EduSurveyItem
from .student_archive_models import EduStudentEmployment

__all__ = [
    "METRIC_CLASSROOM",
    "METRIC_SATISFACTION",
    "METRIC_LESSON_PLAN",
    "METRIC_EXAM",
    "METRIC_HOMEWORK",
    "METRIC_ATTENDANCE",
    "METRIC_EMPLOYMENT",
    "AUTO_METRIC_KEYS",
    "SourceResult",
    "collect",
    "collect_attendance",
    "collect_employment",
]

# 六项教学质量指标的 key 与前端 `teaching-quality/types.ts` 的 `qualityMetricKeys` 一致
METRIC_CLASSROOM = "classroom"
METRIC_COLLABORATION = "collaboration"  # 人工指标，不由本模块取数
METRIC_HOMEWORK = "homework"
METRIC_EXAM = "exam"
METRIC_LESSON_PLAN = "lessonPlan"
METRIC_SATISFACTION = "satisfaction"
# 绩效辅助指标
METRIC_ATTENDANCE = "attendance"
METRIC_EMPLOYMENT = "employment"

#: 可由本模块自动取数的指标（`collaboration` 由教务人工补录，不在此列）
AUTO_METRIC_KEYS: tuple[str, ...] = (
    METRIC_CLASSROOM,
    METRIC_HOMEWORK,
    METRIC_EXAM,
    METRIC_LESSON_PLAN,
    METRIC_SATISFACTION,
    METRIC_ATTENDANCE,
    METRIC_EMPLOYMENT,
)

#: 满意度评价 → 百分制得分。字典 `edu_satisfaction_rating` 的取值。
SATISFACTION_SCORES: dict[str, float] = {
    "very_satisfied": 95.0,
    "satisfied": 85.0,
    "dissatisfied": 60.0,
    "very_dissatisfied": 30.0,
}


@dataclass(slots=True)
class SourceResult:
    """单教师单指标的取数结果。"""

    score: float | None
    """0-100 百分制得分；无可信数据时为 None（评估记录里体现为"缺该项数据"）。"""

    sample_size: int
    """参与计算的样本量（次数 / 份数 / 天数）。"""

    summary: str
    """中文取数说明，落到评估记录的 `source_snapshots[*].summary`。"""

    detail: dict[str, Any] = field(default_factory=dict)
    """结构化明细，供看板与画像二次使用（如及格率、提交率、出勤率）。"""

    def as_snapshot(self, *, source: str, updated_at: datetime | None = None) -> dict[str, Any]:
        return {
            "score": self.score,
            "source": source,
            "sampleSize": self.sample_size,
            "summary": self.summary,
            "updatedAt": (updated_at or datetime.now(LOCAL_TIMEZONE)).strftime("%Y-%m-%d %H:%M"),
            **self.detail,
        }


def _window(start: date, end: date) -> tuple[datetime, datetime]:
    """把闭区间的日期窗口转成半开的时间窗口（左闭右开，避免跨天边界差一行）。"""
    return (
        datetime.combine(start, time.min, tzinfo=LOCAL_TIMEZONE),
        datetime.combine(end + timedelta(days=1), time.min, tzinfo=LOCAL_TIMEZONE),
    )


def _round(value: float) -> float:
    return round(float(value), 1)


def _key(value: Any) -> UUID:
    """把 asyncpg 的 UUID 归一成 `uuid.UUID`。

    驱动层（asyncpg）返回的主键不是 `uuid.UUID`，两者既不相等也不能互相 hash，
    直接拿它当字典键会**静默查不到**（`dict.get(uuid.UUID(...))` 返回 None）。
    """
    return value if isinstance(value, UUID) else UUID(str(value))


def _clamp(value: float, low: float = 0.0, high: float = 100.0) -> float:
    return max(low, min(high, value))


# ───────── 1. 听评课（classroom） ─────────
async def _classroom(
    session: AsyncSession, teacher_ids: set[UUID], start: date, end: date
) -> dict[UUID, SourceResult]:
    """按已审核通过的听评课记录取平均总分。

    口径：任务 `edu_eval_lesson_task.status_code = 'approved'` 且听课日期落在窗口内；
    评课记录 `edu_eval_lesson_assignment.status_code = 'approved'` 且有 `total_score`。
    同一节课可能有多位评课人，各自的分数都计入（取平均）。
    """
    rows = (
        await session.exec(
            select(EduLessonEvaluationTask.teacher_id, EduLessonEvaluationAssignment.total_score)
            .join(EduLessonEvaluationAssignment, EduLessonEvaluationAssignment.task_id == EduLessonEvaluationTask.id)
            .where(
                EduLessonEvaluationTask.teacher_id.in_(teacher_ids),
                EduLessonEvaluationTask.status_code == "approved",
                EduLessonEvaluationAssignment.status_code == "approved",
                EduLessonEvaluationAssignment.total_score.is_not(None),
                EduLessonEvaluationTask.scheduled_date >= start,
                EduLessonEvaluationTask.scheduled_date <= end,
            )
        )
    ).all()
    grouped: dict[UUID, list[float]] = {}
    for teacher_id, total in rows:
        grouped.setdefault(_key(teacher_id), []).append(float(total))
    result: dict[UUID, SourceResult] = {}
    for teacher_id, scores in grouped.items():
        average = sum(scores) / len(scores)
        # 模板总分可能是 100 分制，也可能不是；超过 100 的按比例折算，避免拉高综合分。
        ceiling = max(scores) if max(scores) > 100 else 100.0
        score = _clamp(_round(average * 100.0 / ceiling)) if ceiling else None
        result[teacher_id] = SourceResult(
            score=score,
            sample_size=len(scores),
            summary=f"已审核听评课 {len(scores)} 次，平均 {_round(average)} 分（满分 {_round(ceiling)}）。",
            detail={"averageScore": _round(average)},
        )
    return result


# ───────── 2. 授课满意度（satisfaction） ─────────
async def _satisfaction(
    session: AsyncSession, teacher_ids: set[UUID], start: date, end: date
) -> dict[UUID, SourceResult]:
    """取已结束调查中、学生对某教师授课的评价平均分。

    口径：`edu_eval_survey.status_code = 'closed'` 且调查月份落在窗口内；
    一条 `edu_eval_survey_answer` 记一问，按字典 `edu_satisfaction_rating` 折算成百分制。
    """
    rows = (
        await session.exec(
            select(EduSurveyItem.teacher_id, EduSurveyAnswer.rating_code)
            .join(EduSurvey, EduSurvey.id == EduSurveyItem.survey_id)
            .join(EduSurveyAnswer, EduSurveyAnswer.item_id == EduSurveyItem.id)
            .where(
                EduSurveyItem.teacher_id.in_(teacher_ids),
                EduSurvey.status_code == "closed",
                EduSurvey.month_start_date >= start,
                EduSurvey.month_start_date <= end,
                *alive(EduSurvey),
            )
        )
    ).all()
    grouped: dict[UUID, list[float]] = {}
    for teacher_id, rating_code in rows:
        value = SATISFACTION_SCORES.get(str(rating_code))
        if value is None:
            continue
        grouped.setdefault(_key(teacher_id), []).append(value)
    result: dict[UUID, SourceResult] = {}
    for teacher_id, scores in grouped.items():
        average = sum(scores) / len(scores)
        satisfied = sum(1 for item in scores if item >= 85.0)
        rate = _round(satisfied * 100 / len(scores))
        result[teacher_id] = SourceResult(
            score=_round(average),
            sample_size=len(scores),
            summary=f"有效问卷评价 {len(scores)} 条，平均满意度 {_round(average)} 分，满意及以上占比 {rate}%。",
            detail={"satisfiedRate": rate},
        )
    return result


# ───────── 3. 教案检查（lessonPlan） ─────────
async def _lesson_plan(
    session: AsyncSession, teacher_ids: set[UUID], start: date, end: date
) -> dict[UUID, SourceResult]:
    """按「应交教案的提交率」折算。

    口径：只统计已发布/已截止月份任务（`edu_lesson_plan_check_task.status_code`）
    下、授课日期落在窗口内的应交教案（`edu_lesson_plan_requirement`）。
    教案表只有状态、没有分值，所以用 `已提交 / 应交` 作得分，并把未通过教案件数带出来。
    """
    rows = (
        await session.exec(
            select(EduLessonPlanRequirement.teacher_id, EduLessonPlanRequirement.status_code, func.count())
            .join(EduLessonPlanCheckTask, EduLessonPlanCheckTask.id == EduLessonPlanRequirement.task_id)
            .where(
                EduLessonPlanRequirement.teacher_id.in_(teacher_ids),
                EduLessonPlanRequirement.lesson_date >= start,
                EduLessonPlanRequirement.lesson_date <= end,
                EduLessonPlanCheckTask.status_code.in_(["published", "closed"]),
                *alive(EduLessonPlanCheckTask),
            )
            .group_by(EduLessonPlanRequirement.teacher_id, EduLessonPlanRequirement.status_code)
        )
    ).all()
    tally: dict[UUID, dict[str, int]] = {}
    for teacher_id, status_code, count in rows:
        bucket = tally.setdefault(_key(teacher_id), {})
        bucket[str(status_code)] = bucket.get(str(status_code), 0) + int(count)
    result: dict[UUID, SourceResult] = {}
    for teacher_id, bucket in tally.items():
        expected = sum(bucket.values())
        if expected <= 0:
            continue
        submitted = bucket.get("submitted", 0)
        rejected = bucket.get("rejected", 0)
        rate = _round(submitted * 100 / expected)
        result[teacher_id] = SourceResult(
            score=_clamp(rate),
            sample_size=expected,
            summary=f"应交教案 {expected} 份，已提交 {submitted} 份，提交率 {rate}%，未通过 {rejected} 份。",
            detail={"expected": expected, "submitted": submitted, "rejected": rejected, "submitRate": rate},
        )
    return result


# ───────── 4. 考试成绩（exam） ─────────
async def _exam(
    session: AsyncSession, teacher_ids: set[UUID], start: date, end: date
) -> dict[UUID, SourceResult]:
    """按「平均得分率 + 及格率 + 优秀率」加权。

    口径：只取已发布成绩单（`edu_exam_score_sheet.status_code = 'published'`）且
    发布时间落在窗口内；缺考（`is_absent`）与空分不计入平均分，只在说明里体现条数。
    """
    start_ts, end_ts = _window(start, end)
    rows = (
        await session.exec(
            select(
                EduScoreSheet.teacher_id,
                EduScoreSheet.full_score,
                EduScore.score_value,
                EduScore.is_absent,
            )
            .join(EduScore, EduScore.sheet_id == EduScoreSheet.id)
            .where(
                EduScoreSheet.teacher_id.in_(teacher_ids),
                EduScoreSheet.status_code == "published",
                EduScoreSheet.published_at.is_not(None),
                EduScoreSheet.published_at >= start_ts,
                EduScoreSheet.published_at < end_ts,
            )
        )
    ).all()
    tallies: dict[UUID, dict[str, float]] = {}
    for teacher_id, full_score, score_value, is_absent in rows:
        if teacher_id is None:
            continue
        bucket = tallies.setdefault(
            _key(teacher_id), {"count": 0.0, "scored": 0.0, "ratio": 0.0, "pass": 0.0, "excellent": 0.0}
        )
        bucket["count"] += 1
        if is_absent or score_value is None:
            continue
        full = float(full_score) or 100.0
        ratio = float(score_value) / full
        bucket["scored"] += 1
        bucket["ratio"] += ratio
        if ratio >= 0.6:
            bucket["pass"] += 1
        if ratio >= 0.85:
            bucket["excellent"] += 1
    result: dict[UUID, SourceResult] = {}
    for teacher_id, bucket in tallies.items():
        scored = bucket["scored"]
        if scored <= 0:
            continue
        # 平均分与及格/优秀率以「有分数的记录」为分母；缺考只在说明里体现总量。
        average_ratio = bucket["ratio"] / scored
        pass_rate = bucket["pass"] / scored
        excellent_rate = bucket["excellent"] / scored
        score = _clamp(_round(100 * (0.5 * average_ratio + 0.35 * pass_rate + 0.15 * excellent_rate)))
        absent = int(bucket["count"] - scored)
        result[teacher_id] = SourceResult(
            score=score,
            sample_size=int(bucket["count"]),
            summary=(
                f"覆盖 {int(bucket['count'])} 条成绩（缺考 {absent} 条），平均得分率 {_round(average_ratio * 100)}%，"
                f"及格率 {_round(pass_rate * 100)}%，优秀率 {_round(excellent_rate * 100)}%。"
            ),
            detail={
                "averageRate": _round(average_ratio * 100),
                "passRate": _round(pass_rate * 100),
                "excellentRate": _round(excellent_rate * 100),
                "absentCount": absent,
            },
        )
    return result


# ───────── 5. 作业收集与抽检（homework） ─────────
async def _homework(
    session: AsyncSession, teacher_ids: set[UUID], start: date, end: date
) -> dict[UUID, SourceResult]:
    """按「学生提交率 70% + 教师批阅率 30%」折算。

    口径：任务 `status_code in ('published','closed')` 且 `published_at` 落在窗口内，
    以 `edu_homework_recipient`（发布时冻结的学生名单）为分母。
    """
    start_ts, end_ts = _window(start, end)
    rows = (
        await session.exec(
            select(EduHomeworkTask.teacher_id, EduHomeworkRecipient.status_code, func.count())
            .join(EduHomeworkRecipient, EduHomeworkRecipient.task_id == EduHomeworkTask.id)
            .where(
                EduHomeworkTask.teacher_id.in_(teacher_ids),
                EduHomeworkTask.status_code.in_(["published", "closed"]),
                EduHomeworkTask.published_at >= start_ts,
                EduHomeworkTask.published_at < end_ts,
                *alive(EduHomeworkTask),
            )
            .group_by(EduHomeworkTask.teacher_id, EduHomeworkRecipient.status_code)
        )
    ).all()
    tally: dict[UUID, dict[str, int]] = {}
    for teacher_id, status_code, count in rows:
        bucket = tally.setdefault(_key(teacher_id), {})
        bucket[str(status_code)] = bucket.get(str(status_code), 0) + int(count)
    result: dict[UUID, SourceResult] = {}
    for teacher_id, bucket in tally.items():
        total = sum(bucket.values())
        if total <= 0:
            continue
        submitted = bucket.get("submitted", 0) + bucket.get("reviewed", 0)
        reviewed = bucket.get("reviewed", 0)
        submit_rate = submitted / total
        review_rate = reviewed / total
        score = _clamp(_round(100 * (0.7 * submit_rate + 0.3 * review_rate)))
        result[teacher_id] = SourceResult(
            score=score,
            sample_size=total,
            summary=(
                f"应交作业 {total} 份，提交率 {_round(submit_rate * 100)}%，"
                f"批阅率 {_round(review_rate * 100)}%。"
            ),
            detail={"submitRate": _round(submit_rate * 100), "reviewRate": _round(review_rate * 100)},
        )
    return result


# ───────── 6. 教师考勤 / 坐班（attendance） ─────────
async def collect_attendance(
    session: AsyncSession, *, teacher_ids: set[UUID], start: date, end: date
) -> dict[UUID, SourceResult]:
    """按坐班日汇总（`edu_att_duty_daily`）折算考勤分。

    只读日汇总、不重算（重算是坐班模块自己的职责），因此评估结果与坐班页面看到的一致。
    出勤率 = 正常在岗天数 / 已登记天数；再按迟到、早退、请假、未到岗扣分。
    """
    if not teacher_ids:
        return {}
    rows = (
        await session.exec(
            select(
                EduDutyDaily.teacher_id,
                EduDutyDaily.status_code,
                EduDutyDaily.exception_type_code,
                func.count(),
            )
            .where(
                EduDutyDaily.teacher_id.in_(teacher_ids),
                EduDutyDaily.duty_date >= start,
                EduDutyDaily.duty_date <= end,
                EduDutyDaily.deleted_at.is_(None),
            )
            .group_by(EduDutyDaily.teacher_id, EduDutyDaily.status_code, EduDutyDaily.exception_type_code)
        )
    ).all()
    tally: dict[UUID, dict[str, int]] = {}
    for teacher_id, status_code, exception_code, count in rows:
        bucket = tally.setdefault(_key(teacher_id), {})
        key = str(status_code)
        bucket[key] = bucket.get(key, 0) + int(count)
        if key == "exempt" and str(exception_code) == "leave":
            bucket["__leave__"] = bucket.get("__leave__", 0) + int(count)
    result: dict[UUID, SourceResult] = {}
    for teacher_id, bucket in tally.items():
        total = sum(value for key, value in bucket.items() if not key.startswith("__"))
        if total <= 0:
            continue
        normal = bucket.get("on_duty", 0) + bucket.get("finished", 0)
        late = bucket.get("late", 0)
        early_leave = bucket.get("early_leave", 0)
        absent = bucket.get("absent", 0)
        leave_days = bucket.get("__leave__", 0)
        rate = _round(normal * 100 / total)
        score = _clamp(_round(rate - late * 1.2 - early_leave * 1.5 - leave_days * 0.5 - absent * 6.0))
        result[teacher_id] = SourceResult(
            score=score,
            sample_size=total,
            summary=(
                f"已登记 {total} 天，出勤率 {rate}%，迟到 {late} 次，早退 {early_leave} 次，"
                f"请假 {leave_days} 天，未到岗 {absent} 次。"
            ),
            detail={
                "attendanceRate": rate,
                "lateCount": late,
                "earlyLeaveCount": early_leave,
                "leaveDays": leave_days,
                "absentCount": absent,
                "registeredDays": total,
            },
        )
    return result


# ───────── 7. 就业贡献（employment，绩效辅助） ─────────
async def collect_employment(
    session: AsyncSession, *, teacher_ids: set[UUID], start: date, end: date
) -> dict[UUID, SourceResult]:
    """按教师所带毕业班的就业率折算（仅适用于班主任 / 就业指导教师）。

    口径与就业升学统计一致：`EMPLOYED_TYPES`（就业 + 灵活就业 + 自主创业）计入分子。
    只取教师在窗口内有任期（`valid_to is null` 或与窗口重叠）的班主任班级；
    取不到班级时返回 `applicable=False`，评估里该指标不适用（按剩余权重折算）。
    """
    if not teacher_ids:
        return {}
    class_rows = (
        await session.exec(
            select(EduClassHeadTeacher.teacher_id, EduClassHeadTeacher.class_id)
            .where(
                EduClassHeadTeacher.teacher_id.in_(teacher_ids),
                EduClassHeadTeacher.valid_from <= end,
                (EduClassHeadTeacher.valid_to.is_(None)) | (EduClassHeadTeacher.valid_to >= start),
            )
        )
    ).all()
    classes_of: dict[UUID, set[UUID]] = {}
    for teacher_id, class_id in class_rows:
        classes_of.setdefault(_key(teacher_id), set()).add(class_id)
    all_classes = {class_id for items in classes_of.values() for class_id in items}
    destinations: dict[UUID, dict[str, int]] = {}
    if all_classes:
        rows = (
            await session.exec(
                select(EduStudentEmployment.class_id, EduStudentEmployment.destination_type_code, func.count())
                .where(
                    EduStudentEmployment.class_id.in_(all_classes),
                    EduStudentEmployment.deleted_at.is_(None),
                )
                .group_by(EduStudentEmployment.class_id, EduStudentEmployment.destination_type_code)
            )
        ).all()
        for class_id, destination, count in rows:
            bucket = destinations.setdefault(class_id, {})
            bucket[str(destination or "")] = bucket.get(str(destination or ""), 0) + int(count)
    result: dict[UUID, SourceResult] = {}
    for teacher_id, class_ids in classes_of.items():
        total = 0
        employed = 0
        for class_id in class_ids:
            for destination, count in destinations.get(class_id, {}).items():
                total += count
                if destination in EMPLOYED_TYPES:
                    employed += count
        if total <= 0:
            continue
        rate = _round(employed * 100 / total)
        result[teacher_id] = SourceResult(
            score=_clamp(rate),
            sample_size=total,
            summary=f"所带班级毕业生 {total} 人，已就业 {employed} 人，就业率 {rate}%。",
            detail={
                "applicable": True,
                "graduateCount": total,
                "employedCount": employed,
                "employmentRate": rate,
            },
        )
    return result


async def collect(
    session: AsyncSession,
    *,
    teacher_ids: set[UUID],
    start: date,
    end: date,
) -> dict[UUID, dict[str, SourceResult]]:
    """一次取全部指标：`{teacher_id: {metric_key: SourceResult}}`。

    只返回**确有数据**的指标；取不到数据的教师/指标不会出现在结果里，
    由调用方按"缺失"处理（评估记录里体现为指标为空、完整度下降）。
    """
    if not teacher_ids:
        return {}
    buckets: dict[str, dict[UUID, SourceResult]] = {
        METRIC_CLASSROOM: await _classroom(session, teacher_ids, start, end),
        METRIC_SATISFACTION: await _satisfaction(session, teacher_ids, start, end),
        METRIC_LESSON_PLAN: await _lesson_plan(session, teacher_ids, start, end),
        METRIC_EXAM: await _exam(session, teacher_ids, start, end),
        METRIC_HOMEWORK: await _homework(session, teacher_ids, start, end),
        METRIC_ATTENDANCE: await collect_attendance(session, teacher_ids=teacher_ids, start=start, end=end),
        METRIC_EMPLOYMENT: await collect_employment(session, teacher_ids=teacher_ids, start=start, end=end),
    }
    result: dict[UUID, dict[str, SourceResult]] = {}
    for metric_key, bucket in buckets.items():
        for teacher_id, value in bucket.items():
            result.setdefault(teacher_id, {})[metric_key] = value
    return result
