"""成绩、听评课、满意度调查的演示数据（可重复执行）。

在教务基础演示数据（demo_seed_core，同一事务中先运行）之后执行：按编号查找教务基础建好的学期、班级、课程、
开课计划、课表与学生；优先使用约定编号，找不到时取当前学期中第一个可用的数据；仍然没有就跳过对应部分。
已存在的演示单据（按单号 / 任务号 / 月份 + 班级）不会重复创建。

学生演示（STU20250001）另有一场已发布测评、六门不同科目各一条成绩，供学生画像分析下一步建议。
"""

from __future__ import annotations

import logging
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import delete as sa_delete
from sqlmodel import select

from app.framework.datetime_local import LOCAL_TIMEZONE, local_now
from app.modules.masterdata.models import MdPerson

from .evaluation_support import alive, overlaps
from .grade_models import EduExam, EduScore, EduScoreHistory, EduScoreItemConfig, EduScoreItemValue, EduScoreSheet
from .grade_service import DEFAULT_SCORE_ITEMS, GradeService
from .lesson_evaluation_models import (
    EduLessonEvaluationAssignment,
    EduLessonEvaluationScore,
    EduLessonEvaluationTask,
    EduLessonEvaluationTemplate,
)
from .lesson_evaluation_service import DEFAULT_TEMPLATE_NAME, LessonEvaluationService
from .lesson_evaluation_repository import lesson_evaluation_repository
from .models import (
    EduClass,
    EduClassMember,
    EduCourse,
    EduCourseOffering,
    EduOfferingTeacher,
    EduScheduleEntry,
    EduSchedulePlan,
    EduStudent,
    EduTeacher,
    EduTerm,
    EduTimeSlot,
)
from .satisfaction_models import EduSurvey, EduSurveyAnswer, EduSurveyItem, EduSurveyParticipant, EduSurveySubmission
from .tenant_setup_evaluation import setup_tenant

logger = logging.getLogger(__name__)

PREFERRED_CLASS_NOS = ["2024-CBEC-01", "2025-CBEC-01", "2026-EC-01"]
PREFERRED_OFFERING_NOS = ["CHN-CBEC24-01", "MATH-CBEC24-01", "MATH-CBEC25-01", "ENG-EC26-01"]
DEMO_SCORES = [Decimal("92.5"), Decimal("86.0"), Decimal("78.5"), Decimal("63.0"), Decimal("58.0"), Decimal("74.0")]
ITEM_SCORES = {
    "partial": {"objective": 13, "content": 16, "method": 15},
    "86": {"objective": 13, "content": 17, "method": 17, "organization": 17, "effect": 18, "quality": 4},
    "94": {"objective": 14, "content": 19, "method": 19, "organization": 19, "effect": 19, "quality": 4},
    "91": {"objective": 14, "content": 18, "method": 18, "organization": 18, "effect": 18, "quality": 5},
    "58": {"objective": 9, "content": 12, "method": 12, "organization": 11, "effect": 11, "quality": 3},
}
# 任务号、类型、任务状态、[(评课人序号, 记录状态, 评分代码)]、说明、日期偏移（相对今天，周）
TASK_SPECS: list[tuple[str, str, str, list[tuple[int, str, str | None]], str, int]] = [
    ("TP-DEMO-001", "academic_supervision", "draft", [(0, "pending_evaluation", None)], "[演示] 草稿：可编辑后下达，也可删除。", 1),
    ("TP-DEMO-002", "leadership", "pending_evaluation", [(0, "pending_evaluation", None)], "[演示] 待评课：尚未开始填写。", 1),
    ("TP-DEMO-003", "peer", "evaluating", [(1, "evaluating", "partial")], "[演示] 评课中：已保存部分评分，尚未提交。", 1),
    ("TP-DEMO-004", "academic_supervision", "pending_review", [(0, "pending_review", "86")], "[演示] 待审核：可审核通过或退回。", -1),
    ("TP-DEMO-005", "academic_supervision", "approved", [(1, "approved", "94"), (0, "approved", "91")], "[演示] 已通过：两位评课人独立评分，不计算平均分。", -2),
    ("TP-DEMO-006", "leadership", "returned", [(0, "returned", "58")], "[演示] 已退回：修改后可重新提交。", -1),
    ("TP-DEMO-007", "peer", "pending_evaluation", [(1, "pending_evaluation", None)], "[演示] 逾期：仍允许继续填写和提交。", -1),
    ("TP-DEMO-008", "academic_supervision", "voided", [(0, "voided", None)], "[演示] 已作废：仅用于展示历史状态。", -2),
]
TEXTS = (
    "教学准备充分，课堂互动自然，学生参与度较高。",
    "分层提问和课堂反馈仍可进一步细化。",
    "建议增加即时检测，并根据学生反馈动态调整教学节奏。",
)


