"""画像过滤查询及原业务保存事务中的范围修订契约。"""
from app.framework.db.session import get_session_context
from . import student_portrait_scope_repository as repository
from .student_portrait_repository import visible_student
from app.modules.class_log.service import service as class_logs


async def portrait_profile(user, student_id):
    from .student_repository import profile
    async with get_session_context() as session:
        student = await visible_student(session, user, student_id, 'student:list')
        result = await repository.filter_profile(session, student, await profile(session, student.id, user))
        from .student_avatar_repository import student_avatar_urls
        result['student']['avatar_url'] = (await student_avatar_urls(session, {student.id})).get(student.id)
        result['recent_interviews'] = await class_logs.recent_student_interviews(session, user, student.id, student.org_id)
        return result


async def invalidate_sources(session, student_ids, org_id, actor_id):
    """业务拥有者已校验写权限和学生归属；同事务使既有画像失效，不提交。"""
    await repository.invalidate_sources(session, student_ids, org_id, actor_id)
