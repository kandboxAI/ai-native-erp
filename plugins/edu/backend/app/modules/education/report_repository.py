"""教务报表（``/api/education/report``）数据访问层。

对应前端 ``views/education/reports/index.vue`` 的 9 种报表（``reportMeta``）：
``absent``、``monthly-attendance``、``batch-attendance``、``course-assessment``、``final-grades``、
``plan-status``、``student-fee``、``program-fee``、``contact``。

设计要点：
- 报表是**跨模块只读聚合**：本项目允许 L3 教育层 join L2（``ar_*``）与 L1（``md_*``）；
- 一律用 ``scoped_conditions(学生/账单, user, permission)`` 做数据范围收窄，
  班主任/家长只能看到本班/本人（需求 88 的口径在这里同样成立）；
- 返回的是「行对象」而不是 DTO，拼列/取字典标签交给 service，保持本层只写 SQL。
"""

from __future__ import annotations

from datetime import date
from uuid import UUID

from sqlalchemy import and_, func, literal, or_
from sqlalchemy.orm import aliased
from sqlmodel import select

from app.auth.scope_filters import scoped_conditions
from app.modules.ar.models import ArBill
from app.modules.dictionary.models import SysDict
from app.modules.dictionary_item.models import SysDictItem
from app.modules.masterdata.models import MdPerson, MdPersonContact

from .fee_models import EduFeeBill
from .grade_models import EduExam, EduScore, EduScoreSheet
from .models import (
    EduAttendanceRecord,
    EduAttendanceSession,
    EduClass,
    EduClassMember,
    EduCourse,
    EduCourseOffering,
    EduGuardian,
    EduMajor,
    EduRegistration,
    EduStudent,
    EduStudentGuardian,
)
from .repository import open_registration_ids

_OPEN_MEMBER_TODAY = or_(EduClassMember.valid_to.is_(None), EduClassMember.valid_to > date.today())


def _student_scope(user, permission: str):
    return scoped_conditions(EduStudent, user, permission)


