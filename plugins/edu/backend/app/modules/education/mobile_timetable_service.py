"""移动端本人/关联班级的日期课表；复用管理端的正式课次投影。"""
from datetime import date
from uuid import UUID

from app.auth.dependencies import require_plugin_enabled
from app.core.exceptions import AppException
from app.framework.db.session import get_session_context
from app.framework.db.tenant import get_tenant_schema

from . import mobile_context_repository
from .teacher_lesson_calendar_service import _Read, _read, read_my_calendar
from .timetable_service import timetable_service


async def mobile_daily_timetable(user, *, day: date, view: str, resource_no: str | None):
    await require_plugin_enabled('edu')(user)
    if get_tenant_schema() != user.tenant_schema or not isinstance(user.user_id, UUID):
        raise AppException('无权读取课表', 403)
    clean_no = (resource_no or '').strip()
    async with get_session_context() as session:
        context = await mobile_context_repository.self_context(session, user)
        if view == 'teacher':
            teacher = context['teacher']
            if not teacher or (clean_no and clean_no != teacher['teacher_no']):
                raise AppException('只能读取本人教师课表', 403)
            return await read_my_calendar(session, user=user, day=day, include_adjustments=True)
        if view != 'class' or not clean_no:
            raise AppException('请选择关联班级', 422)
        # 学生本人、有效监护子女及班主任关系构成移动端最小读取契约。
        allowed = {r['class_no'] for r in context['students']} | {
            r['class_no'] for r in context['homeroom_classes']}
        if clean_no not in allowed:
            raise AppException('只能读取本人或关联班级课表', 403)
        resource = await mobile_context_repository.timetable_class(session, user, clean_no)
        if resource is None:
            raise AppException('未找到对应的班级', 404)
        token = _read.set(_Read(user, user.tenant_schema, resource.org_id, UUID(int=0), 'class', resource.id))
        try:
            payload = await timetable_service.published_daily_timetable(
                day, 'class', str(resource.id), user, requested_org_id=resource.org_id, session=session)
        finally:
            _read.reset(token)
        return payload | {'lessons': [r for r in payload.get('lessons', [])
                                     if r.get('class_id') == str(resource.id)]}
