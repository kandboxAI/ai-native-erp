from sqlalchemy import func, or_
from sqlmodel import select
from app.auth.scope_filters import scoped_conditions
from .paper_models import EduPaperSecurityLog, EduPaperTask
from .question_bank_models import EduQuestion
from .models import EduCourse


class PaperRepository:
    async def course(self, session, course_id, current_user):
        return (await session.exec(select(EduCourse).where(
            *scoped_conditions(EduCourse, current_user, "education:list"),
            EduCourse.id == course_id,
        ))).first()

    async def approved_questions(self, session, course_id, chapter_ids, current_user):
        query = select(EduQuestion).where(
            *scoped_conditions(EduQuestion, current_user, "education:list"),
            EduQuestion.course_id == course_id,
            EduQuestion.status_code == "approved",
        )
        if chapter_ids:
            query = query.where(EduQuestion.chapter_id.in_(chapter_ids))
        return list((await session.exec(query)).all())

    async def task(self, session, task_id, current_user, lock=False):
        query = select(EduPaperTask).where(
            *scoped_conditions(EduPaperTask, current_user, "education:list"),
            EduPaperTask.id == task_id,
        )
        return (await session.exec(query.with_for_update() if lock else query)).first()

    async def list_tasks(self, session, current_user, keyword=None, status=None):
        conditions = scoped_conditions(EduPaperTask, current_user, "education:list")
        if keyword:
            word = f"%{keyword.strip()}%"
            conditions.append(or_(EduPaperTask.task_no.ilike(word), EduPaperTask.task_name.ilike(word)))
        if status: conditions.append(EduPaperTask.status_code == status)
        return list((await session.exec(select(EduPaperTask).where(*conditions).order_by(EduPaperTask.created_at.desc()))).all())

    async def logs(self, session, current_user):
        return list((await session.exec(select(EduPaperSecurityLog).where(*scoped_conditions(EduPaperSecurityLog, current_user, "education:export")).order_by(EduPaperSecurityLog.created_at.desc()).limit(500))).all())

    async def next_no(self, session, org_id, date_text):
        prefix = f"ZJ-{date_text}-"
        latest = (await session.exec(select(EduPaperTask.task_no).where(EduPaperTask.org_id == org_id, EduPaperTask.task_no.like(f"{prefix}%")).order_by(EduPaperTask.task_no.desc()).limit(1))).first()
        tail = latest.removeprefix(prefix) if latest else ""
        return f"{prefix}{(int(tail) + 1 if tail.isdigit() else 1):03d}"


paper_repository = PaperRepository()
