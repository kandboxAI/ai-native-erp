"""教学常规考核建议及教务最终核分，均限定到可访问的教师。"""

from calendar import monthrange
from decimal import Decimal, ROUND_HALF_UP

from app.auth.scope_filters import ensure_org_access
from app.core.exceptions import AppException
from app.framework.datetime_local import local_now
from app.framework.db.session import get_session_context

from . import portrait_overview_repository as overview_repo
from . import teaching_assessment_repository as repo
from .portrait_overview_service import target_teacher
from .teaching_assessment_schemas import AssessmentEvidence, AssessmentScores

ASSESS_PERMISSION = "education:portrait:teaching-assessment"
RULE_KEY = "teaching_routine_month_v1"
HALF = Decimal("0.5")


async def _target(session, user, teacher_id):
    if ASSESS_PERMISSION not in user.permissions:
        raise AppException("无权查看或核定教学常规考核", 403)
    teacher = await target_teacher(session, user, teacher_id)
    if await overview_repo.teacher_for_user(session, user, teacher.id, permission=ASSESS_PERMISSION) is None:
        raise AppException("教师不存在或不在可考核范围内", 404)
    ensure_org_access(user, teacher.org_id, ASSESS_PERMISSION)
    return teacher


def _check_month(month):
    if month.day != 1 or month > local_now().date().replace(day=1):
        raise AppException("请选择本月或以前的考核月份", 422)


async def _references(session, teacher, month):
    end = month.replace(day=monthrange(month.year, month.month)[1])
    counts = await overview_repo.lesson_plan_statistics_between(session, teacher, month, end)
    due_counts = await overview_repo.lesson_plan_statistics_between(session, teacher, month, end, due_at=local_now())
    average, count = await overview_repo.classroom_statistics_between(session, teacher, month, end)
    return {
        "lesson_plan_expected": sum(counts.values()),
        "lesson_plan_submitted": counts.get("submitted", 0),
        "lesson_plan_due_expected": sum(due_counts.values()),
        "lesson_plan_due_submitted": due_counts.get("submitted", 0),
        "classroom_evaluation_count": count,
        "classroom_evaluation_average": float(average) if average is not None else None,
    }


def _completion_band(completed, required):
    for threshold, points in ((40, 2), (60, 3)):
        if completed * 100 < required * threshold:
            return points
    return 4


def _preparation(evidence, references):
    if evidence is None:
        required = references["lesson_plan_due_expected"]
        if not required:
            return None
        completed = references["lesson_plan_due_submitted"]
        return _completion_band(completed, required), "参考已截止教案任务的提交量，请核对制度规定数量、实际完成量和质量"
    if evidence.missing_in_class:
        return 0, "核实无教案上课，建议 0 分"
    required = evidence.required_count
    if required is None:
        if not evidence.ghostwritten and not evidence.poor_quality and not evidence.progress_violations:
            return None
        # 缺少完成量时只给出参考上限，教务可结合其他扣分项核定。
        points = 5
        source = "仅按已填负面情形给出建议上限"
    else:
        completed = evidence.completed_count
        points = _completion_band(completed, required)
        source = "按教务核对的数量、质量和进度"
        if completed >= required and evidence.meets_a_requirements and not (
            evidence.ghostwritten or evidence.poor_quality or evidence.progress_violations
        ):
            points = 5
    if evidence.ghostwritten:
        points = min(points, 3)
    elif evidence.poor_quality:
        points = min(points, 4)
    return max(0, points - evidence.progress_violations), source