async def _first(session, statement):
    return (await session.exec(statement)).first()


async def _current_term(session) -> EduTerm | None:
    return await _first(session, select(EduTerm).where(*alive(EduTerm)).order_by(EduTerm.is_current.desc(), EduTerm.start_date.desc()).limit(1))


async def _class_students(session, class_id, term: EduTerm) -> list[EduStudent]:
    rows = await session.exec(
        select(EduStudent)
        .join(EduClassMember, EduClassMember.student_id == EduStudent.id)
        .where(EduClassMember.class_id == class_id, *overlaps(EduClassMember, term.start_date, term.end_date), *alive(EduStudent, EduClassMember))
        .order_by(EduStudent.student_no)
    )
    result, seen = [], set()
    for row in rows.all():
        if row.id not in seen:
            seen.add(row.id)
            result.append(row)
    return result


async def _offerings(session, term: EduTerm) -> list[tuple[EduCourseOffering, EduTeacher, EduClass, EduCourse]]:
    """当前学期有任课教师的开课计划；约定编号排在前面。"""
    rows = (
        await session.exec(
            select(EduCourseOffering, EduTeacher, EduClass, EduCourse)
            .join(EduOfferingTeacher, EduOfferingTeacher.offering_id == EduCourseOffering.id)
            .join(EduTeacher, EduTeacher.id == EduOfferingTeacher.teacher_id)
            .join(EduClass, EduClass.id == EduCourseOffering.class_id)
            .join(EduCourse, EduCourse.id == EduCourseOffering.course_id)
            .where(EduCourseOffering.term_id == term.id, *alive(EduCourseOffering, EduOfferingTeacher, EduTeacher))
            .order_by(EduCourseOffering.offering_no, EduOfferingTeacher.teacher_role_code.desc())
        )
    ).all()
    seen, result = set(), []
    for offering, teacher, class_row, course in rows:
        if offering.id not in seen:
            seen.add(offering.id)
            result.append((offering, teacher, class_row, course))

    def rank(item):
        offering, _, class_row, _ = item
        if offering.offering_no in PREFERRED_OFFERING_NOS:
            return PREFERRED_OFFERING_NOS.index(offering.offering_no)
        if class_row.class_no in PREFERRED_CLASS_NOS:
            return 10 + PREFERRED_CLASS_NOS.index(class_row.class_no)
        return 100

    return sorted(result, key=rank)


