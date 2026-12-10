"""预警的只读来源契约：原始事实按触发学期，后续同课程成绩允许跨学期。

考勤/成绩/作业仍由原模块维护；此处不写它们的表，也不返回联系方式。
"""
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import or_
from sqlmodel import select

from app.framework.datetime_local import local_now
from app.framework.db.models import utc_now
from app.modules.masterdata.models import MdPerson

from .attendance_repository import session_status
from .grade_models import EduExam, EduScore, EduScoreSheet
from .homework_models import EduHomeworkRecipient, EduHomeworkTask
from .models import EduAttendanceRecord, EduAttendanceSession, EduClass, EduClassMember, EduCourse, EduCourseOffering, EduStudent, EduTerm, EduTeacher
from .warning_rules import is_failing_score, is_homework_overdue, trailing_absence_dates


@dataclass(frozen=True)
class SourceFact:
    source_field: str
    source_id: UUID
    description: str
    teacher_user_id: UUID | None = None
    occurred_date: date | None = None
    changed_at: datetime | None = None

    @property
    def key(self):
        return f"{self.source_field}:{self.source_id}"


async def terms(session, org_id=None):
    query = select(EduTerm).where(EduTerm.deleted_at.is_(None), EduTerm.is_active.is_(True), EduTerm.is_current.is_(True))
    if org_id is not None:
        query = query.where(EduTerm.org_id == org_id)
    return (await session.exec(query.order_by(EduTerm.org_id, EduTerm.id))).all()


async def term_by_id(session, term_id, org_id):
    return (await session.exec(select(EduTerm).where(EduTerm.id == term_id, EduTerm.org_id == org_id, EduTerm.deleted_at.is_(None)))).first()


async def students(session, term, after_id=None, limit=100):
    today = local_now().date()
    query = (select(EduStudent, EduClassMember.class_id)
        .join(EduClassMember, EduClassMember.student_id == EduStudent.id)
        .join(EduClass, EduClass.id == EduClassMember.class_id)
        .where(EduStudent.org_id == term.org_id, EduStudent.deleted_at.is_(None), EduStudent.is_active.is_(True),
            EduStudent.status_code == "enrolled", EduClassMember.org_id == term.org_id,
            EduClass.org_id == term.org_id, EduClass.deleted_at.is_(None), EduClass.class_type_code == "administrative",
            EduClassMember.valid_from <= today, or_(EduClassMember.valid_to.is_(None), EduClassMember.valid_to > today)))
    if after_id is not None:
        query = query.where(EduStudent.id > after_id)
    return (await session.exec(query.order_by(EduStudent.id).limit(limit))).all()


async def attendance_days(session, student_id, class_id, term):
    """无登记或草稿记为未知，阻断连续判定；同一天一节缺勤不会被别的到课抵消。"""
    today = local_now().date()
    rows = (await session.exec(select(EduAttendanceSession, EduAttendanceRecord)
        .outerjoin(EduAttendanceRecord, (EduAttendanceRecord.session_id == EduAttendanceSession.id) &
            (EduAttendanceRecord.student_id == student_id) & (EduAttendanceRecord.org_id == term.org_id))
        .where(EduAttendanceSession.org_id == term.org_id, EduAttendanceSession.class_id == class_id,
            EduAttendanceSession.session_date >= term.start_date,
            EduAttendanceSession.session_date <= min(today, term.end_date))
        .order_by(EduAttendanceSession.session_date))).all()
    days, facts = {}, defaultdict(list)
    for parent, record in rows:
        day = parent.session_date
        value = None if record is None or session_status(parent) != "confirmed" or record.attendance_status_code == "on_leave" else (
            record.attendance_status_code == "absent" and record.leave_request_id is None)
        previous = days.get(day, False)
        days[day] = True if value is True or previous is True else (None if value is None or previous is None else False)
        if value is True:
            facts[day].append(SourceFact("attendance_record_id", record.id, f"{day.isoformat()} 无有效请假的缺勤", occurred_date=day, changed_at=record.updated_at))
    return sorted(days.items()), facts


