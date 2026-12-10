from uuid import UUID
from sqlalchemy import func, or_
from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession
from app.auth.scope_filters import scoped_conditions
from .models import EduCourse
from .question_bank_models import EduCourseChapter, EduQuestion
from .question_bank_schemas import QuestionListQuery

class QuestionBankRepository:
    async def courses(self, session, current_user):
        return (await session.exec(select(EduCourse).where(
            *scoped_conditions(EduCourse,current_user,"education:list"),EduCourse.is_active.is_(True)
        ).order_by(EduCourse.course_name))).all()
    async def course(self, session: AsyncSession, row_id: UUID, current_user=None):
        conditions = scoped_conditions(EduCourse, current_user, "education:list") if current_user else [EduCourse.deleted_at.is_(None)]
        return (await session.exec(select(EduCourse).where(EduCourse.id == row_id, *conditions))).first()
    async def chapters(self, session: AsyncSession, course_id: UUID):
        rows = await session.exec(select(EduCourseChapter).where(EduCourseChapter.course_id == course_id, EduCourseChapter.deleted_at.is_(None)).order_by(EduCourseChapter.sort_no, EduCourseChapter.chapter_no))
        return list(rows.all())
    async def chapter(self, session: AsyncSession, row_id: UUID, lock=False):
        query = select(EduCourseChapter).where(EduCourseChapter.id == row_id, EduCourseChapter.deleted_at.is_(None))
        return (await session.exec(query.with_for_update() if lock else query)).first()
    async def chapter_no_exists(self, session, course_id, chapter_no, exclude_id=None):
        conditions = [EduCourseChapter.course_id == course_id, EduCourseChapter.chapter_no == chapter_no, EduCourseChapter.deleted_at.is_(None)]
        if exclude_id: conditions.append(EduCourseChapter.id != exclude_id)
        return (await session.exec(select(EduCourseChapter.id).where(*conditions).limit(1))).first() is not None
    async def chapter_used(self, session, chapter_id):
        return (await session.exec(select(EduQuestion.id).where(EduQuestion.chapter_id == chapter_id, EduQuestion.deleted_at.is_(None)).limit(1))).first() is not None
    async def question(self, session: AsyncSession, row_id: UUID, lock=False):
        query = select(EduQuestion).where(EduQuestion.id == row_id, EduQuestion.deleted_at.is_(None))
        return (await session.exec(query.with_for_update() if lock else query)).first()
    async def list_questions(self, session, params: QuestionListQuery, current_user):
        conditions = scoped_conditions(EduQuestion, current_user, "education:list")
        for field in ("course_id", "chapter_id", "question_type_code", "difficulty_code", "status_code"):
            value = getattr(params, field)
            if value is not None: conditions.append(getattr(EduQuestion, field) == value)
        if params.reviewed:
            conditions.extend([
                EduQuestion.status_code.in_(("approved", "rejected")),
                EduQuestion.reviewed_at.is_not(None),
            ])
        if params.mine: conditions.append(EduQuestion.author_user_id == current_user.user_id)
        if params.keyword:
            word = f"%{params.keyword.strip()}%"
            conditions.append(or_(EduQuestion.question_no.ilike(word), EduQuestion.stem.ilike(word), EduQuestion.knowledge_point.ilike(word), EduQuestion.source_name.ilike(word)))
        summary = (await session.exec(select(
            func.count(EduQuestion.id),
            func.count(EduQuestion.id).filter(EduQuestion.status_code == "approved"),
            func.count(EduQuestion.id).filter(EduQuestion.status_code == "pending"),
            func.count(EduQuestion.id).filter(EduQuestion.status_code.in_(("draft", "rejected"))),
            func.count(func.distinct(EduQuestion.author_user_id)),
        ).where(*conditions))).one()
        stats = dict(zip(("total", "approved", "pending", "draft", "teachers"), map(int, summary)))
        order_by = EduQuestion.reviewed_at.desc() if params.reviewed else EduQuestion.created_at.desc()
        rows = await session.exec(select(EduQuestion, EduCourse, EduCourseChapter).join(EduCourse, EduCourse.id == EduQuestion.course_id).join(EduCourseChapter, EduCourseChapter.id == EduQuestion.chapter_id, isouter=True).where(*conditions).order_by(order_by, EduQuestion.id.desc()).offset((params.page - 1) * params.page_size).limit(params.page_size))
        return list(rows.all()), stats
    async def next_no(self, session, org_id, year):
        prefix = f"ST-{year}-"
        latest = (await session.exec(select(EduQuestion.question_no).where(EduQuestion.org_id == org_id, EduQuestion.question_no.like(f"{prefix}%")).order_by(EduQuestion.question_no.desc()).limit(1))).first()
        tail = latest.removeprefix(prefix) if latest else ""
        return f"{prefix}{(int(tail) + 1 if tail.isdigit() else 1):04d}"

question_bank_repository = QuestionBankRepository()