# ───────── 考试与成绩 ─────────
#: 演示成绩单规格：(单号后缀, 考试类型, 状态, 来源)。
#: 一个开课计划在同一场考试下只能有一张成绩单（``sheet_by_offering_exam`` 去重），
#: 因此这里按**不同的开课计划**各造一张，状态轮转覆盖草稿 / 待审核 / 已发布 / 已退回四种可操作态。
DEMO_SHEETS: tuple[tuple[str, str, str, str], ...] = (
    ("PUBLISHED", "midterm", "published", "import"),
    ("DRAFT", "final", "draft", "manual"),
    ("REVIEW", "final", "pending_review", "manual"),
    ("RETURNED", "midterm", "returned", "manual"),
)
#: 学生演示画像成绩：最近成绩不展示考试时间，同一科目只保留一条。
#: （课程编号, 没有现成开课计划时使用的开课编号, 分数, 成绩单号后缀）
PORTRAIT_EXAM_NAME = "学生演示阶段测评"
PORTRAIT_DEMO_SCORES: tuple[tuple[str, str, Decimal, str], ...] = (
    ("PUBLIC-CHN", "CHN-CBEC24-01", Decimal("88.0"), "CHN"),
    ("PUBLIC-MATH", "MATH-CBEC24-01", Decimal("58.0"), "MATH"),
    ("PUBLIC-ENG", "ENG-CBEC24-PORTRAIT", Decimal("63.0"), "ENG"),
    ("CBEC-OPS", "OPS-J01-A", Decimal("76.0"), "OPS"),
    ("CBEC-LIVE", "LIVE-CBEC24-PORTRAIT", Decimal("83.0"), "LIVE"),
    ("EC-DATA", "DATA-CBEC24-PORTRAIT", Decimal("67.0"), "DATA"),
)
DEMO_STUDENT_NO = "STU20250001"
DEMO_CLASS_NO = "2024-CBEC-01"
#: 演示分项配置：给前几个开课计划铺「卷面 60% + 课堂表现 40%」，让分项录入列一进来就有
ITEM_CONFIG_OFFERING_LIMIT = 3
#: 分项得分占满分比例（按学生序号错开，避免整班同分）
ITEM_VALUE_RATIOS = (Decimal("0.92"), Decimal("0.81"), Decimal("0.74"), Decimal("0.66"), Decimal("0.55"))
#: 造几张成绩单（每个落在不同开课计划上）
DEMO_SHEET_LIMIT = 4


async def _seed_item_configs(session, ctx, offerings) -> None:
    """给前几个开课计划铺默认分项（卷面 60% + 课堂表现 40%），教师登录后「配置分项与占比」弹窗有既有配置可参照。"""
    for offering, _teacher, _class_row, _course in offerings[:ITEM_CONFIG_OFFERING_LIMIT]:
        exists = await _first(
            session,
            select(EduScoreItemConfig.id).where(EduScoreItemConfig.offering_id == offering.id, *alive(EduScoreItemConfig)),
        )
        if exists is not None:
            continue
        for item in DEFAULT_SCORE_ITEMS:
            session.add(
                EduScoreItemConfig(
                    org_id=offering.org_id,
                    offering_id=offering.id,
                    item_code=item["item_code"],
                    item_name=item["item_name"],
                    weight_ratio=item["weight_ratio"],
                    full_score=item["full_score"],
                    sort_no=item["sort_no"],
                    is_required=item["is_required"],
                    remark="[演示] 系统按需求 6 默认口径预置，可在「配置分项与占比」中调整",
                    created_by=ctx.admin_user_id,
                )
            )
        await session.flush()


