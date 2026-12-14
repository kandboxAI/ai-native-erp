from pydantic import ValidationError
from app.core.exceptions import AppException
from app.core.validation import format_validation_errors
from app.framework.db.session import get_session_context
from . import attendance_repository as repository
from .attendance_schemas import AttendanceSave, AttendanceRosterQuery, AttendanceCorrection


class AttendanceService:
    @staticmethod
    def require(user, action):
        permission = f"attendance:{action}"
        if permission not in user.permissions:
            raise AppException(f"缺少权限：{permission}", status_code=403)

    @staticmethod
    def validate(model, payload):
        try:
            return model.model_validate(payload)
        except ValidationError as exc:
            raise AppException(format_validation_errors(exc.errors()), status_code=422) from exc

    async def options(self, user, keyword=""):
        self.require(user, "list")
        async with get_session_context() as session:
            return await repository.options(session, user, keyword)

    async def roster(self, payload, user):
        self.require(user, "list")
        item = self.validate(AttendanceRosterQuery, payload)
        async with get_session_context() as session:
            return await repository.roster(session, item, user)

    async def take(self, payload, user):
        item = self.validate(AttendanceSave, payload)
        async with get_session_context() as session:
            data = await repository.save(session, item, user)
            await session.commit()
            return data

    async def list(self, params, user, records=False, abnormal=True):
        self.require(user, "list")
        async with get_session_context() as session:
            return await (repository.records_list(session, params, user, abnormal=abnormal) if records else repository.sessions_list(session, params, user))

    async def detail(self, session_id, user):
        self.require(user, "detail")
        from .attendance_schemas import AttendanceQuery
        params = AttendanceQuery(session_id=session_id, page_size=100)
        async with get_session_context() as session:
            parents = await repository.sessions_list(session, params, user, permission="attendance:detail")
            if not parents["items"]:
                raise AppException("场次不存在或无权查看", status_code=404)
            records = await repository.records_list(session, params, user, abnormal=False, permission="attendance:detail")
            # 班级可大于100人，详情读取全部名单，不截断。
            items = records["items"]
            while len(items) < records["total"]:
                params.page += 1
                more = await repository.records_list(session, params, user, abnormal=False, permission="attendance:detail")
                items.extend(more["items"])
            return {"session": parents["items"][0], "records": items}

    async def summary(self, params, user):
        self.require(user, "list")
        async with get_session_context() as session:
            return await repository.summary(session, params, user)

    async def correct(self, record_id, payload, user, clear=False):
        self.require(user, "delete" if clear else "update")
        item = self.validate(AttendanceCorrection, payload)
        async with get_session_context() as session:
            data = await repository.correct(session, record_id, item, user, clear)
            await session.commit()
            return data

    async def notify_parent(self, record_id, user):
        self.require(user, "update")
        async with get_session_context() as session:
            data = await repository.notify_parent(session, record_id, user)
            await session.commit()
            return data


attendance_service = AttendanceService()
