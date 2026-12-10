from app.core.exceptions import AppException
from app.framework.db.session import get_session_context
from . import repository


class ClassLogService:
    async def save_in_session(self, session, body, user, *, log_id=None):
        from .schemas import LEAGUE_INTERVIEW
        from app.modules.education import league_workflow
        if body.log_type == LEAGUE_INTERVIEW and "class_log:league_interview" not in user.permissions:
            raise AppException("无权办理团委谈心谈话", 403)
        todo_id = body.todo_id
        permission = "class_log:update" if log_id else "class_log:create"
        if permission not in user.permissions:
            raise AppException("无权保存班务日志", 403)
        todo = None
        league_application = None
        if todo_id:
            from app.modules.todo import service as todos
            from .todo_types import context, interview_period
            pair = await todos.assigned_todo(session, todo_id, user.user_id)
            if pair is None:
                raise AppException("待办不存在或无权办理", 404)
            todo, assignee = pair
            if todo.todo_type_key == league_workflow.TODO:
                ctx = await league_workflow.context(session, todo, user)
                if not ctx or todo.status_code != "pending" or assignee.status_code != "pending":
                    raise AppException("谈话待办已结束或无权办理", 409)
                league_application, cls = ctx
                if body.log_type != LEAGUE_INTERVIEW or body.student_id != league_application.student_id or body.class_id != cls.id:
                    raise AppException("谈话记录与入团申请不匹配", 409)
                league_application = await league_workflow.repo.application_by_id(session, league_application.id, lock=True)
                if league_application.interview_log_id:
                    raise AppException("已有谈话记录，请继续整理该记录", 409)
                todo = None
            else:
                pair = await todos.assigned_todo(session, todo_id, user.user_id, lock=True)
                if pair is None:
                    raise AppException("待办不存在或无权办理", 404)
                todo, assignee = pair
                self.validate_communication_todo(body, todo, assignee)
                if await context(session, todo.source_id, todo.todo_type_key, user, permission) is None:
                    raise AppException("无权办理沟通待办", 403)
                start, end = interview_period(todo)
                if not start <= body.date < end:
                    raise AppException("记录日期不属于本次沟通周期", 422)
        result = await repository.save(session, body, user, log_id)
        if body.log_type == LEAGUE_INTERVIEW:
            from uuid import UUID
            log = await repository.require_log(session, UUID(str(result["id"])), user, permission)
            if league_application:
                league_application.interview_log_id = log.id
                session.add(league_application)
                await session.flush()
            if not body.recordings and log.portrait_summary_status_code == "manual":
                await league_workflow.finish_interview(session, log, user)
        from app.modules.duty_eight.review_service import reconcile_log
        await reconcile_log(session, user, body)
        if todo:
            from uuid import UUID
            from .todo_repository import link_log
            await link_log(session, todo, UUID(str(result["id"])), user.user_id)
            await todos.finish(session, todo, status_code="completed", user_id=user.user_id)
        return result

    @staticmethod
    def validate_communication_todo(body, todo, assignee):
        from .todo_types import INTERVIEW, MONTHLY_INTERVIEW, MANUAL_MONTHLY_INTERVIEW, MONTHLY_HOME_VISIT
        if todo.status_code != "pending" or assignee.status_code != "pending":
            raise AppException("沟通待办已结束，请返回待办查看办理记录", 409)
        if (todo.todo_type_key not in {INTERVIEW, MONTHLY_INTERVIEW, MANUAL_MONTHLY_INTERVIEW, MONTHLY_HOME_VISIT}
                or body.log_type != ("家访" if todo.todo_type_key == MONTHLY_HOME_VISIT else "访谈")
                or body.student_id != todo.source_id):
            raise AppException("学生或日志类型与沟通待办不一致，请从原待办重新打开", 409)

    async def ensure_portrait_sources_ready(self, session, user, student_id, org_id, cutoff):
        from .portrait_source_repository import ensure_ready
        await ensure_ready(session, user, student_id, org_id, cutoff)

    async def confirmed_portrait_sources(self, session, user, student_id, org_id, cutoff):
        """画像适配器的只读契约：只返回当前调用人可读、校对与身份校验通过且来源指纹一致的 AI 摘要。"""
        from .portrait_source_repository import confirmed_sources
        return await confirmed_sources(session, user, student_id, org_id, cutoff)

    async def recent_student_interviews(self, session, user, student_id, org_id, *, include_excluded=False):
        """仅提供画像最近动态需要的访谈元数据。"""
        from app.framework.harness_context import is_model_request

        if "class_log:detail" not in user.permissions or is_model_request():
            return []
        return await repository.recent_student_interviews(session, user, student_id, org_id, include_excluded=include_excluded)

    async def call(self, method, user, *args, permission=None, write=False, **kwargs):
        if permission and f"class_log:{permission}" not in user.permissions:
            raise AppException(f"缺少权限：class_log:{permission}", 403)
        async with get_session_context() as session:
            if method == "list_logs" and args[0].include_todos and not kwargs.get("parent"):
                from .todo_plan_service import list_logs
                result = await list_logs(session, args[0], user)
            else:
                result = (await self.save_in_session(session, *args, user=user, **kwargs) if method == "save"
                          else await getattr(repository, method)(session, *args, user=user, **kwargs))
            if write:
                await session.commit()
            return result


service = ClassLogService()