async def _seed_grades(session, ctx, term: EduTerm, offerings) -> None:
    """按**不同开课计划**各造一张演示成绩单，状态轮转覆盖四种可操作态。

    为什么不是一个开课计划造四张：``sheet_by_offering_exam`` 保证「同一开课计划 + 同一考试」
    只能一张成绩单，所以必须换开课计划才能铺出多种状态。已有单据按单号幂等跳过。
    """
    from .grade_repository import grade_repository

    # 按顺序取若干有在班学生的开课计划，一一对应 DEMO_SHEETS 的四种状态
    targets: list[tuple] = []
    for offering, teacher, class_row, _course in offerings:
        if len(targets) >= DEMO_SHEET_LIMIT:
            break
        students = await _class_students(session, class_row.id, term)
        if not students:
            continue
        suffix, exam_code, status, source = DEMO_SHEETS[len(targets)]
        configs = (await grade_repository.item_configs(session, [offering.id])).get(offering.id, [])
        targets.append((offering, teacher, students, suffix, exam_code, status, source, configs))

    if not targets:
        logger.info("demo grades skipped: no offering with students")
        return

    # 期中/期末各建一场考试，多个开课计划共用同一场考试
    exams: dict[str, EduExam] = {}
    for _offering, _teacher, _students, _suffix, exam_code, _status, _source, _configs in targets:
        if exam_code in exams:
            continue
        name = f"{term.term_name}{'期中' if exam_code == 'midterm' else '期末'}考试"
        exam = await _first(session, select(EduExam).where(EduExam.term_id == term.id, EduExam.exam_name == name, *alive(EduExam)))
        if exam is None:
            exam = EduExam(
                org_id=_offering.org_id, term_id=term.id, exam_type_code=exam_code,
                exam_name=name, scope_code="school", created_by=ctx.admin_user_id,
            )
            session.add(exam)
            await session.flush()
        exams[exam_code] = exam

    rules = await grade_repository.level_rules(session, None, local_now().date())
    now = local_now()
    for offering, teacher, students, suffix, exam_code, status, source, configs in targets:
        sheet_no = f"CJ-DEMO-{suffix}"
        exam = exams[exam_code]
        exists = await _first(
            session,
            select(EduScoreSheet.id).where(
                (EduScoreSheet.sheet_no == sheet_no)
                | ((EduScoreSheet.offering_id == offering.id) & (EduScoreSheet.exam_id == exam.id))
            ),
        )
        if exists is not None:
            continue
        sheet = EduScoreSheet(
            org_id=offering.org_id,
            sheet_no=sheet_no,
            offering_id=offering.id,
            exam_id=exam.id,
            teacher_id=teacher.id,
            full_score=Decimal("100"),
            source_code=source,
            status_code=status,
            submitted_at=now - timedelta(days=2) if status in {"pending_review", "published"} else None,
            published_at=now - timedelta(days=1) if status == "published" else None,
            created_by=ctx.admin_user_id,
        )
        session.add(sheet)
        await session.flush()
        # 草稿单留空一半，方便直接在页面上试录；其余状态给足分项得分
        for index, student in enumerate(students):
            value = DEMO_SCORES[index % len(DEMO_SCORES)]
            if status == "draft" and index % 2 == 0:
                value = None
            score = EduScore(
                org_id=sheet.org_id,
                sheet_id=sheet.id,
                student_id=student.id,
                score_value=value,
                score_level_code=GradeService._level(value, sheet.full_score, rules) if status == "published" else None,
                created_by=ctx.admin_user_id,
            )
            session.add(score)
            await session.flush()
            if value is None:
                continue
            # 分项得分：反推到「按占比加权合成后正好等于总分」
            for config in configs:
                weight = Decimal(config.weight_ratio) / Decimal("100")
                if weight <= 0:
                    continue
                ratio = ITEM_VALUE_RATIOS[index % len(ITEM_VALUE_RATIOS)]
                session.add(
                    EduScoreItemValue(
                        org_id=sheet.org_id,
                        score_id=score.id,
                        item_config_id=config.id,
                        item_name_snapshot=config.item_name,
                        item_value=(value * weight / ratio).quantize(Decimal("0.1")),
                        created_by=ctx.admin_user_id,
                    )
                )
        await session.flush()


async def _delete_scores(session, score_ids: list) -> None:
    """删除演示成绩及其分项、历史。子表必须先落库，不能依赖无 relationship 的 ORM flush 排序。"""
    if not score_ids:
        return
    ids = [item[0] if isinstance(item, tuple) else item for item in score_ids]
    await session.exec(sa_delete(EduScoreItemValue).where(EduScoreItemValue.score_id.in_(ids)))
    await session.exec(sa_delete(EduScoreHistory).where(EduScoreHistory.score_id.in_(ids)))
    await session.exec(sa_delete(EduScore).where(EduScore.id.in_(ids)))
    await session.flush()


