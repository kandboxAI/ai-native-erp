from datetime import datetime, time
from app.core.exceptions import AppException
from app.framework.datetime_local import local_now, to_local_datetime, LOCAL_TIMEZONE
from app.framework.db.session import get_session_context
from . import repository as repo
from .schemas import SLOTS


def report_status(day, slot, reported_at):
    # 08:30 这一分钟仍视为按时；不信任客户端时钟，往日补录记迟到。
    cutoff = datetime.combine(day, time(8, 31), tzinfo=LOCAL_TIMEZONE)
    return "迟到报备" if slot == "am" and to_local_datetime(reported_at) >= cutoff else "已报备"


class HygieneService:
    async def options(self, user, teacher=False, action="list"):
        async with get_session_context() as session:
            if teacher:
                await repo.require_teacher(session, user)
            return {**await repo.options(session, user, action, teacher), "slots": SLOTS,
                "today": str(local_now().date()), "server_time": local_now().strftime("%H:%M"),
                "reporter": await repo.actor(session, user)}

    async def students(self, user, class_id, day, teacher=False):
        async with get_session_context() as session:
            if teacher:
                await repo.require_teacher(session, user)
            cls = await repo.require_class(session, class_id, user, "list", teacher)
            return await repo.students(session, cls, day)

    async def list(self, user, params, teacher=False):
        async with get_session_context() as session:
            if teacher:
                await repo.require_teacher(session, user)
                if params.class_id:
                    await repo.require_class(session, params.class_id, user, "list", True)
            return await repo.list_reports(session, params, user, teacher)

    async def detail(self, user, report_id):
        async with get_session_context() as session:
            return await repo.item(session, await repo.require_report(session, report_id, user, "detail"))

    async def save(self, user, body, report_id=None, teacher=False):
        async with get_session_context() as session:
            if teacher:
                await repo.require_teacher(session, user)
                if body.date != local_now().date():
                    raise AppException("小程序只允许报备今天的卫生情况", 422)
            action = "update" if report_id else "create"
            row = await repo.require_report(session, report_id, user, action, lock=True) if report_id else None
            if row and row.version != body.expected_version:
                raise AppException("记录已更新，请刷新后重试", 409)
            cls = await repo.require_class(session, body.class_id, user, action, teacher, lock=True)
            if await repo.duplicate(session, body, report_id):
                raise AppException("该班级当天此时段已报备，请勿重复提交", 409)
            assignment = await repo.assignment(session, cls.id)
            if assignment is None and (row is None or row.class_id != cls.id):
                raise AppException("该班级尚未分配公共区卫生责任区域，请联系管理人员配置", 422)
            area = row.area if row and row.class_id == cls.id else assignment.area
            name = ""
            if body.duty_student_id:
                roster = await repo.students(session, cls, body.date)
                found = next((p for p in roster if p["value"] == str(body.duty_student_id)), None)
                if found is None:
                    raise AppException("值日生不属于该班级在报备日期的有效学生", 422)
                name = found["label"]
            at = row.reported_at if row else local_now()
            result = await repo.persist(session, body, cls, area, name, await repo.actor(session, user),
                report_status(body.date, body.slot_key, at), at, user, row, teacher)
            await session.commit()
            return result

    async def assign(self, user, body):
        async with get_session_context() as session:
            cls = await repo.require_class(session, body.class_id, user, "assignment", lock=True)
            row = await repo.assignment(session, cls.id)
            if (row and row.version != body.expected_version) or (row is None and body.expected_version is not None):
                raise AppException("责任区域配置已更新，请刷新后重试", 409)
            result = await repo.persist_assignment(session, cls, body, user, row)
            await session.commit()
            return result

    async def delete(self, user, report_id, version):
        async with get_session_context() as session:
            row = await repo.require_report(session, report_id, user, "delete", lock=True)
            if row.version != version:
                raise AppException("记录已更新，请刷新后重试", 409)
            result = await repo.soft_delete(session, row, user)
            await session.commit()
            return result


service = HygieneService()
