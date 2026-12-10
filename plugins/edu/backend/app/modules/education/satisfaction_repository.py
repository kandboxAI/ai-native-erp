"""满意度调查的数据访问（edu_eval_survey、edu_eval_survey_item、edu_eval_survey_participant、edu_eval_survey_submission、edu_eval_survey_answer）。"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import and_, delete, desc, func, or_, update
from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

from app.framework.datetime_local import local_now
from app.modules.masterdata.models import MdPerson
from app.modules.operation_log.models import AuditOperationLog

from .evaluation_support import MODULE_CODE, EvaluationRepositoryBase, alive, valid_on
from .models import (
    EduClass,
    EduClassMember,
    EduCourse,
    EduCourseOffering,
    EduMajor,
    EduOfferingTeacher,
    EduRegistration,
    EduStudent,
    EduTeacher,
    EduTerm,
)
from .repository import open_condition, open_registration_ids
from .satisfaction_models import EduSurvey, EduSurveyAnswer, EduSurveyItem, EduSurveyParticipant, EduSurveySubmission
from .satisfaction_schemas import SurveyListQuery

SUBMIT_ACTION = "submit"


class SatisfactionRepository(EvaluationRepositoryBase):
    async def close_expired(self, session: AsyncSession, now: datetime) -> None:
        await session.exec(
            update(EduSurvey)
            .where(EduSurvey.status_code == "published", EduSurvey.deadline_at <= now, *alive(EduSurvey))
            .values(status_code="closed", closed_at=now, updated_at=now)
        )

    async def options(self, session: AsyncSession, org_scope: list[Any], day: date) -> dict[str, list]:
        classes = (await session.exec(select(EduClass).where(*alive(EduClass), EduClass.is_active.is_(True), *org_scope).order_by(EduClass.class_no))).all()
        counts = dict(
            (
                await session.exec(
                    select(EduClassMember.class_id, func.count(func.distinct(EduClassMember.student_id)))
                    .where(*valid_on(EduClassMember, day), *alive(EduClassMember))
                    .group_by(EduClassMember.class_id)
                )
            ).all()
        )
        teachers = (
            await session.exec(
                select(EduTeacher, MdPerson.full_name)
                .join(MdPerson, MdPerson.party_id == EduTeacher.party_id, isouter=True)
                .where(*alive(EduTeacher), EduTeacher.is_active.is_(True))
                .order_by(EduTeacher.teacher_no)
            )
        ).all()
        courses = (await session.exec(select(EduCourse).where(*alive(EduCourse)).order_by(EduCourse.course_no))).all()
        majors = (await session.exec(select(EduMajor).where(*alive(EduMajor)).order_by(EduMajor.major_no))).all()
        return {
            "classes": [(row, int(counts.get(row.id, 0))) for row in classes],
            "teachers": list(teachers),
            "courses": list(courses),
            "majors": list(majors),
        }

    async def offering_items(self, session: AsyncSession, class_id: UUID) -> list[tuple[EduCourse, UUID]]:
        """当前学期该班开课计划中的课程与主讲教师。"""
        rows = await session.exec(
            select(EduCourse, EduOfferingTeacher.teacher_id, EduOfferingTeacher.teacher_role_code)
            .join(EduCourseOffering, EduCourseOffering.course_id == EduCourse.id)
            .join(EduTerm, EduTerm.id == EduCourseOffering.term_id)
            .join(EduOfferingTeacher, EduOfferingTeacher.offering_id == EduCourseOffering.id)
            .where(
                EduCourseOffering.class_id == class_id,
                EduCourseOffering.status_code != "disabled",
                EduTerm.is_current.is_(True),
                *alive(EduCourseOffering, EduOfferingTeacher),
            )
            .order_by(EduCourseOffering.priority.desc().nulls_last(), EduCourse.course_no)
        )
        result: list[tuple[EduCourse, UUID]] = []
        seen: set[tuple[UUID, UUID]] = set()
        for course, teacher_id, role in rows.all():
            if role != "lead":
                continue
            key = (course.id, teacher_id)
            if key not in seen:
                seen.add(key)
                result.append((course, teacher_id))
        return result

    async def get_class(self, session: AsyncSession, class_id: UUID) -> EduClass | None:
        return (await session.exec(select(EduClass).where(EduClass.id == class_id, *alive(EduClass)))).first()

    async def class_by_no(self, session: AsyncSession, class_no: str) -> EduClass | None:
        return (await session.exec(select(EduClass).where(EduClass.class_no == class_no, *alive(EduClass)))).first()

    async def class_student_ids(self, session: AsyncSession, class_id: UUID, day: date) -> list[UUID]:
        rows = await session.exec(
            select(EduClassMember.student_id)
            .join(EduStudent, EduStudent.id == EduClassMember.student_id)
            .where(EduClassMember.class_id == class_id, *valid_on(EduClassMember, day), *alive(EduClassMember, EduStudent))
            .order_by(EduStudent.student_no)
        )
        return list(dict.fromkeys(rows.all()))

    async def get_survey(self, session: AsyncSession, survey_id: UUID, scope: list[Any] | None = None, *, for_update: bool = False) -> EduSurvey | None:
        statement = select(EduSurvey).where(EduSurvey.id == survey_id, *alive(EduSurvey), *(scope or []))
        if for_update:
            statement = statement.with_for_update()
        return (await session.exec(statement)).first()

    async def survey_exists(self, session: AsyncSession, org_id: UUID, month: date, class_id: UUID, exclude_id: UUID | None = None) -> bool:
        statement = select(EduSurvey.id).where(
            EduSurvey.org_id == org_id, EduSurvey.month_start_date == month, EduSurvey.class_id == class_id, *alive(EduSurvey)
        )
        if exclude_id is not None:
            statement = statement.where(EduSurvey.id != exclude_id)
        return (await session.exec(statement.limit(1))).first() is not None

    async def list_items(self, session: AsyncSession, survey_id: UUID) -> list[EduSurveyItem]:
        rows = await session.exec(select(EduSurveyItem).where(EduSurveyItem.survey_id == survey_id).order_by(EduSurveyItem.sort_no, EduSurveyItem.created_at))
        return list(rows.all())

    async def replace_items(self, session: AsyncSession, survey_id: UUID, items: list[EduSurveyItem]) -> None:
        await session.exec(delete(EduSurveyItem).where(EduSurveyItem.survey_id == survey_id))
        for item in items:
            item.survey_id = survey_id
            session.add(item)
        await session.flush()

    async def delete_survey(self, session: AsyncSession, survey: EduSurvey, user_id: UUID, *, hard: bool) -> None:
        """草稿直接删除；历史调查软删除（保留答卷，不再出现在列表中）。"""
        if hard:
            await session.exec(delete(EduSurveyItem).where(EduSurveyItem.survey_id == survey.id))
            await session.exec(delete(EduSurveyParticipant).where(EduSurveyParticipant.survey_id == survey.id))
            await session.delete(survey)
        else:
            survey.deleted_at = local_now()
            survey.deleted_by = user_id
            session.add(survey)
        await session.flush()

    async def list_surveys(self, session: AsyncSession, params: SurveyListQuery, scope: list[Any]) -> tuple[list[tuple[EduSurvey, EduClass]], int]:
        conditions: list[Any] = [*alive(EduSurvey), *scope]
        if params.month_start_date:
            conditions.append(EduSurvey.month_start_date == params.month_start_date)
        if params.class_id:
            conditions.append(EduSurvey.class_id == params.class_id)
        if params.status_code:
            conditions.append(EduSurvey.status_code == params.status_code)
        if params.keyword:
            keyword = f"%{params.keyword.strip()}%"
            conditions.append(or_(EduSurvey.title.ilike(keyword), EduClass.class_name.ilike(keyword)))
        if params.teacher_id:
            conditions.append(EduSurvey.id.in_(select(EduSurveyItem.survey_id).where(EduSurveyItem.teacher_id == params.teacher_id)))
        if params.major_id:
            conditions.append(
                EduSurvey.class_id.in_(
                    select(EduClassMember.class_id)
                    .join(
                        EduRegistration,
                        and_(
                            EduRegistration.student_id == EduClassMember.student_id,
                            EduRegistration.id.in_(open_registration_ids()),
                        ),
                    )
                    .where(open_condition(EduClassMember), EduRegistration.major_id == params.major_id)
                )
            )
        base = select(func.count(EduSurvey.id)).join(EduClass, EduClass.id == EduSurvey.class_id).where(*conditions)
        total = int((await session.exec(base)).one() or 0)
        rows = await session.exec(
            select(EduSurvey, EduClass)
            .join(EduClass, EduClass.id == EduSurvey.class_id)
            .where(*conditions)
            .order_by(desc(EduSurvey.month_start_date), desc(EduSurvey.created_at))
            .limit(params.page_size)
            .offset((params.page - 1) * params.page_size)
        )
        return list(rows.all()), total

    async def submission_counts(self, session: AsyncSession, survey_ids: list[UUID]) -> dict[UUID, int]:
        if not survey_ids:
            return {}
        rows = await session.exec(
            select(EduSurveySubmission.survey_id, func.count(EduSurveySubmission.id))
            .where(EduSurveySubmission.survey_id.in_(survey_ids))
            .group_by(EduSurveySubmission.survey_id)
        )
        return {survey_id: int(count) for survey_id, count in rows.all()}

    async def participant_counts(self, session: AsyncSession, survey_ids: list[UUID]) -> dict[UUID, int]:
        if not survey_ids:
            return {}
        rows = await session.exec(
            select(EduSurveyParticipant.survey_id, func.count(EduSurveyParticipant.id))
            .where(EduSurveyParticipant.survey_id.in_(survey_ids))
            .group_by(EduSurveyParticipant.survey_id)
        )
        return {survey_id: int(count) for survey_id, count in rows.all()}

    async def submissions(self, session: AsyncSession, survey_id: UUID) -> list[EduSurveySubmission]:
        rows = await session.exec(select(EduSurveySubmission).where(EduSurveySubmission.survey_id == survey_id).order_by(EduSurveySubmission.submitted_at))
        return list(rows.all())

    async def answers(self, session: AsyncSession, submission_ids: list[UUID]) -> list[EduSurveyAnswer]:
        if not submission_ids:
            return []
        return list((await session.exec(select(EduSurveyAnswer).where(EduSurveyAnswer.submission_id.in_(submission_ids)))).all())

    async def participants(self, session: AsyncSession, survey_id: UUID) -> list[EduSurveyParticipant]:
        return list((await session.exec(select(EduSurveyParticipant).where(EduSurveyParticipant.survey_id == survey_id))).all())

    async def participant(self, session: AsyncSession, survey_id: UUID, student_id: UUID, *, for_update: bool = False) -> EduSurveyParticipant | None:
        statement = select(EduSurveyParticipant).where(EduSurveyParticipant.survey_id == survey_id, EduSurveyParticipant.student_id == student_id)
        if for_update:
            statement = statement.with_for_update()
        return (await session.exec(statement)).first()

    async def submitted_user_ids(self, session: AsyncSession, survey_id: UUID) -> set[UUID]:
        """已提交的用户（实名、匿名均记录参与情况用于防止重复提交和催办）。"""
        rows = await session.exec(
            select(AuditOperationLog.actor_user_id).where(
                AuditOperationLog.module_code == MODULE_CODE,
                AuditOperationLog.target_id == survey_id,
                AuditOperationLog.action_code == SUBMIT_ACTION,
            )
        )
        return {item for item in rows.all() if item}

    async def mobile_surveys(self, session: AsyncSession, class_ids: list[UUID]) -> list[tuple[EduSurvey, EduClass, int]]:
        if not class_ids:
            return []
        item_count = select(func.count(EduSurveyItem.id)).where(EduSurveyItem.survey_id == EduSurvey.id).scalar_subquery()
        rows = await session.exec(
            select(EduSurvey, EduClass, item_count)
            .join(EduClass, EduClass.id == EduSurvey.class_id)
            .where(EduSurvey.class_id.in_(class_ids), EduSurvey.status_code.in_(["published", "closed"]), *alive(EduSurvey))
            .order_by(desc(EduSurvey.month_start_date))
        )
        return [(survey, class_row, int(count or 0)) for survey, class_row, count in rows.all()]

    async def add_submission(self, session: AsyncSession, submission: EduSurveySubmission, answers: list[EduSurveyAnswer]) -> None:
        session.add(submission)
        await session.flush()
        for answer in answers:
            answer.submission_id = submission.id
            session.add(answer)
        await session.flush()

    async def teacher_closed_surveys(self, session: AsyncSession, teacher_ids: list[UUID]) -> list[EduSurvey]:
        if not teacher_ids:
            return []
        rows = await session.exec(
            select(EduSurvey)
            .where(
                EduSurvey.status_code == "closed",
                *alive(EduSurvey),
                EduSurvey.id.in_(select(EduSurveyItem.survey_id).where(EduSurveyItem.teacher_id.in_(teacher_ids))),
            )
            .order_by(desc(EduSurvey.month_start_date))
        )
        return list(rows.all())

    async def student_nos_of_users(self, session: AsyncSession, user_ids: list[UUID]) -> dict[UUID, str]:
        ids = list({item for item in user_ids if item})
        if not ids:
            return {}
        rows = await session.exec(
            select(MdPerson.user_id, EduStudent.student_no)
            .join(EduStudent, EduStudent.party_id == MdPerson.party_id)
            .where(MdPerson.user_id.in_(ids), *alive(EduStudent))
        )
        return dict(rows.all())

    async def course_teacher_pairs(self, session: AsyncSession, pairs: list[tuple[UUID, UUID]]) -> dict[tuple[UUID, UUID], tuple[EduCourse, dict]]:
        if not pairs:
            return {}
        courses = await self.courses(session, [pair[0] for pair in pairs])
        teachers = await self.teachers(session, [pair[1] for pair in pairs])
        return {pair: (courses[pair[0]], teachers[pair[1]]) for pair in pairs if pair[0] in courses and pair[1] in teachers}


repository = SatisfactionRepository()

__all__ = ["SUBMIT_ACTION", "SatisfactionRepository", "repository"]