async def _seed_portrait_grades(session, ctx, term: EduTerm, offerings) -> None:
    """给学生演示补六门不同科目的已发布成绩。同一科目只留一条，避免最近成绩里重复出现语文。"""
    from .grade_repository import grade_repository

    student = await _first(session, select(EduStudent).where(EduStudent.student_no == DEMO_STUDENT_NO, *alive(EduStudent)))
    klass = await _first(session, select(EduClass).where(EduClass.class_no == DEMO_CLASS_NO, *alive(EduClass)))
    if student is None or klass is None:
        logger.info("demo portrait grades skipped: demo student or class not found")
        return

    teacher = next((row[1] for row in offerings if row[2].id == klass.id), None)
    if teacher is None:
        teacher = await _first(session, select(EduTeacher).where(EduTeacher.teacher_no == "T002", *alive(EduTeacher)))
    if teacher is None:
        logger.info("demo portrait grades skipped: no teacher")
        return

    sheet_nos = {f"CJ-DEMO-STU-{suffix}" for _course_no, _offering_no, _score, suffix in PORTRAIT_DEMO_SCORES}
    stale_sheets = (
        await session.exec(select(EduScoreSheet).where(EduScoreSheet.sheet_no.like("CJ-DEMO-STU-%")))
    ).all()
    for sheet in stale_sheets:
        if sheet.sheet_no in sheet_nos:
            continue
        score_ids = list((await session.exec(select(EduScore.id).where(EduScore.sheet_id == sheet.id))).all())
        await _delete_scores(session, score_ids)
        await session.delete(sheet)
    await session.flush()

    exam = await _first(session, select(EduExam).where(EduExam.term_id == term.id, EduExam.exam_name == PORTRAIT_EXAM_NAME, *alive(EduExam)))
    if exam is None:
        exam = EduExam(
            org_id=student.org_id,
            term_id=term.id,
            exam_type_code="final",
            exam_name=PORTRAIT_EXAM_NAME,
            start_date=date(2026, 10, 16),
            end_date=date(2026, 10, 16),
            scope_code="school",
            created_by=ctx.admin_user_id,
        )
        session.add(exam)
        await session.flush()

    rules = await grade_repository.level_rules(session, None, local_now().date())
    now = local_now()
    kept_sheet_ids: set = set()
    course_ids: set = set()
    for course_no, offering_no, score_value, suffix in PORTRAIT_DEMO_SCORES:
        course = await _first(session, select(EduCourse).where(EduCourse.course_no == course_no, *alive(EduCourse)))
        if course is None:
            logger.info("demo portrait grade skipped: course %s not found", course_no)
            continue
        course_ids.add(course.id)
        offering = await _first(
            session,
            select(EduCourseOffering).where(
                EduCourseOffering.term_id == term.id,
                EduCourseOffering.class_id == klass.id,
                EduCourseOffering.course_id == course.id,
            ),
        )
        if offering is None:
            offering = EduCourseOffering(
                org_id=student.org_id,
                offering_no=offering_no,
                term_id=term.id,
                class_id=klass.id,
                course_id=course.id,
                target_scope_code="whole_class",
                weekly_periods=2,
                delivery_mode_code="offline",
                status_code="disabled",
                created_by=ctx.admin_user_id,
            )
            session.add(offering)
            await session.flush()
        sheet_no = f"CJ-DEMO-STU-{suffix}"
        sheet = await _first(session, select(EduScoreSheet).where(EduScoreSheet.sheet_no == sheet_no))
        if sheet is None:
            sheet = EduScoreSheet(
                org_id=student.org_id,
                sheet_no=sheet_no,
                offering_id=offering.id,
                exam_id=exam.id,
                teacher_id=teacher.id,
                full_score=Decimal("100"),
                source_code="manual",
                status_code="published",
                submitted_at=now - timedelta(days=2),
                published_at=now - timedelta(days=1),
                created_by=ctx.admin_user_id,
            )
            session.add(sheet)
            await session.flush()
        kept_sheet_ids.add(sheet.id)
        existing_score = await _first(
            session,
            select(EduScore).where(EduScore.sheet_id == sheet.id, EduScore.student_id == student.id),
        )
        if existing_score is None:
            session.add(
                EduScore(
                    org_id=sheet.org_id,
                    sheet_id=sheet.id,
                    student_id=student.id,
                    score_value=score_value,
                    score_level_code=GradeService._level(score_value, sheet.full_score, rules),
                    created_by=ctx.admin_user_id,
                )
            )
            await session.flush()

    duplicate_ids = list(
        (
            await session.exec(
                select(EduScore.id)
                .join(EduScoreSheet, EduScoreSheet.id == EduScore.sheet_id)
                .join(EduCourseOffering, EduCourseOffering.id == EduScoreSheet.offering_id)
                .where(
                    EduScore.student_id == student.id,
                    EduScoreSheet.status_code == "published",
                    EduCourseOffering.course_id.in_(course_ids),
                    EduScore.sheet_id.not_in(kept_sheet_ids),
                )
            )
        ).all()
    )
    if course_ids and kept_sheet_ids:
        await _delete_scores(session, duplicate_ids)
    for name in ("学生演示学期测验", "学生演示专业阶段测评"):
        old_exam = await _first(session, select(EduExam).where(EduExam.term_id == term.id, EduExam.exam_name == name, *alive(EduExam)))
        if old_exam is None:
            continue
        used = await _first(session, select(EduScoreSheet.id).where(EduScoreSheet.exam_id == old_exam.id))
        if used is None:
            old_exam.deleted_at = local_now()
            old_exam.deleted_by = ctx.admin_user_id
            session.add(old_exam)
    await session.flush()


