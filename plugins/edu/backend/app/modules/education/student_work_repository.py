"""学生作品数据访问：只在本层写 SQL/ORM。"""

from datetime import date
from uuid import UUID

from sqlalchemy import and_, false, func, or_
from sqlmodel import select
from app.auth.scope_filters import scoped_conditions
from .scope import staff_class_ids

from app.modules.department.models import SysDepartment
from app.modules.masterdata.models import MdPerson

from .models import EduClass, EduClassMember, EduMajor, EduRegistration, EduStudent, EduTeacher
from .repository import open_registration_ids
from .student_work_models import EduStudentWork, EduStudentWorkAttachment
from .evaluation_support import parse_uuid


def _valid_on(model, day: date):
    return [model.valid_from <= day, or_(model.valid_to.is_(None), model.valid_to > day)]


class StudentWorkRepository:
    async def add(self, session, row):
        session.add(row)
        await session.flush()
        return row

    # ───────── 身份解析 ─────────
    async def current_teacher(self, session, user):
        if user.party_id is None:
            return None
        return (
            await session.exec(
                select(EduTeacher, MdPerson)
                .join(MdPerson, MdPerson.party_id == EduTeacher.party_id, isouter=True)
                .where(EduTeacher.party_id == user.party_id, EduTeacher.deleted_at.is_(None))
                .order_by(EduTeacher.created_at)
                .limit(1)
            )
        ).first()

    async def student_of_party(self, session, party_id: UUID | None) -> EduStudent | None:
        if party_id is None:
            return None
        return (
            await session.exec(
                select(EduStudent)
                .where(EduStudent.party_id == party_id, EduStudent.deleted_at.is_(None))
                .order_by(EduStudent.created_at)
                .limit(1)
            )
        ).first()

    async def students_of_party(self, session, party_id: UUID | None) -> list[UUID]:
        if party_id is None:
            return []
        rows = (await session.exec(select(EduStudent.id).where(EduStudent.party_id == party_id, EduStudent.deleted_at.is_(None)))).all()
        return list(rows)

    async def student_row(self, session, student_id: UUID):
        return (
            await session.exec(
                select(EduStudent, MdPerson)
                .join(MdPerson, MdPerson.party_id == EduStudent.party_id, isouter=True)
                .where(EduStudent.id == student_id, EduStudent.deleted_at.is_(None))
            )
        ).first()

    async def teacher_row(self, session, teacher_id: UUID):
        return (
            await session.exec(
                select(EduTeacher, MdPerson)
                .join(MdPerson, MdPerson.party_id == EduTeacher.party_id, isouter=True)
                .where(EduTeacher.id == teacher_id, EduTeacher.deleted_at.is_(None))
            )
        ).first()

    async def current_class(self, session, student_id: UUID, day: date) -> EduClass | None:
        return (
            await session.exec(
                select(EduClass)
                .join(EduClassMember, EduClassMember.class_id == EduClass.id)
                .where(
                    EduClassMember.student_id == student_id,
                    *_valid_on(EduClassMember, day),
                    EduClass.deleted_at.is_(None),
                )
                .order_by(EduClassMember.valid_from.desc())
                .limit(1)
            )
        ).first()

    async def student_majors(self, session, student_ids: list[UUID]) -> dict[UUID, EduMajor]:
        """学生当前学籍专业。混班时每人一条，不取班级主专业。"""
        if not student_ids:
            return {}
        rows = (
            await session.exec(
                select(EduRegistration.student_id, EduMajor)
                .join(EduMajor, EduMajor.id == EduRegistration.major_id)
                .where(
                    EduRegistration.student_id.in_(student_ids),
                    EduRegistration.id.in_(open_registration_ids()),
                    EduMajor.deleted_at.is_(None),
                )
            )
        ).all()
        return {student_id: major for student_id, major in rows}

    async def student_major(self, session, student_id: UUID) -> EduMajor | None:
        return (await self.student_majors(session, [student_id])).get(student_id)

    # ───────── 选项 ─────────
    async def student_options(self, session, day: date, limit: int = 800, *, user=None, limited=False, student_ids=None):
        return (
            await session.exec(
                select(EduStudent, MdPerson, EduClass)
                .join(MdPerson, MdPerson.party_id == EduStudent.party_id, isouter=True)
                .join(EduClassMember, EduClassMember.student_id == EduStudent.id)
                .join(EduClass, EduClass.id == EduClassMember.class_id)
                .where(
                    *_valid_on(EduClassMember, day),
                    EduStudent.deleted_at.is_(None),
                    EduStudent.is_active.is_(True),
                    EduClass.deleted_at.is_(None),
                    *(scoped_conditions(EduClass, user, "education:student-work:view") if user else []),
                    *( [EduClass.id.in_(staff_class_ids(user))] if limited else []),
                    *( [EduStudent.id.in_(student_ids)] if student_ids is not None else []),
                )
                .order_by(EduStudent.student_no)
                .limit(limit)
            )
        ).all()

    async def teacher_options(self, session, limit: int = 500, *, user=None, limited=False):
        """在岗教师 → ``(教师, 人员, 主岗部门 | None)``。

        ⚠️ ``EduTeacher`` **没有** ``department_id`` / ``employment_status_code`` 列：
        部门在「任职」``hr_position_assignment``（主岗、未结束，左连接，取不到为 ``None``），
        在职状态由 ``is_active`` 表达。
        """
        from app.modules.hr.models import HrPositionAssignment

        return (
            await session.exec(
                select(EduTeacher, MdPerson, SysDepartment)
                .join(MdPerson, MdPerson.party_id == EduTeacher.party_id, isouter=True)
                .join(
                    HrPositionAssignment,
                    and_(
                        HrPositionAssignment.employee_id == EduTeacher.employee_id,
                        HrPositionAssignment.is_primary.is_(True),
                        HrPositionAssignment.valid_to.is_(None),
                    ),
                    isouter=True,
                )
                .join(SysDepartment, SysDepartment.id == HrPositionAssignment.department_id, isouter=True)
                .where(EduTeacher.deleted_at.is_(None), EduTeacher.is_active.is_(True),
                    *( [EduTeacher.party_id == user.party_id] if limited else []),
                    *(scoped_conditions(EduTeacher, user, "education:student-work:view") if user else []))
                .order_by(EduTeacher.teacher_no)
                .limit(limit)
            )
        ).all()

    async def class_options(self, session, limit: int = 500, *, user=None, limited=False) -> list[EduClass]:
        return list(
            (
                await session.exec(
                    select(EduClass)
                    .where(EduClass.deleted_at.is_(None), EduClass.is_active.is_(True),
                        *(scoped_conditions(EduClass, user, "education:student-work:view") if user else []),
                        *( [EduClass.id.in_(staff_class_ids(user))] if limited else []))
                    .order_by(EduClass.class_name)
                    .limit(limit)
                )
            ).all()
        )

    # ───────── 作品 ─────────
    def _conditions(self, params, *, instructor_user_id, student_ids, published_only):
        conditions = [EduStudentWork.deleted_at.is_(None)]
        if published_only:
            conditions.append(EduStudentWork.status_code == "published")
        if instructor_user_id is not None:
            conditions.append(EduStudentWork.instructor_user_id == instructor_user_id)
        if student_ids is not None:
            conditions.append(EduStudentWork.student_id.in_(student_ids) if student_ids else false())
        if getattr(params, "status", None):
            conditions.append(EduStudentWork.status_code == params.status)
        if getattr(params, "class_id", None):
            conditions.append(EduStudentWork.class_id == parse_uuid(params.class_id, "班级"))
        if getattr(params, "student_id", None):
            conditions.append(EduStudentWork.student_id == parse_uuid(params.student_id, "学生"))
        keyword = (getattr(params, "keyword", None) or "").strip()
        if keyword:
            like = f"%{keyword}%"
            conditions.append(
                or_(
                    EduStudentWork.title.ilike(like),
                    EduStudentWork.student_name_snapshot.ilike(like),
                    EduStudentWork.instructor_name_snapshot.ilike(like),
                    EduStudentWork.major_name_snapshot.ilike(like),
                )
            )
        return conditions

    async def list_works(
        self,
        session,
        params,
        *,
        instructor_user_id: UUID | None = None,
        student_ids: list[UUID] | None = None,
        published_only: bool = False,
        user=None,
    ):
        conditions = self._conditions(
            params,
            instructor_user_id=instructor_user_id,
            student_ids=student_ids,
            published_only=published_only,
        )
        if user is not None:
            from app.auth.scope_filters import org_column_scope_condition
            condition = org_column_scope_condition(EduStudentWork.org_id, user, "education:student-work:view")
            if condition is not None:
                conditions.append(condition)
        query = select(EduStudentWork).where(*conditions)
        total = (await session.exec(select(func.count()).select_from(query.subquery()))).one()
        rows = (
            await session.exec(
                query.order_by(EduStudentWork.created_at.desc())
                .offset((params.page - 1) * params.page_size)
                .limit(params.page_size)
            )
        ).all()
        return list(rows), int(total)

    async def work(
        self,
        session,
        work_id: UUID,
        *,
        instructor_user_id: UUID | None = None,
        student_ids: list[UUID] | None = None,
        lock: bool = False,
        user=None,
    ) -> EduStudentWork | None:
        conditions = [EduStudentWork.id == work_id, EduStudentWork.deleted_at.is_(None)]
        if user is not None:
            from app.auth.scope_filters import org_column_scope_condition
            condition = org_column_scope_condition(EduStudentWork.org_id, user, "education:student-work:view")
            if condition is not None:
                conditions.append(condition)
        if instructor_user_id is not None:
            conditions.append(EduStudentWork.instructor_user_id == instructor_user_id)
        if student_ids is not None:
            conditions.append(EduStudentWork.student_id.in_(student_ids) if student_ids else false())
        query = select(EduStudentWork).where(*conditions)
        return (await session.exec(query.with_for_update() if lock else query)).first()

    async def attachments(self, session, work_ids: list[UUID]) -> dict[UUID, list[EduStudentWorkAttachment]]:
        if not work_ids:
            return {}
        result: dict[UUID, list[EduStudentWorkAttachment]] = {item: [] for item in work_ids}
        rows = (
            await session.exec(
                select(EduStudentWorkAttachment)
                .where(EduStudentWorkAttachment.work_id.in_(work_ids))
                .order_by(EduStudentWorkAttachment.sort_no, EduStudentWorkAttachment.created_at)
            )
        ).all()
        for row in rows:
            result.setdefault(row.work_id, []).append(row)
        return result

    async def attachment(self, session, attachment_id: UUID) -> EduStudentWorkAttachment | None:
        return await session.get(EduStudentWorkAttachment, attachment_id)

    async def attachment_count(self, session, work_id: UUID) -> int:
        return int(
            (
                await session.exec(
                    select(func.count()).select_from(EduStudentWorkAttachment).where(EduStudentWorkAttachment.work_id == work_id)
                )
            ).one()
        )


student_work_repository = StudentWorkRepository()
