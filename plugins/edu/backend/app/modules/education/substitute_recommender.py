"""代课推荐：同班同科目、同班、同年级同科目、跨年级同科目、其他空闲教师五批排序。

课程能力仅用于标签，不能缩小候选；排除停任、冲突、不可排时间及已批准请假。
不调用外部模型。score 字段仅保留旧接口兼容，排序以 priority_group 为准。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID

from app.core.exceptions import AppException

# 打分权重（合计 100）
SCORE_CAPABILITY_PRIMARY = 50
SCORE_CAPABILITY_OTHER = 40
SCORE_SLOT_FREE = 30
SCORE_ALREADY_TEACHING = 10
SCORE_PREFERRED = 5
SCORE_LIGHT_LOAD_MAX = 5
LOAD_PENALTY_PER_PERIOD = Decimal("1.5")

CAPABILITY_POINTS = {
    "primary": SCORE_CAPABILITY_PRIMARY,
    "qualified": SCORE_CAPABILITY_OTHER,
    "substitute": SCORE_CAPABILITY_OTHER,
}

# 排除原因（回给前端，便于教务科理解「为什么没推荐他」）
REASON_NO_CAPABILITY = "不具备该课程授课能力"
REASON_SLOT_BUSY = "该时段已有课程"
REASON_UNAVAILABLE = "该时段已登记为不可排时间"
REASON_ONLINE_UNABLE = "不满足线上联班授课要求"
REASON_INACTIVE = "已离职或不在任"


@dataclass(slots=True)
class SubstituteCandidate:
    """一位候选代课教师及其可解释的评分明细。"""

    teacher_id: UUID
    teacher_name: str
    score: int
    reasons: list[str] = field(default_factory=list)
    busy_period_count: int = 0
    priority_group: int = 5
    tags: list[str] = field(default_factory=list)
    is_same_grade: bool = False

    def as_dict(self) -> dict[str, Any]:
        return {
            "teacher_id": str(self.teacher_id),
            "teacher_name": self.teacher_name,
            "score": self.score,
            "reasons": self.reasons,
            "busy_period_count": self.busy_period_count,
            "priority_group": self.priority_group,
            "tags": self.tags,
        }


@dataclass(slots=True)
class ExcludedTeacher:
    """被排除的教师与原因（不是错误信息，是给教务科看的解释）。"""

    teacher_id: UUID
    teacher_name: str
    reason: str

    def as_dict(self) -> dict[str, Any]:
        return {
            "teacher_id": str(self.teacher_id),
            "teacher_name": self.teacher_name,
            "reason": self.reason,
        }


def occurrence_dates(entry, term, start: date, end: date):
    """把「每周固定」的课表条目展开成区间内的实际上课日期（单双周过滤）。

    与 ``lesson_plan_service._occurrence_dates`` 同一口径（含跨学期截断）。
    """
    current = max(start, term.start_date)
    finish = min(end, term.end_date)
    current += timedelta(days=(entry.weekday - current.isoweekday()) % 7)
    while current <= finish:
        week_no = ((current - term.start_date).days // 7) + 1
        pattern = entry.week_pattern_code or "every"
        pattern_ok = (
            pattern == "every"
            or (pattern == "odd" and week_no % 2 == 1)
            or (pattern == "even" and week_no % 2 == 0)
        )
        if pattern_ok:
            yield current
        current += timedelta(days=7)


def slot_ids(entry, context) -> list[UUID]:
    """课表条目 → 实际占用的节次 id 列表（处理连排）。"""
    slots = sorted(
        (item for item in context.slots.values() if item.is_schedulable),
        key=lambda item: (item.sort_no, str(item.id)),
    )
    start = next((i for i, item in enumerate(slots) if item.id == entry.start_slot_id), None)
    if start is None:
        return []
    return [row.id for row in slots[start : start + int(entry.consecutive_periods or 1)]]


def teacher_busy_periods(
    teacher_id: UUID,
    day: date,
    entries,
    context,
    *,
    exclude_entry_ids: set[UUID] | None = None,
) -> set[UUID]:
    """某教师某天已占用的节次集合（撞课检测）。"""
    skip = exclude_entry_ids or set()
    weekday = day.isoweekday()
    busy: set[UUID] = set()
    for entry in entries:
        if entry.id in skip or entry.weekday != weekday:
            continue
        teachers=getattr(entry,'actual_teacher_ids',None)
        if teachers is None:teachers={context.lead_of(entry.offering_id),context.assistant_of(entry.offering_id)}
        if teacher_id not in teachers:
            continue
        busy.update(slot_ids(entry, context))
    return busy


def teacher_unavailable_slots(teacher_id: UUID, day: date, context) -> set[UUID]:
    """某教师某天登记为「不可排」的时间段。"""
    weekday = day.isoweekday()
    return {
        row.time_slot_id
        for row in context.unavailable
        if row.teacher_id == teacher_id and row.weekday == weekday
    }


def score_candidate(
    *,
    teacher_id: UUID,
    capability_code: str | None,
    is_preferred: bool,
    is_already_teacher: bool,
    busy_period_count: int,
) -> tuple[int, list[str]]:
    """单个候选的评分（纯函数，便于测试）。返回 ``(分数, 理由列表)``。"""
    score = CAPABILITY_POINTS.get(capability_code or "", 0)
    reasons = [f"具备该课程能力（{capability_code or 'unknown'}）"]
    score += SCORE_SLOT_FREE
    reasons.append("该时段无排课")
    if is_already_teacher:
        score += SCORE_ALREADY_TEACHING
        reasons.append("本来就是该课教师")
    if is_preferred:
        score += SCORE_PREFERRED
        reasons.append("标记为优先安排")
    if busy_period_count:
        load = int(max(Decimal(0), SCORE_LIGHT_LOAD_MAX - LOAD_PENALTY_PER_PERIOD * busy_period_count))
        score += load
        reasons.append(f"当天已排 {busy_period_count} 节")
    return score, reasons


def rank_candidates(
    *,
    entry,
    day: date,
    context,
    exclude_teacher_id: UUID,
    course_teacher_ids: set[UUID],
    capability_map: dict[UUID, tuple[str | None, bool]],
    profiles: dict[UUID, Any],
    require_online: bool,
    online_class_count: int,
    entries,
    teacher_assignments: dict | None = None,
    unavailable_teacher_ids: set | None = None,
) -> tuple[list[SubstituteCandidate], list[ExcludedTeacher]]:
    """对某节课次（某天）产出排序后的代课候选 + 被排除名单。

    ``capability_map``：``{teacher_id: (capability_code, is_preferred)}``，
    即 ``edu_sched_teacher_course`` 里登记的该课程能力。
    """
    occupied = set(slot_ids(entry, context))
    candidates: list[SubstituteCandidate] = []
    excluded: list[ExcludedTeacher] = []

    offering = context.offerings.get(entry.offering_id)
    target_class = context.classes.get(offering.class_id) if offering else None
    assignments = teacher_assignments or {}
    for teacher_id, teacher in context.teachers.items():
        capability, preferred = capability_map.get(teacher_id, (None, False))
        if teacher_id == exclude_teacher_id:
            continue
        name = context.teacher_name(teacher_id) or (teacher.teacher_no if teacher else "")
        if teacher is None or not teacher.is_active:
            excluded.append(ExcludedTeacher(teacher_id, name, REASON_INACTIVE))
            continue
        if teacher_id in (unavailable_teacher_ids or set()):
            excluded.append(ExcludedTeacher(teacher_id, name, "该时段已批准请假"))
            continue

        unavailable = teacher_unavailable_slots(teacher_id, day, context)
        if slots_overlap(occupied, unavailable, context):
            excluded.append(ExcludedTeacher(teacher_id, name, REASON_UNAVAILABLE))
            continue

        busy = teacher_busy_periods(teacher_id, day, entries, context)
        if slots_overlap(occupied, busy, context):
            excluded.append(ExcludedTeacher(teacher_id, name, REASON_SLOT_BUSY))
            continue

        score, reasons = score_candidate(
            teacher_id=teacher_id,
            capability_code=capability,
            is_preferred=preferred,
            is_already_teacher=teacher_id in course_teacher_ids,
            busy_period_count=len(busy),
        )
        candidates.append(
            SubstituteCandidate(
                teacher_id=teacher_id,
                teacher_name=name,
                score=score,
                reasons=reasons,
                busy_period_count=len(busy),
            )
        )
        links = assignments.get(teacher_id, [])
        is_head_teacher = (getattr(context, "head_teachers", {}) or {}).get(
            getattr(offering, "class_id", None)) == teacher_id
        same_class = is_head_teacher or any(c == getattr(offering, "class_id", None) for c, _, _ in links)
        same_subject = any(course == getattr(offering, "course_id", None) for _, course, _ in links)
        cohort = getattr(target_class, "cohort", None)
        same_grade = same_class or (cohort is not None and any(year == cohort for _, _, year in links))
        # 标签与优先级使用同一口径：实际任课或已登记该课程能力均为“同课程”。
        same_course = same_subject or bool(capability)
        candidate = candidates[-1]
        candidate.priority_group = (1 if same_class and same_course else 2 if same_class else
                                    3 if same_grade and same_course else 4 if same_course else 5)
        candidate.is_same_grade = same_grade
        candidate.tags = (["同课程"] if same_course else []) + (
            ["同班级"] if same_class else ["同年级"] if same_grade else ["跨年级"] if same_subject else [])
        if is_head_teacher:
            candidate.tags.append("本班班主任")
        if not candidate.tags:
            candidate.tags = ["其他空闲教师"]
        candidate.reasons = list(candidate.tags)

    # 同分时按当日已排课时少者优先，再按工号稳定排序（避免推荐顺序抖动）
    candidates.sort(key=lambda item: (item.priority_group, not item.is_same_grade, item.busy_period_count,
        getattr(context.teachers[item.teacher_id], "teacher_no", ""), str(item.teacher_id)))
    return candidates, excluded


def slots_overlap(left, right, context):
    """按钟点判断占用，不假定不同节次ID的时间互不重叠。"""
    if set(left) & set(right):
        return True
    for a in left:
        for b in right:
            x, y = context.slots.get(a), context.slots.get(b)
            if (x and y and getattr(x, "start_time", None) and getattr(x, "end_time", None)
                    and getattr(y, "start_time", None) and getattr(y, "end_time", None)
                    and x.start_time < y.end_time and y.start_time < x.end_time):
                return True
    return False


def build_recommendation_payload(candidates, excluded, *, entry_label: str) -> dict[str, Any]:
    """推荐结果的下发结构：候选 + 被排除名单 + 无解时的建议。"""
    return {
        "entry_label": entry_label,
        "candidates": [item.as_dict() for item in candidates],
        "excluded": [item.as_dict() for item in excluded],
        "has_candidate": bool(candidates),
        # 需求原文「无法安排代课时自动改自习」——把这条建议直接给前端
        "suggestion": None if candidates else "没有可代课教师，建议改自习",
    }


def ensure_assignable(entry, substitute_teacher_id: UUID | None, arrange_code: str) -> None:
    """代课安排的取值校验（服务层调用）。"""
    if arrange_code == "substitute" and substitute_teacher_id is None:
        raise AppException("选择代课时必须指定代课教师")
    if arrange_code != "substitute" and substitute_teacher_id is not None:
        raise AppException("只有代课方式才能指定代课教师")


__all__ = [
    "CAPABILITY_POINTS",
    "ExcludedTeacher",
    "REASON_INACTIVE",
    "REASON_NO_CAPABILITY",
    "REASON_ONLINE_UNABLE",
    "REASON_SLOT_BUSY",
    "REASON_UNAVAILABLE",
    "SubstituteCandidate",
    "build_recommendation_payload",
    "ensure_assignable",
    "occurrence_dates",
    "rank_candidates",
    "score_candidate",
    "slot_ids",
    "teacher_busy_periods",
    "teacher_unavailable_slots",
]