# ───────── 听评课 ─────────
def _date_for(term: EduTerm, weekday: int, week_offset: int) -> date:
    today = local_now().date()
    base = today + timedelta(weeks=week_offset)
    candidate = base + timedelta(days=(weekday - base.isoweekday()) % 7)
    if week_offset < 0 and candidate >= today:
        candidate -= timedelta(weeks=1)
    return min(max(candidate, term.start_date), term.end_date)


async def _seed_lesson_evaluations(session, ctx, term: EduTerm, offerings) -> None:
    await lesson_evaluation_repository.repair_demo_task_orgs(session, [spec[0] for spec in TASK_SPECS], ctx.admin_user_id)
    plan = await _first(
        session,
        select(EduSchedulePlan)
        .where(EduSchedulePlan.term_id == term.id, EduSchedulePlan.status_code == "published", *alive(EduSchedulePlan))
        .order_by(EduSchedulePlan.is_current.desc(), EduSchedulePlan.version_no.desc())
        .limit(1),
    )
    if plan is None:
        logger.info("demo lesson evaluations skipped: no published plan")
        return
    teacher_by_offering = {offering.id: teacher for offering, teacher, _, _ in offerings}
    entries = [
        (entry, slot)
        for entry, slot in (
            await session.exec(
                select(EduScheduleEntry, EduTimeSlot)
                .join(EduTimeSlot, EduTimeSlot.id == EduScheduleEntry.start_slot_id, isouter=True)
                .where(EduScheduleEntry.plan_id == plan.id)
                .order_by(EduScheduleEntry.weekday, EduScheduleEntry.id)
            )
        ).all()
        if entry.offering_id in teacher_by_offering
    ]
    template = await _first(
        session,
        select(EduLessonEvaluationTemplate).where(EduLessonEvaluationTemplate.template_name == DEFAULT_TEMPLATE_NAME, *alive(EduLessonEvaluationTemplate)),
    )
    if not entries or template is None:
        logger.info("demo lesson evaluations skipped: no schedule entries or template")
        return
    # 评课人：0 号为管理员，1 号为另一位有账号的教师（没有时也用管理员）
    teacher_users = (
        await session.exec(
            select(EduTeacher.id, MdPerson.user_id).join(MdPerson, MdPerson.party_id == EduTeacher.party_id).where(MdPerson.user_id.is_not(None))
        )
    ).all()
    now = local_now()
    snapshot = {"template_name": template.template_name, "dimension_config": template.dimension_config}
    for index, (task_no, type_code, status, assignment_specs, remark, week_offset) in enumerate(TASK_SPECS):
        if await _first(session, select(EduLessonEvaluationTask.id).where(EduLessonEvaluationTask.task_no == task_no)) is not None:
            continue
        entry, slot = entries[index % len(entries)]
        teacher = teacher_by_offering[entry.offering_id]
        peer_user = next((user_id for teacher_id, user_id in teacher_users if teacher_id != teacher.id), None)
        evaluators = [ctx.admin_user_id, peer_user or ctx.admin_user_id]
        scheduled = _date_for(term, entry.weekday, week_offset)
        start = datetime.combine(scheduled, slot.start_time if slot else time(8, 0), tzinfo=LOCAL_TIMEZONE)
        task = EduLessonEvaluationTask(
            org_id=next(offering.org_id for offering, _, _, _ in offerings if offering.id == entry.offering_id),
            task_no=task_no,
            evaluation_type_code=type_code,
            schedule_entry_id=entry.id,
            scheduled_date=scheduled,
            teacher_id=teacher.id,
            template_id=template.id,
            template_snapshot=snapshot,
            deadline_at=start + timedelta(days=1, hours=8),
            status_code=status,
            published_at=None if status == "draft" else now - timedelta(days=3),
            remark=remark,
            created_by=ctx.admin_user_id,
        )
        session.add(task)
        await session.flush()
        used: set = set()
        for evaluator_index, assignment_status, score_code in assignment_specs:
            evaluator = evaluators[evaluator_index]
            if evaluator in used:
                continue
            used.add(evaluator)
            item_scores = {key: Decimal(value) for key, value in ITEM_SCORES.get(score_code or "", {}).items()}
            _, _, total, level = LessonEvaluationService._score_result(template.dimension_config, item_scores, require_all=False) if item_scores else (None, None, None, None)
            submitted = score_code not in (None, "partial")
            assignment = EduLessonEvaluationAssignment(
                org_id=task.org_id,
                task_id=task.id,
                evaluator_user_id=evaluator,
                total_score=total,
                score_level_code=level,
                highlights=TEXTS[0] if submitted else None,
                issues=TEXTS[1] if submitted else None,
                suggestions=TEXTS[2] if submitted else None,
                status_code=assignment_status,
                submitted_at=start + timedelta(hours=4) if submitted else None,
                reviewed_by=ctx.admin_user_id if assignment_status in {"approved", "returned"} else None,
                created_by=ctx.admin_user_id,
            )
            session.add(assignment)
            await session.flush()
            for key, value in item_scores.items():
                session.add(EduLessonEvaluationScore(org_id=task.org_id, assignment_id=assignment.id, dimension_key=key, dimension_name_snapshot=key, score_value=value))
        await session.flush()


