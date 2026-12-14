from fastapi import APIRouter, Depends
from app.auth.dependencies import require_permissions, require_any_permissions
from app.auth.schemas import AuthenticatedUser
from app.core.response import success_response
from .question_bank_schemas import CourseChapterWrite, QuestionListQuery, QuestionReview, QuestionWrite
from .question_bank_service import question_bank_service as service

router = APIRouter(prefix="/question-bank")
def permission(code): return Depends(require_permissions([code]))
def chapter_write(legacy): return Depends(require_any_permissions([legacy,"education:course-chapter:manage"]))

def question_write(legacy): return Depends(require_any_permissions([legacy,"education:question-bank:write"]))

@router.get("/options")
async def options(user: AuthenticatedUser = permission("education:list")): return success_response(await service.options(user))
@router.get("/courses/{course_id}/chapters")
async def chapters(course_id: str, user: AuthenticatedUser = permission("education:list")): return success_response(await service.list_chapters(course_id, user))
@router.post("/courses/{course_id}/chapters")
async def create_chapter(course_id: str, payload: CourseChapterWrite, user: AuthenticatedUser = chapter_write("education:update")): return success_response(await service.save_chapter(course_id, payload, user))
@router.put("/courses/{course_id}/chapters/{chapter_id}")
async def update_chapter(course_id: str, chapter_id: str, payload: CourseChapterWrite, user: AuthenticatedUser = chapter_write("education:update")): return success_response(await service.save_chapter(course_id, payload, user, chapter_id))
@router.delete("/courses/{course_id}/chapters/{chapter_id}")
async def delete_chapter(course_id: str, chapter_id: str, user: AuthenticatedUser = chapter_write("education:delete")): return success_response(await service.delete_chapter(course_id, chapter_id, user))
@router.post("/questions/list")
async def questions(payload: QuestionListQuery, user: AuthenticatedUser = permission("education:list")): return success_response(await service.list_questions(payload, user))
@router.post("/questions")
async def create_question(payload: QuestionWrite, user: AuthenticatedUser = question_write("education:create")): return success_response(await service.save_question(payload, user))
@router.put("/questions/{question_id}")
async def update_question(question_id: str, payload: QuestionWrite, user: AuthenticatedUser = question_write("education:update")): return success_response(await service.save_question(payload, user, question_id))
@router.delete("/questions/{question_id}")
async def delete_question(question_id: str, user: AuthenticatedUser = question_write("education:delete")): return success_response(await service.delete_question(question_id, user))
@router.post("/questions/{question_id}/submit")
async def submit(question_id: str, user: AuthenticatedUser = question_write("education:update")): return success_response(await service.submit(question_id, user))
@router.post("/questions/{question_id}/review")
async def review(question_id: str, payload: QuestionReview, user: AuthenticatedUser = permission("education:update")): return success_response(await service.review(question_id, payload, user))
@router.post("/questions/{question_id}/toggle")
async def toggle(question_id: str, user: AuthenticatedUser = permission("education:update")): return success_response(await service.toggle(question_id, user))

__all__ = ["router"]