async def score_rows(session, student_id, org_id, term_id=None, *, score_ids=None, course_ids=None):
    from types import SimpleNamespace
    from .exam_register_repository import published_student_marks
    result=[]
    for mark,candidate,cs,subject,exam,class_sheet in await published_student_marks(session,student_id,org_id,term_id,mark_ids=score_ids,subject_ids=course_ids):
        if mark.is_absent or mark.score_value is None:continue
        if score_ids is not None and mark.id not in score_ids:continue
        if course_ids is not None and subject.subject_id not in course_ids:continue
        score=SimpleNamespace(id=mark.id,student_id=candidate.student_id,score_value=mark.score_value,updated_at=mark.updated_at,is_absent=mark.is_absent)
        sheet=SimpleNamespace(id=class_sheet.id,full_score=cs.full_score,teacher_id=None,published_at=exam.published_at)
        subject_fact=SimpleNamespace(id=subject.subject_id,course_name=subject.subject_name_snapshot)
        result.append((score,sheet,exam,subject_fact))
    return result


def valid_resolution(original, replacement, threshold):
    score, sheet, exam, course = original
    new_score, new_sheet, new_exam, new_course = replacement
    # 按课程主数据匹配，允许后续学期或新开课计划，不拿其他课程或更早成绩抵扣。
    old_day, new_day = exam.end_date or exam.start_date, new_exam.end_date or new_exam.start_date
    later = (new_day > old_day) if old_day and new_day else (
        bool(sheet.published_at and new_sheet.published_at and new_sheet.published_at > sheet.published_at))
    return (new_score.id != score.id and score.student_id == new_score.student_id
        and course.id == new_course.id and later and new_sheet.full_score > 0
        and not is_failing_score(new_score.score_value, new_sheet.full_score, Decimal(str(threshold)) / 100))


async def facts(session, ticket, term, threshold, bases=()):
    """既有单始终按首次规则快照核对，包括停用规则和往期学期。"""
    if ticket.rule_code == "absence_streak":
        days, by_day = await attendance_days(session, ticket.student_id, ticket.class_id, term)
        streak = trailing_absence_dates(days, int(threshold))
        return [fact for day in streak for fact in by_day[day]], days
    if ticket.rule_code == "failing_score":
        rows = await score_rows(session, ticket.student_id, ticket.org_id, term.id)
        indexed = {row[0].id: row for row in rows}
        resolution_ids = {basis.resolution_score_id for basis in bases if basis.resolution_score_id}
        replacements = {row[0].id: row for row in await score_rows(session, ticket.student_id,
            ticket.org_id, score_ids=resolution_ids)} if resolution_ids else {}
        resolved = {basis.score_id for basis in bases if basis.score_id in indexed
            and basis.resolution_score_id in replacements
            and valid_resolution(indexed[basis.score_id], replacements[basis.resolution_score_id], threshold)}
        teacher_ids = {sheet.teacher_id for _, sheet, _, _ in rows if sheet.teacher_id}
        users = dict((await session.exec(select(EduTeacher.id, MdPerson.user_id)
            .join(MdPerson, MdPerson.party_id == EduTeacher.party_id).where(EduTeacher.id.in_(teacher_ids),
                EduTeacher.org_id == ticket.org_id, EduTeacher.deleted_at.is_(None), MdPerson.deleted_at.is_(None)))).all()) if teacher_ids else {}
        result = [SourceFact("score_id", score.id,
            f"{course.course_name} {score.score_value}/{sheet.full_score}（{exam.exam_name}）", users.get(sheet.teacher_id),
            changed_at=max(score.updated_at, sheet.published_at or score.updated_at))
            for score, sheet, exam, course in rows
            if score.id not in resolved and is_failing_score(score.score_value, sheet.full_score, Decimal(str(threshold)) / 100)]
        return result, []
    rows = (await session.exec(select(EduHomeworkRecipient, EduHomeworkTask)
        .join(EduHomeworkTask, EduHomeworkTask.id == EduHomeworkRecipient.task_id)
        .join(EduCourseOffering, EduCourseOffering.id == EduHomeworkTask.offering_id)
        .where(EduHomeworkRecipient.org_id == ticket.org_id, EduHomeworkTask.org_id == ticket.org_id,
            EduHomeworkRecipient.student_id == ticket.student_id, EduHomeworkTask.deleted_at.is_(None),
            EduHomeworkTask.status_code.in_(["published", "closed"]), EduCourseOffering.org_id == ticket.org_id,
            EduCourseOffering.term_id == term.id))).all()
    return [SourceFact("homework_recipient_id", recipient.id,
        f"{task.course_name_snapshot}《{task.title}》（截止 {task.deadline_at.date().isoformat()}）", task.teacher_user_id, changed_at=recipient.updated_at)
        for recipient, task in rows if is_homework_overdue(recipient.status_code, task.deadline_at, utc_now(), int(threshold))], []