class EduReportRepository:
    # ─────────────────────────── 字典 ───────────────────────────

    async def dict_map(self, session, dict_code: str) -> dict[str, str]:
        rows = (
            await session.exec(
                select(SysDictItem.item_code, SysDictItem.item_name)
                .join(SysDict, SysDict.id == SysDictItem.dict_id)
                .where(
                    SysDict.dict_code == dict_code,
                    SysDict.deleted_at.is_(None),
                    SysDictItem.deleted_at.is_(None),
                )
            )
        ).all()
        return {code: name for code, name in rows}

    # ─────────────────────────── 考勤 ───────────────────────────

    async def attendance_rows(
        self,
        session,
        user,
        permission: str,
        *,
        statuses: tuple[str, ...] | None = None,
        start: date | None = None,
        end: date | None = None,
        class_id: UUID | None = None,
        limit: int = 3000,
    ):
        query = (
            select(
                EduAttendanceRecord.attendance_status_code,
                EduAttendanceSession.session_date,
                EduStudent.student_no,
                MdPerson.full_name,
                EduClass.class_name,
            )
            .select_from(EduAttendanceRecord)
            .join(EduAttendanceSession, EduAttendanceSession.id == EduAttendanceRecord.session_id)
            .join(EduStudent, EduStudent.id == EduAttendanceRecord.student_id)
            .join(MdPerson, MdPerson.party_id == EduStudent.party_id, isouter=True)
            .join(EduClass, EduClass.id == EduAttendanceSession.class_id, isouter=True)
            .where(*_student_scope(user, permission))
        )
        if statuses:
            query = query.where(EduAttendanceRecord.attendance_status_code.in_(statuses))
        if start is not None:
            query = query.where(EduAttendanceSession.session_date >= start)
        if end is not None:
            query = query.where(EduAttendanceSession.session_date <= end)
        if class_id is not None:
            query = query.where(EduAttendanceSession.class_id == class_id)
        return list(
            (
                await session.exec(
                    query.order_by(EduAttendanceSession.session_date.desc(), MdPerson.full_name).limit(limit)
                )
            ).all()
        )

    async def batch_attendance_rows(
        self,
        session,
        user,
        permission: str,
        *,
        start: date | None = None,
        end: date | None = None,
    ):
        query = (
            select(
                EduClass.class_name,
                EduAttendanceRecord.attendance_status_code,
                func.count(EduAttendanceRecord.id),
            )
            .select_from(EduAttendanceRecord)
            .join(EduAttendanceSession, EduAttendanceSession.id == EduAttendanceRecord.session_id)
            .join(EduClass, EduClass.id == EduAttendanceSession.class_id)
            .join(EduStudent, EduStudent.id == EduAttendanceRecord.student_id)
            .where(*_student_scope(user, permission))
            .group_by(EduClass.class_name, EduAttendanceRecord.attendance_status_code)
            .order_by(EduClass.class_name)
        )
        if start is not None:
            query = query.where(EduAttendanceSession.session_date >= start)
        if end is not None:
            query = query.where(EduAttendanceSession.session_date <= end)
        return list((await session.exec(query)).all())

    # ─────────────────────────── 成绩 ───────────────────────────

    async def score_rows(
        self,
        session,
        user,
        permission: str,
        *,
        term_id: UUID | None = None,
        exam_id: UUID | None = None,
        only_published: bool = True,
        limit: int = 3000,
    ):
        from .exam_register_models import EduExamMark as M,EduExamCandidate as Candidate,EduExamClassSubject as CS,EduExamSelectedSubject as Subject,EduExamClassSheet as Sheet,EduExamRegister as Exam
        query=select(M.score_value,M.score_level_code,M.is_absent,Candidate.student_no_snapshot,Candidate.student_name_snapshot,
            Subject.subject_name_snapshot,Exam.exam_name,Exam.start_date,CS.full_score,Exam.status_code,Sheet.class_name_snapshot,EduMajor.major_name
        ).select_from(M).join(Candidate,(Candidate.id==M.candidate_id)&(Candidate.org_id==M.org_id)).join(
            EduStudent,(EduStudent.id==Candidate.student_id)&(EduStudent.org_id==M.org_id)).outerjoin(MdPerson,MdPerson.party_id==EduStudent.party_id).join(
            CS,(CS.id==M.class_subject_id)&(CS.org_id==M.org_id)).join(Subject,(Subject.id==CS.selected_subject_id)&(Subject.org_id==M.org_id)).join(
            Exam,(Exam.id==Subject.exam_id)&(Exam.org_id==M.org_id)).join(Sheet,(Sheet.id==Candidate.sheet_id)&(Sheet.org_id==M.org_id)).outerjoin(
            EduRegistration,and_(EduRegistration.student_id==EduStudent.id,EduRegistration.id.in_(open_registration_ids()))).outerjoin(
            EduMajor,EduMajor.id==EduRegistration.major_id).where(*_student_scope(user,permission),M.deleted_at.is_(None),Candidate.deleted_at.is_(None),
            CS.deleted_at.is_(None),Subject.deleted_at.is_(None),Sheet.deleted_at.is_(None),Exam.deleted_at.is_(None))
        if only_published:query=query.where(Exam.status_code=='published')
        if term_id:query=query.where(Exam.term_id==term_id)
        if exam_id:query=query.where(Exam.id==exam_id)
        return list((await session.exec(query.order_by(Exam.start_date.desc(),Sheet.class_name_snapshot,Candidate.student_no_snapshot).limit(limit))).all())

    async def exam_plan_rows(self,session,user,permission,*,term_id=None,limit=500):
        from sqlalchemy import literal
        from .exam_register_models import EduExamMark as Mark,EduExamClassSubject as CS,EduExamClassSheet as Sheet,EduExamRegister as Exam
        entered=select(CS.sheet_id,func.count(Mark.id).filter((Mark.score_value.is_not(None))|(Mark.is_absent.is_(True))).label('entered')).join(
            Mark,(Mark.class_subject_id==CS.id)&(Mark.org_id==CS.org_id)).where(CS.deleted_at.is_(None),Mark.deleted_at.is_(None)).group_by(CS.sheet_id).subquery()
        query=select(Exam.exam_name,literal('全科成绩'),Sheet.class_name_snapshot,Exam.start_date,func.coalesce(entered.c.entered,0)).select_from(
            Sheet).join(Exam,(Exam.id==Sheet.exam_id)&(Exam.org_id==Sheet.org_id)).join(EduClass,(EduClass.id==Sheet.class_id)&(EduClass.org_id==Sheet.org_id)).outerjoin(
            entered,entered.c.sheet_id==Sheet.id).where(Sheet.deleted_at.is_(None),Exam.deleted_at.is_(None),*scoped_conditions(EduClass,user,permission))
        if term_id:query=query.where(Exam.term_id==term_id)
        return list((await session.exec(query.order_by(Exam.start_date.desc(),Sheet.class_name_snapshot).limit(limit))).all())

    # ─────────────────────────── 学费 ───────────────────────────

    def _fee_query(self, user, permission: str, *, term_id: UUID | None = None):
        query = (
            select(
                EduStudent.student_no,
                MdPerson.full_name,
                EduClass.class_name,
                EduMajor.major_name,
                func.coalesce(func.sum(ArBill.total_amount), 0),
                func.coalesce(func.sum(ArBill.adjusted_amount), 0),
                func.coalesce(func.sum(ArBill.paid_amount), 0),
                func.coalesce(func.sum(ArBill.balance_amount), 0),
            )
            .select_from(ArBill)
            .join(EduFeeBill, EduFeeBill.bill_id == ArBill.id)
            .join(EduStudent, EduStudent.id == EduFeeBill.student_id)
            .join(MdPerson, MdPerson.party_id == EduStudent.party_id, isouter=True)
            .join(
                EduClassMember,
                (EduClassMember.student_id == EduStudent.id) & _OPEN_MEMBER_TODAY,
                isouter=True,
            )
            .join(EduClass, EduClass.id == EduClassMember.class_id, isouter=True)
            .join(
                EduRegistration,
                and_(
                    EduRegistration.student_id == EduStudent.id,
                    EduRegistration.id.in_(open_registration_ids()),
                ),
                isouter=True,
            )
            .join(EduMajor, EduMajor.id == EduRegistration.major_id, isouter=True)
            .where(ArBill.status_code.not_in(("draft", "voided")), *scoped_conditions(ArBill, user, permission))
        )
        if term_id is not None:
            query = query.where(EduFeeBill.term_id == term_id)
        return query

    async def student_fee_rows(self, session, user, permission: str, *, term_id: UUID | None = None, limit: int = 3000):
        query = (
            self._fee_query(user, permission, term_id=term_id)
            .group_by(
                EduStudent.student_no,
                MdPerson.full_name,
                EduClass.class_name,
                EduMajor.major_name,
            )
            .order_by(EduClass.class_name, EduStudent.student_no)
            .limit(limit)
        )
        return list((await session.exec(query)).all())

    async def program_fee_rows(self, session, user, permission: str, *, term_id: UUID | None = None):
        """按专业汇总学费（列：专业、学生数、应收、调整、已收、未收）。"""
        query = (
            select(
                EduMajor.major_name,
                func.count(func.distinct(EduStudent.id)),
                func.coalesce(func.sum(ArBill.total_amount), 0),
                func.coalesce(func.sum(ArBill.adjusted_amount), 0),
                func.coalesce(func.sum(ArBill.paid_amount), 0),
                func.coalesce(func.sum(ArBill.balance_amount), 0),
            )
            .select_from(ArBill)
            .join(EduFeeBill, EduFeeBill.bill_id == ArBill.id)
            .join(EduStudent, EduStudent.id == EduFeeBill.student_id)
            .join(
                EduClassMember,
                (EduClassMember.student_id == EduStudent.id) & _OPEN_MEMBER_TODAY,
                isouter=True,
            )
            .join(EduClass, EduClass.id == EduClassMember.class_id, isouter=True)
            .join(
                EduRegistration,
                and_(
                    EduRegistration.student_id == EduStudent.id,
                    EduRegistration.id.in_(open_registration_ids()),
                ),
                isouter=True,
            )
            .join(EduMajor, EduMajor.id == EduRegistration.major_id, isouter=True)
            .where(ArBill.status_code.not_in(("draft", "voided")), *scoped_conditions(ArBill, user, permission))
            .group_by(EduMajor.major_name)
            .order_by(EduMajor.major_name)
        )
        if term_id is not None:
            query = query.where(EduFeeBill.term_id == term_id)
        return list((await session.exec(query)).all())

    # ─────────────────────────── 联系方式 ───────────────────────────

    async def contact_rows(self, session, user, permission: str, *, class_id: UUID | None = None, limit: int = 3000):
        guardian_person = aliased(MdPerson)
        student_phone = (
            select(
                MdPersonContact.party_id.label("party_id"),
                MdPersonContact.contact_value.label("phone"),
            )
            .where(MdPersonContact.contact_type_code == "mobile", MdPersonContact.deleted_at.is_(None))
            .distinct(MdPersonContact.party_id)
            .subquery()
        )
        guardian_phone = (
            select(
                MdPersonContact.party_id.label("party_id"),
                MdPersonContact.contact_value.label("phone"),
            )
            .where(MdPersonContact.contact_type_code == "mobile", MdPersonContact.deleted_at.is_(None))
            .distinct(MdPersonContact.party_id)
            .subquery()
        )
        query = (
            select(
                EduStudent.student_no,
                MdPerson.full_name,
                student_phone.c.phone,
                EduClass.class_name,
                EduGuardian.id,
                guardian_person.full_name,
                guardian_phone.c.phone,
            )
            .select_from(EduStudent)
            .join(MdPerson, MdPerson.party_id == EduStudent.party_id, isouter=True)
            .join(student_phone, student_phone.c.party_id == MdPerson.party_id, isouter=True)
            .join(
                EduClassMember,
                (EduClassMember.student_id == EduStudent.id) & _OPEN_MEMBER_TODAY,
                isouter=True,
            )
            .join(EduClass, EduClass.id == EduClassMember.class_id, isouter=True)
            .join(
                EduStudentGuardian,
                (EduStudentGuardian.student_party_id == EduStudent.party_id)
                & or_(EduStudentGuardian.valid_to.is_(None), EduStudentGuardian.valid_to > date.today()),
                isouter=True,
            )
            .join(EduGuardian, EduGuardian.id == EduStudentGuardian.guardian_id, isouter=True)
            .join(guardian_person, guardian_person.party_id == EduGuardian.party_id, isouter=True)
            .join(guardian_phone, guardian_phone.c.party_id == EduGuardian.party_id, isouter=True)
            .where(*_student_scope(user, permission))
        )
        if class_id is not None:
            query = query.where(EduClassMember.class_id == class_id)
        return list(
            (
                await session.exec(query.order_by(EduClass.class_name, EduStudent.student_no).limit(limit))
            ).all()
        )

    # ─────────────────────────── 选项 ───────────────────────────

    async def classes(self, session, *, limit: int = 500):
        return list(
            (
                await session.exec(
                    select(EduClass)
                    .where(EduClass.deleted_at.is_(None), EduClass.is_active.is_(True))
                    .order_by(EduClass.class_name)
                    .limit(limit)
                )
            ).all()
        )


report_repository = EduReportRepository()

__all__ = ["EduReportRepository", "report_repository"]