# ───────── 满意度调查 ─────────
async def _seed_surveys(session, ctx, term: EduTerm, offerings) -> None:
    today = local_now().date()
    by_class: dict[Any, list] = {}
    for offering, teacher, class_row, course in offerings:
        by_class.setdefault(class_row.id, (class_row, []))[1].append((course, teacher))
    for class_row, pairs in by_class.values():
        students = await _class_students(session, class_row.id, term)
        if students:
            break
    else:
        logger.info("demo surveys skipped: no class with students")
        return
    names = dict(
        (
            await session.exec(
                select(EduTeacher.id, MdPerson.full_name).join(MdPerson, MdPerson.party_id == EduTeacher.party_id).where(EduTeacher.id.in_([t.id for _, t in pairs]))
            )
        ).all()
    )
    user_of_student = dict(
        (
            await session.exec(
                select(EduStudent.id, MdPerson.user_id).join(MdPerson, MdPerson.party_id == EduStudent.party_id).where(EduStudent.id.in_([s.id for s in students]))
            )
        ).all()
    )
    this_month = today.replace(day=1)
    last_month = (this_month - timedelta(days=1)).replace(day=1)
    now = local_now()
    for month, status in ((last_month, "closed"), (this_month, "published")):
        exists = await _first(
            session, select(EduSurvey.id).where(EduSurvey.month_start_date == month, EduSurvey.class_id == class_row.id, *alive(EduSurvey))
        )
        if exists is not None:
            continue
        deadline = now - timedelta(days=3) if status == "closed" else now + timedelta(days=7)
        survey = EduSurvey(
            org_id=class_row.org_id,
            month_start_date=month,
            class_id=class_row.id,
            title=f"{class_row.class_name}学生满意度调查表",
            deadline_at=deadline,
            status_code=status,
            published_at=deadline - timedelta(days=10),
            closed_at=deadline if status == "closed" else None,
            reminder_count=0,
            created_by=ctx.admin_user_id,
        )
        session.add(survey)
        await session.flush()
        items = []
        seen = set()
        for sort_no, (course, teacher) in enumerate(pairs, 1):
            if (course.id, teacher.id) in seen:
                continue
            seen.add((course.id, teacher.id))
            item = EduSurveyItem(
                org_id=survey.org_id,
                survey_id=survey.id,
                course_id=course.id,
                teacher_id=teacher.id,
                course_name_snapshot=course.course_name,
                teacher_name_snapshot=names.get(teacher.id) or teacher.teacher_no,
                sort_no=sort_no,
            )
            session.add(item)
            items.append(item)
        for student in students:
            session.add(EduSurveyParticipant(org_id=survey.org_id, survey_id=survey.id, student_id=student.id))
        await session.flush()
        if status != "closed":
            continue
        ratings = ["very_satisfied", "satisfied", "very_satisfied", "dissatisfied"]
        for index, student in enumerate(students[:4]):
            anonymous = index % 2 == 1
            submission = EduSurveySubmission(
                org_id=survey.org_id,
                survey_id=survey.id,
                respondent_user_id=None if anonymous else user_of_student.get(student.id),
                identity_mode_code="anonymous" if anonymous or user_of_student.get(student.id) is None else "real_name",
                submitted_at=deadline - timedelta(days=index + 1),
            )
            session.add(submission)
            await session.flush()
            for item in items:
                rating = ratings[index % len(ratings)]
                session.add(
                    EduSurveyAnswer(
                        org_id=survey.org_id,
                        submission_id=submission.id,
                        item_id=item.id,
                        rating_code=rating,
                        explanation="课堂节奏偏快，希望多些练习。" if rating == "dissatisfied" else None,
                    )
                )
        await session.flush()


async def seed_demo(session, ctx) -> None:
    await setup_tenant(session, ctx)
    term = await _current_term(session)
    if term is None:
        logger.info("demo evaluation data skipped: no term")
        return
    offerings = await _offerings(session, term)
    if not offerings:
        logger.info("demo evaluation data skipped: no offering with teacher")
        return
    await _seed_item_configs(session, ctx, offerings)
    await _seed_grades(session, ctx, term, offerings)
    await _seed_portrait_grades(session, ctx, term, offerings)
    await _seed_lesson_evaluations(session, ctx, term, offerings)
    await _seed_surveys(session, ctx, term, offerings)
