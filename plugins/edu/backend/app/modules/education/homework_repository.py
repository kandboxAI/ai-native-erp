"""作业收集数据访问。"""

from datetime import date
from uuid import UUID

from sqlalchemy import func, or_, case, inspect
from app.core.exceptions import AppException
from app.framework.db.tenant import get_tenant_schema
from app.auth.scope_filters import resolve_effective_data_scope, scoped_conditions, org_column_scope_condition
from sqlmodel import select

from app.modules.masterdata.models import MdPerson

from .homework_models import (
    EduHomeworkPolicy, EduHomeworkCorrection,
    EduHomeworkRecipient,
    EduHomeworkSubmission,
    EduHomeworkTask,
)
from .models import (
    EduClass,
    EduClassMember,
    EduCourse,
    EduCourseOffering,
    EduGuardian,
    EduOfferingTeacher,
    EduStudent,
    EduStudentGuardian,
    EduTeacher,
    EduTerm,
)


class HomeworkRepository:
    async def selectable_teachers(self, session, user, permission, teacher_id=None):
        conditions = scoped_conditions(EduTeacher, user, permission)
        if teacher_id is not None:
            conditions.append(EduTeacher.id == teacher_id)
        return (await session.exec(select(EduTeacher, MdPerson)
            .join(MdPerson, MdPerson.party_id == EduTeacher.party_id)
            .where(EduTeacher.is_active.is_(True), *conditions)
            .order_by(EduTeacher.teacher_no))).all()

    @staticmethod
    async def require_correction_schema(session):
        def check(sync_session):
            connection = sync_session.connection()
            schema = get_tenant_schema() if connection.dialect.name == "postgresql" else None
            inspector = inspect(connection)
            return all(inspector.has_table(name, schema=schema) for name in
                       ("edu_res_homework_policy", "edu_res_homework_correction"))
        if not await session.run_sync(check):
            raise AppException("作业订正数据结构尚未升级，请先完成当前租户的EDU数据库升级", 409)

    @staticmethod
    def _task_scope(user, permission):
        if resolve_effective_data_scope(user, permission) in {"self", "related"}:
            condition = org_column_scope_condition(EduHomeworkTask.org_id, user, permission)
            return [] if condition is None else [condition]
        return scoped_conditions(EduHomeworkTask, user, permission)

    @staticmethod
    def _student_condition(user):
        conditions = [EduHomeworkRecipient.student_user_id == user.user_id]
        if user.party_id:
            # 学生本人：学生的 party 就是登录用户的 party
            conditions.append(
                EduHomeworkRecipient.student_id.in_(
                    select(EduStudent.id).where(
                        EduStudent.party_id == user.party_id,
                        EduStudent.deleted_at.is_(None),
                    )
                )
            )
            # 家长：家长有自己独立的 party，靠监护关系（edu_guardian.party_id →
            # edu_student_guardian.student_party_id）关联到学生。缺这条家长看不到任何作业。
            conditions.append(
                EduHomeworkRecipient.student_id.in_(
                    select(EduStudent.id)
                    .join(
                        EduStudentGuardian,
                        EduStudentGuardian.student_party_id == EduStudent.party_id,
                    )
                    .join(EduGuardian, EduGuardian.id == EduStudentGuardian.guardian_id)
                    .where(
                        EduGuardian.party_id == user.party_id,
                        EduGuardian.deleted_at.is_(None),
                        EduStudentGuardian.valid_from <= date.today(),
                        or_(EduStudentGuardian.valid_to.is_(None), EduStudentGuardian.valid_to > date.today()),
                        EduStudentGuardian.org_id == EduStudent.org_id,
                        EduStudent.deleted_at.is_(None),
                    )
                )
            )
        return or_(*conditions)

    async def add(self, session, row):
        session.add(row)
        await session.flush()
        return row

    async def save(self, session, *rows):
        for row in rows:
            session.add(row)
        await session.flush()

    async def current_teacher(self, session, user):
        """当前账号对应的**在岗**教师档案。

        ⚠️ ``EduTeacher`` 没有 ``employment_status_code`` 列——在职状态看 ``is_active``
        （员工离职时自动置否），要「已离职」明细请查 ``hr_employee``。
        """
        if not user.party_id:
            return None
        return (
            await session.exec(
                select(EduTeacher, MdPerson)
                .join(MdPerson, MdPerson.party_id == EduTeacher.party_id)
                .where(
                    EduTeacher.party_id == user.party_id,
                    EduTeacher.deleted_at.is_(None),
                    EduTeacher.is_active.is_(True),
                )
                .limit(1)
            )
        ).first()

    async def teaching_offerings(self, session, teacher_id: UUID, day: date):
        return list(
            (
                await session.exec(
                    select(EduCourseOffering, EduCourse, EduClass, EduTerm)
                    .join(EduOfferingTeacher, EduOfferingTeacher.offering_id == EduCourseOffering.id)
                    .join(EduCourse, EduCourse.id == EduCourseOffering.course_id)
                    .join(EduClass, EduClass.id == EduCourseOffering.class_id)
                    .join(EduTerm, EduTerm.id == EduCourseOffering.term_id)
                    .where(
                        EduCourseOffering.status_code != "disabled",
                        EduOfferingTeacher.teacher_id == teacher_id,
                        EduOfferingTeacher.valid_from <= day,
                        or_(EduOfferingTeacher.valid_to.is_(None), EduOfferingTeacher.valid_to > day),
                        EduTerm.start_date <= day,
                        EduTerm.end_date >= day,
                        EduTerm.is_active.is_(True),
                        EduTerm.deleted_at.is_(None),
                        EduClass.is_active.is_(True),
                        EduClass.deleted_at.is_(None),
                        EduCourse.is_active.is_(True),
                        EduCourse.deleted_at.is_(None),
                    )
                    .order_by(EduClass.class_name, EduCourse.course_name)
                )
            ).all()
        )

    async def offering_for_teacher(self, session, offering_id: UUID, teacher_id: UUID, day: date):
        return (
            await session.exec(
                select(EduCourseOffering, EduCourse, EduClass)
                .join(EduOfferingTeacher, EduOfferingTeacher.offering_id == EduCourseOffering.id)
                .join(EduCourse, EduCourse.id == EduCourseOffering.course_id)
                .join(EduClass, EduClass.id == EduCourseOffering.class_id)
                .where(
                    EduCourseOffering.id == offering_id,
                    EduCourseOffering.status_code != "disabled",
                    EduOfferingTeacher.teacher_id == teacher_id,
                    EduOfferingTeacher.valid_from <= day,
                    or_(EduOfferingTeacher.valid_to.is_(None), EduOfferingTeacher.valid_to > day),
                    EduClass.deleted_at.is_(None),
                    EduCourse.deleted_at.is_(None),
                )
            )
        ).first()

    async def lesson_offering(self,session,offering_id,org_id):
        return (await session.exec(select(EduCourseOffering,EduCourse,EduClass)
            .join(EduCourse,EduCourse.id==EduCourseOffering.course_id)
            .join(EduClass,EduClass.id==EduCourseOffering.class_id).where(
                EduCourseOffering.id==offering_id,EduCourseOffering.org_id==org_id,
                EduCourse.org_id==org_id,EduClass.org_id==org_id,
                EduClass.deleted_at.is_(None),EduCourse.deleted_at.is_(None)))).first()

    async def class_students(self, session, class_id: UUID, day: date):
        return list(
            (
                await session.exec(
                    select(EduStudent, MdPerson)
                    .join(EduClassMember, EduClassMember.student_id == EduStudent.id)
                    .join(MdPerson, MdPerson.party_id == EduStudent.party_id)
                    .where(
                        EduClassMember.class_id == class_id,
                        EduClassMember.valid_from <= day,
                        or_(EduClassMember.valid_to.is_(None), EduClassMember.valid_to > day),
                        EduStudent.is_active.is_(True),
                        EduStudent.deleted_at.is_(None),
                        MdPerson.deleted_at.is_(None),
                    )
                    .distinct().order_by(EduStudent.student_no)
                )
            ).all()
        )

    async def list_tasks(self, session, params, user, teacher_view: bool):
        conditions = [EduHomeworkTask.deleted_at.is_(None), *self._task_scope(user, "homework_collection:list")]
        if teacher_view and resolve_effective_data_scope(user, 'homework_collection:list') in {'self', 'related'}:
            conditions.append(EduHomeworkTask.teacher_user_id == user.user_id)
        elif not teacher_view:
            conditions.append(
                EduHomeworkTask.id.in_(
                    select(EduHomeworkRecipient.task_id).where(self._student_condition(user))
                )
            )
        if params.status_code == "closed":
            conditions.append(
                or_(EduHomeworkTask.status_code == "closed", EduHomeworkTask.deadline_at <= func.now())
            )
        elif params.status_code == "published":
            conditions.extend(
                [EduHomeworkTask.status_code == "published", EduHomeworkTask.deadline_at > func.now()]
            )
        if params.keyword:
            keyword = f"%{params.keyword.strip()}%"
            conditions.append(
                or_(
                    EduHomeworkTask.title.ilike(keyword),
                    EduHomeworkTask.course_name_snapshot.ilike(keyword),
                    EduHomeworkTask.class_name_snapshot.ilike(keyword),
                )
            )
        query = select(EduHomeworkTask).where(*conditions)
        total = (await session.exec(select(func.count()).select_from(query.subquery()))).one()
        rows = (
            await session.exec(
                query.order_by(EduHomeworkTask.created_at.desc())
                .offset((params.page - 1) * params.page_size)
                .limit(params.page_size)
            )
        ).all()
        return list(rows), int(total)

    async def task(self, session, task_id: UUID, user, teacher_view: bool, lock=False, permission=None):
        permission = permission or 'homework_collection:list'
        conditions = [EduHomeworkTask.id == task_id, EduHomeworkTask.deleted_at.is_(None)]
        if teacher_view and resolve_effective_data_scope(user, permission or 'homework_collection:list') in {'self', 'related'}:
            conditions.append(EduHomeworkTask.teacher_user_id == user.user_id)
        elif not teacher_view:
            conditions.append(
                EduHomeworkTask.id.in_(
                    select(EduHomeworkRecipient.task_id).where(self._student_condition(user))
                )
            )
        if permission:
            if permission not in user.permissions:
                return None
            # Related/self access is the established task-owner or current
            # student/guardian relationship above, independent of R2 governance.
            conditions.extend(self._task_scope(user, permission))
        query = select(EduHomeworkTask).where(*conditions)
        return (await session.exec(query.with_for_update().execution_options(populate_existing=True) if lock else query)).first()

    async def recipient_counts(self, session, task_ids: list[UUID]):
        if not task_ids:
            return {}
        rows = (
            await session.exec(
                select(EduHomeworkRecipient.task_id, EduHomeworkRecipient.status_code, func.count())
                .where(EduHomeworkRecipient.task_id.in_(task_ids))
                .group_by(EduHomeworkRecipient.task_id, EduHomeworkRecipient.status_code)
            )
        ).all()
        result = {}
        for task_id, status, count in rows:
            result.setdefault(task_id, {})[status] = int(count)
        return result

    async def student_recipients(self, session, task_ids: list[UUID], user):
        if not task_ids:
            return {}
        rows = (
            await session.exec(
                select(EduHomeworkRecipient).where(
                    EduHomeworkRecipient.task_id.in_(task_ids),
                    self._student_condition(user),
                )
            )
        ).all()
        return {row.task_id: row for row in rows}

    async def list_recipients(self, session, task_id: UUID, params, user=None):
        conditions = [EduHomeworkRecipient.task_id == task_id]
        if user:
            conditions.append(self._student_condition(user))
        if params.status_code:
            conditions.append(EduHomeworkRecipient.status_code == params.status_code)
        if params.is_sampled is not None:
            conditions.append(EduHomeworkRecipient.is_sampled == params.is_sampled)
        if params.keyword:
            keyword = f"%{params.keyword.strip()}%"
            conditions.append(
                or_(
                    EduHomeworkRecipient.student_name_snapshot.ilike(keyword),
                    EduHomeworkRecipient.student_no_snapshot.ilike(keyword),
                )
            )
        query = select(EduHomeworkRecipient).where(*conditions)
        total = (await session.exec(select(func.count()).select_from(query.subquery()))).one()
        rows = (
            await session.exec(
                query.order_by(EduHomeworkRecipient.student_no_snapshot)
                .offset((params.page - 1) * params.page_size)
                .limit(params.page_size)
            )
        ).all()
        return list(rows), int(total)

    async def recipient(self, session, recipient_id: UUID, user=None, lock=False):
        query = select(EduHomeworkRecipient).where(EduHomeworkRecipient.id == recipient_id)
        if user:
            query = query.where(self._student_condition(user))
        return (await session.exec(query.with_for_update().execution_options(populate_existing=True) if lock else query)).first()

    async def latest_submissions(self, session, recipient_ids: list[UUID]):
        if not recipient_ids:
            return {}
        latest = (
            select(
                EduHomeworkSubmission.recipient_id,
                func.max(EduHomeworkSubmission.version_no).label("version_no"),
            )
            .where(EduHomeworkSubmission.recipient_id.in_(recipient_ids))
            .group_by(EduHomeworkSubmission.recipient_id)
            .subquery()
        )
        rows = (
            await session.exec(
                select(EduHomeworkSubmission).join(
                    latest,
                    (latest.c.recipient_id == EduHomeworkSubmission.recipient_id)
                    & (latest.c.version_no == EduHomeworkSubmission.version_no),
                ).execution_options(populate_existing=True)
            )
        ).all()
        return {row.recipient_id: row for row in rows}

    async def submission(self, session, submission_id: UUID, lock=False):
        query = select(EduHomeworkSubmission).where(EduHomeworkSubmission.id == submission_id)
        return (await session.exec(query.with_for_update().execution_options(populate_existing=True) if lock else query)).first()


    async def policies(self, session, task_ids):
        await self.require_correction_schema(session)
        if not task_ids:
            return {}
        rows = (await session.exec(select(EduHomeworkPolicy).where(EduHomeworkPolicy.task_id.in_(task_ids)))).all()
        return {row.task_id: row for row in rows}

    async def corrections(self, session, recipient_ids, *, latest_only=False, submission_ids=None):
        await self.require_correction_schema(session)
        if not recipient_ids:
            return []
        query = select(EduHomeworkCorrection).where(EduHomeworkCorrection.recipient_id.in_(recipient_ids))
        if latest_only:
            latest = select(EduHomeworkCorrection.recipient_id, func.max(EduHomeworkCorrection.round_no).label("round_no")).where(
                EduHomeworkCorrection.recipient_id.in_(recipient_ids)).group_by(EduHomeworkCorrection.recipient_id).subquery()
            query = query.join(latest, (latest.c.recipient_id == EduHomeworkCorrection.recipient_id) &
                               (latest.c.round_no == EduHomeworkCorrection.round_no))
        if submission_ids is not None:
            if not submission_ids:
                return []
            query = query.where(EduHomeworkCorrection.submission_id.in_(submission_ids))
        return list((await session.exec(query.order_by(
            EduHomeworkCorrection.recipient_id, EduHomeworkCorrection.round_no))).all())

    async def submission_times(self, session, recipient_ids):
        if not recipient_ids:
            return {}
        return dict((await session.exec(select(EduHomeworkSubmission.recipient_id,
            func.min(EduHomeworkSubmission.submitted_at)).where(EduHomeworkSubmission.recipient_id.in_(recipient_ids))
            .group_by(EduHomeworkSubmission.recipient_id))).all())

    async def submissions_by_ids(self, session, ids):
        if not ids:
            return {}
        return {row.id: row for row in (await session.exec(select(EduHomeworkSubmission).where(EduHomeworkSubmission.id.in_(ids)))).all()}

    async def correction(self, session, correction_id):
        await self.require_correction_schema(session)
        return (await session.exec(select(EduHomeworkCorrection).where(
            EduHomeworkCorrection.id == correction_id))).first()

    async def history(self, session, recipient_id, page, page_size):
        query = select(EduHomeworkSubmission).where(EduHomeworkSubmission.recipient_id == recipient_id)
        total = (await session.exec(select(func.count()).select_from(query.subquery()))).one()
        rows = (await session.exec(query.order_by(EduHomeworkSubmission.version_no.desc())
            .offset((page-1)*page_size).limit(page_size))).all()
        return list(rows), int(total)

    async def correction_summary(self, session, task_id):
        # The denominator is the frozen recipient roster, never current class members.
        first = select(EduHomeworkSubmission.recipient_id,
            func.min(EduHomeworkSubmission.submitted_at).label("first_at")).group_by(
                EduHomeworkSubmission.recipient_id).subquery()
        task = EduHomeworkTask
        recipient = EduHomeworkRecipient
        late = (await session.exec(select(func.count()).select_from(recipient)
            .join(task, task.id == recipient.task_id)
            .join(first, first.c.recipient_id == recipient.id)
            .where(task.id == task_id, first.c.first_at > task.deadline_at))).one()
        latest = select(EduHomeworkCorrection.recipient_id, func.max(EduHomeworkCorrection.round_no).label("round_no")).group_by(EduHomeworkCorrection.recipient_id).subquery()
        rows = (await session.exec(select(EduHomeworkCorrection, EduHomeworkSubmission)
            .join(latest, (latest.c.recipient_id == EduHomeworkCorrection.recipient_id) & (latest.c.round_no == EduHomeworkCorrection.round_no))
            .join(recipient, recipient.id == EduHomeworkCorrection.recipient_id)
            .outerjoin(EduHomeworkSubmission, EduHomeworkSubmission.id == EduHomeworkCorrection.resubmission_id)
            .where(recipient.task_id == task_id))).all()
        overdue = (await session.exec(select(func.count()).select_from(EduHomeworkCorrection)
            .join(recipient, recipient.id == EduHomeworkCorrection.recipient_id)
            .join(EduHomeworkSubmission, EduHomeworkSubmission.id == EduHomeworkCorrection.resubmission_id)
            .where(recipient.task_id == task_id, EduHomeworkSubmission.submitted_at > EduHomeworkCorrection.deadline_at))).one()
        return int(late), {c.recipient_id: (c, v) for c, v in rows}, int(overdue)

    async def statistics(self, session, params, user, permission):
        await self.require_correction_schema(session)
        task, recipient, submission, correction = EduHomeworkTask, EduHomeworkRecipient, EduHomeworkSubmission, EduHomeworkCorrection
        first = select(submission.recipient_id, func.min(submission.submitted_at).label("first_at")).group_by(submission.recipient_id).subquery()
        last_round = select(correction.recipient_id, func.max(correction.round_no).label("round_no")).group_by(correction.recipient_id).subquery()
        current = select(correction).join(last_round, (last_round.c.recipient_id == correction.recipient_id) &
            (last_round.c.round_no == correction.round_no)).subquery()
        group = {"task":task.id, "class":task.class_id, "course":task.course_id}[params.group_by]
        label = {"task":task.title, "class":task.class_name_snapshot, "course":task.course_name_snapshot}[params.group_by]
        count_if = lambda condition: func.sum(case((condition, 1), else_=0))
        query = (select(group.label("group_id"), func.max(label).label("label"),
            func.count(recipient.id).label("expected_count"),
            count_if(recipient.status_code != "pending").label("submitted_count"),
            count_if(recipient.status_code == "pending").label("pending_count"),
            count_if(recipient.status_code == "reviewed").label("reviewed_count"),
            count_if(first.c.first_at > task.deadline_at).label("late_first_count"),
            count_if(current.c.id.is_not(None) & current.c.resubmission_id.is_(None)).label("correction_pending_count"),
            count_if(current.c.resubmission_id.is_not(None) & submission.reviewed_at.is_not(None)).label("correction_completed_count"),
            count_if(or_(submission.submitted_at > current.c.deadline_at, current.c.resubmission_id.is_(None) & (current.c.deadline_at < func.now()))).label("late_correction_count"),
            count_if(recipient.is_sampled.is_(True)).label("sampled_count"),
            count_if(recipient.is_sampled.is_(True) & (recipient.status_code == "reviewed")).label("sampled_reviewed_count"))
            .select_from(task).join(recipient, recipient.task_id == task.id)
            .outerjoin(first, first.c.recipient_id == recipient.id)
            .outerjoin(current, current.c.recipient_id == recipient.id)
            .outerjoin(submission, submission.id == current.c.resubmission_id)
            .where(task.deleted_at.is_(None),
                   task.status_code.in_(["published", "closed"])))
        if resolve_effective_data_scope(user, permission) in {'self', 'related'}:
            query = query.where(task.teacher_user_id == user.user_id)
        query = query.where(*self._task_scope(user, permission))
        if params.class_id:
            query = query.where(task.class_id == params.class_id)
        if params.course_id:
            query = query.where(task.course_id == params.course_id)
        query = query.group_by(group)
        total = (await session.exec(select(func.count()).select_from(query.subquery()))).one()
        rows = (await session.exec(query.order_by(group).offset((params.page-1)*params.page_size).limit(params.page_size))).all()
        return [dict(row._mapping) for row in rows], int(total)

    async def notice_users(self, session, recipient):
        student = await session.get(EduStudent, recipient.student_id)
        if student is None or student.deleted_at is not None:
            return []
        ids = set()
        person = await session.get(MdPerson, student.party_id)
        if person and person.deleted_at is None and person.user_id:
            ids.add(person.user_id)
        rows = (await session.exec(select(MdPerson.user_id)
            .join(EduGuardian, EduGuardian.party_id == MdPerson.party_id)
            .join(EduStudentGuardian, EduStudentGuardian.guardian_id == EduGuardian.id)
            .where(EduStudentGuardian.student_party_id == student.party_id,
                EduStudentGuardian.org_id == student.org_id,
                EduStudentGuardian.valid_from <= date.today(),
                or_(EduStudentGuardian.valid_to.is_(None), EduStudentGuardian.valid_to > date.today()),
                EduGuardian.deleted_at.is_(None), MdPerson.deleted_at.is_(None),
                MdPerson.user_id.is_not(None)))).all()
        ids.update(rows)
        return sorted(ids, key=str)

homework_repository = HomeworkRepository()
