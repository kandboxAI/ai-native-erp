from uuid import UUID
from app.auth.schemas import AuthenticatedUser
from app.auth.scope_filters import scoped_conditions
from app.core.exceptions import AppException
from app.framework.datetime_local import local_now
from app.framework.db.session import get_session_context
from app.modules.user_profile.models import SysUser
from .question_bank_models import EduCourseChapter, EduQuestion
from .question_bank_repository import question_bank_repository as repo
from .question_bank_schemas import CourseChapterWrite, QuestionListQuery, QuestionReview, QuestionWrite

def _uuid(value: str, label="数据") -> UUID:
    try: return UUID(value)
    except ValueError as exc: raise AppException(f"{label}编号无效") from exc

class QuestionBankService:
    @staticmethod
    def chapter_dict(row):
        return {"id": str(row.id), "course_id": str(row.course_id), "chapter_no": row.chapter_no,
                "chapter_name": row.chapter_name, "sort_no": row.sort_no, "is_active": row.is_active}
    @staticmethod
    def question_dict(row, course=None, chapter=None):
        return {"id": str(row.id), "code": row.question_no, "course_id": str(row.course_id),
                "course": course.course_name if course else "", "chapter_id": str(row.chapter_id) if row.chapter_id else None,
                "chapter": chapter.chapter_name if chapter else "", "type": row.question_type_code,
                "stem": row.stem, "options": row.options_json, "answer": row.answer_json,
                "analysis": row.analysis or "", "score": float(row.default_score), "difficulty": row.difficulty_code,
                "knowledgePoint": row.knowledge_point or "", "tags": row.tags_json,
                "authorId": str(row.author_user_id), "authorName": row.source_name, "source": row.source_name,
                "status": row.status_code, "reviewComment": row.review_comment or "",
                "reviewerName": "", "reviewedAt": row.reviewed_at.isoformat() if row.reviewed_at else "",
                "usedCount": row.used_count, "lastUsedAt": row.last_used_at.isoformat() if row.last_used_at else "",
                "recentExamRound": 0, "similarityRisk": 0,
                "createdAt": row.created_at.isoformat(), "updatedAt": row.updated_at.isoformat()}
    @staticmethod
    def _org(user):
        if not user.org_id: raise AppException("当前用户未关联组织")
        return user.org_id
    async def list_chapters(self, course_id, user):
        async with get_session_context() as session:
            course = await repo.course(session, _uuid(course_id, "课程"), user)
            if not course: raise AppException("课程不存在")
            return [self.chapter_dict(row) for row in await repo.chapters(session, course.id)]
    async def save_chapter(self, course_id, payload, user, chapter_id=None):
        async with get_session_context() as session, session.begin():
            course = await repo.course(session, _uuid(course_id, "课程"), user)
            if not course: raise AppException("课程不存在")
            row = await repo.chapter(session, _uuid(chapter_id, "章节"), True) if chapter_id else None
            if chapter_id and (not row or row.course_id != course.id): raise AppException("章节不存在")
            if await repo.chapter_no_exists(session, course.id, payload.chapter_no, row.id if row else None): raise AppException("该课程下章节编号已存在")
            if row is None:
                row = EduCourseChapter(org_id=course.org_id, course_id=course.id, created_by=user.user_id)
            for key, value in payload.model_dump().items(): setattr(row, key, value)
            row.updated_by = user.user_id
            session.add(row); await session.flush(); await session.refresh(row)
            return self.chapter_dict(row)
    async def delete_chapter(self, course_id, chapter_id, user):
        async with get_session_context() as session, session.begin():
            course_uuid = _uuid(course_id, "课程")
            if not await repo.course(session, course_uuid, user): raise AppException("课程不存在或无权访问")
            row = await repo.chapter(session, _uuid(chapter_id, "章节"), True)
            if not row or row.course_id != course_uuid: raise AppException("章节不存在")
            if await repo.chapter_used(session, row.id): raise AppException("章节已被题目引用，请停用而不是删除")
            row.deleted_at = local_now(); row.deleted_by = user.user_id; row.updated_by = user.user_id; session.add(row)
            return {"deleted": True}
    async def options(self, user):
        async with get_session_context() as session:
            courses = await repo.courses(session,user)
            return {"courses": [{"value": str(c.id), "label": c.course_name} for c in courses]}
    async def list_questions(self, params, user):
        from sqlmodel import select
        async with get_session_context() as session:
            rows, stats = await repo.list_questions(session, params, user)
            reviewer_ids = {row[0].reviewed_by for row in rows if row[0].reviewed_by}
            reviewers = {}
            if reviewer_ids:
                reviewer_rows = (await session.exec(
                    select(SysUser).where(SysUser.id.in_(reviewer_ids), SysUser.deleted_at.is_(None))
                )).all()
                reviewers = {row.id: row.display_name for row in reviewer_rows}
            items = []
            for row in rows:
                item = self.question_dict(*row)
                item["editable"] = row[0].author_user_id == user.user_id
                item["reviewerName"] = reviewers.get(row[0].reviewed_by, "")
                items.append(item)
            return {"list": items, "total": stats["total"], "stats": stats,
                    "page": params.page, "page_size": params.page_size}
    async def save_question(self, payload, user, question_id=None):
        async with get_session_context() as session, session.begin():
            course = await repo.course(session, payload.course_id, user)
            if not course: raise AppException("课程不存在")
            chapter = await repo.chapter(session, payload.chapter_id) if payload.chapter_id else None
            if payload.chapter_id and (not chapter or chapter.course_id != course.id): raise AppException("章节不属于所选课程")
            row = await repo.question(session, _uuid(question_id, "题目"), True) if question_id else None
            if question_id and not row: raise AppException("题目不存在")
            if row and row.author_user_id != user.user_id: raise AppException("只能修改本人创建的题目", 403)
            if row and row.status_code not in ("draft", "rejected"): raise AppException("只有草稿或已驳回题目可以修改")
            if row is None:
                row = EduQuestion(org_id=course.org_id, question_no=await repo.next_no(session, course.org_id, local_now().year),
                                  author_user_id=user.user_id, source_name=(user.display_name or "").strip() or "未命名用户",
                                  created_by=user.user_id, status_code="draft")
            data = payload.model_dump(exclude={"options", "answer", "tags"})
            for key, value in data.items(): setattr(row, key, value)
            row.options_json, row.answer_json, row.tags_json = payload.options, payload.answer, payload.tags
            row.review_comment = None if row.status_code == "rejected" else row.review_comment
            row.status_code = "draft" if row.status_code == "rejected" else row.status_code
            row.updated_by = user.user_id; session.add(row); await session.flush(); await session.refresh(row)
            return self.question_dict(row, course, chapter)
    async def submit(self, question_id, user):
        return await self._transition(question_id, user, ("draft", "rejected"), "pending")
    async def delete_question(self, question_id, user):
        async with get_session_context() as session, session.begin():
            row = await repo.question(session, _uuid(question_id, "题目"), True)
            if not row: raise AppException("题目不存在")
            if row.author_user_id != user.user_id: raise AppException("只能删除本人创建的题目", 403)
            if row.status_code != "draft": raise AppException("只有草稿题目可以删除")
            row.deleted_at = local_now(); row.deleted_by = user.user_id; row.updated_by = user.user_id; session.add(row)
            return {"deleted": True}
    async def toggle(self, question_id, user):
        async with get_session_context() as session, session.begin():
            row = await repo.question(session, _uuid(question_id, "题目"), True)
            if not row or row.status_code not in ("approved", "disabled"): raise AppException("当前题目不能启停")
            row.status_code = "disabled" if row.status_code == "approved" else "approved"; row.updated_by = user.user_id; session.add(row)
            return self.question_dict(row)
    async def review(self, question_id, payload, user):
        async with get_session_context() as session, session.begin():
            row = await repo.question(session, _uuid(question_id, "题目"), True)
            if not row or row.status_code != "pending": raise AppException("只有待审核题目可以审核")
            row.status_code = "approved" if payload.approved else "rejected"; row.review_comment = payload.comment
            row.reviewed_by = user.user_id; row.reviewed_at = local_now(); row.updated_by = user.user_id; session.add(row)
            return self.question_dict(row)
    async def _transition(self, question_id, user, allowed, target):
        async with get_session_context() as session, session.begin():
            row = await repo.question(session, _uuid(question_id, "题目"), True)
            if not row or row.status_code not in allowed: raise AppException("当前题目状态不允许该操作")
            if row.author_user_id != user.user_id: raise AppException("只能提交本人创建的题目", 403)
            row.status_code = target; row.updated_by = user.user_id; session.add(row); return self.question_dict(row)

question_bank_service = QuestionBankService()