def recommend(evidence: AssessmentEvidence, references: dict) -> dict:
    suggestions = {}

    def set_score(key, points, source):
        suggestions[key] = {"score": float(points), "source": source}

    if evidence.ethics is not None:
        record = evidence.ethics
        points = 0 if record.has_illegal_conduct else max(0, 5 - HALF * (record.violations + record.unfinished_assignments))
        set_score("ethics_score", points, "按核实的师德违规及工作安排记录扣分")
    if evidence.moral_education_violations is not None:
        set_score("moral_education_score", max(0, 5 - HALF * evidence.moral_education_violations), "首问责任未落实每次扣 0.5 分")
    if evidence.planning is not None:
        record = evidence.planning
        set_score("planning_score", max(0, 2 - HALF * record.late_or_unqualified - record.missing_over_one_week), "迟交或不合格每次扣 0.5 分，超过一周未交每项扣 1 分")
    preparation = _preparation(evidence.preparation, references)
    if preparation is not None:
        set_score("preparation_score", *preparation)
    if evidence.assignment_grade is not None:
        set_score("assignment_score", {"A": 5, "B": 4, "C": 3, "D": 2}[evidence.assignment_grade], "按教务选定的作业批改等次")
    if evidence.research is not None:
        set_score("research_score", min(3, evidence.research.sharing_points + evidence.research.demonstration_points), "按已核实的教研活动加分，最高 3 分")
    if evidence.feedback_percentage is not None:
        points = (evidence.feedback_percentage / 10).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        set_score("feedback_score", points, "10 × 教学反馈测评得分率")
    return {"references": references, "suggestions": suggestions}


def _record(row):
    if row is None:
        return None
    return {
        "evaluation_month": row.evaluation_month, "version_no": row.version_no, "rule_key": row.rule_key,
        "total_score": row.total_score, "scores": {key: getattr(row, key) for key in AssessmentScores.model_fields},
        "evidence": row.evidence_snapshot, "recommendation": row.recommendation_snapshot,
        "note": row.note, "updated_at": row.updated_at,
    }


async def detail(user, teacher_id, month):
    _check_month(month)
    async with get_session_context() as session:
        teacher = await _target(session, user, teacher_id)
        row = await repo.get_record(session, teacher, month)
        history = await repo.history(session, teacher)
        reference = await _references(session, teacher, month)
    return {
        "record": _record(row),
        "history": [{"evaluation_month": date, "total_score": score, "updated_at": updated} for date, score, updated in history],
        "recommendation": recommend(AssessmentEvidence(), reference),
    }


async def list_records(user, query):
    from .portrait_overview_service import check_access
    check_access(user)
    if ASSESS_PERMISSION not in user.permissions:
        raise AppException("无权查看教学常规考核", 403)
    from app.auth.dependencies import require_plugin_enabled
    await require_plugin_enabled('edu')(user)
    month = query.evaluation_month or local_now().date().replace(day=1)
    _check_month(month)
    async with get_session_context() as session:
        rows, total = await repo.list_records(session, user, query, month)
    return {"items": [{"teacher_id": row.teacher_id, "teacher_name": name,
                       "evaluation_month": row.evaluation_month, "total_score": row.total_score,
                       "scores": {key: getattr(row, key) for key in AssessmentScores.model_fields}}
                      for row, name in rows], "total": total, "page": query.page, "page_size": query.page_size}


async def preview(user, teacher_id, payload):
    _check_month(payload.evaluation_month)
    async with get_session_context() as session:
        teacher = await _target(session, user, teacher_id)
        reference = await _references(session, teacher, payload.evaluation_month)
    return recommend(payload.evidence, reference)


async def save(user, teacher_id, payload):
    _check_month(payload.evaluation_month)
    async with get_session_context() as session:
        teacher = await _target(session, user, teacher_id)
        reference = await _references(session, teacher, payload.evaluation_month)
        row = await repo.save_record(session, teacher, payload.evaluation_month, payload.version_no, user.user_id, {
            **payload.scores.model_dump(), "total_score": payload.scores.total, "rule_key": RULE_KEY,
            "evidence_snapshot": payload.evidence.model_dump(mode="json"),
            "recommendation_snapshot": recommend(payload.evidence, reference), "note": payload.note.strip(),
        })
        if row is None:
            raise AppException("该月份考核记录已被更新，请重新加载后再保存", 409)
        result = _record(row)
        await session.commit()
    return result
