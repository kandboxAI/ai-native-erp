import logging
from uuid import UUID

from sqlmodel import select

from app.core.exceptions import AppException
from app.auth.scope_filters import resolve_effective_data_scope, resolve_write_org_id
from app.framework.db.session import get_session_context
from . import repository
from .models import EduSafetyIncident, EduSafetyIncidentStudent
from .schemas import NEXT_STATUS

logger = logging.getLogger(__name__)


class SafetyIncidentService:
    def __init__(self, hazard=False):
        self.hazard = hazard

    def require(self, user, action):
        prefix = "student_hazard" if self.hazard else "safety_incident"
        key = f"{prefix}:{action}"
        if key not in user.permissions:
            raise AppException(f"缺少权限：{key}", 403)
        return key

    async def read(self, method, user, *args, action="list"):
        permission = self.require(user, action)
        async with get_session_context() as session:
            return await getattr(repository, method)(session, *args, user=user, permission=permission)

    async def create(self, body, user):
        key = self.require(user, "create")
        async with get_session_context() as session:
            cls = await repository.require_class(session, body.class_id, user, key) if body.class_id else None
            if cls is None and resolve_effective_data_scope(user, key) == "related":
                raise AppException("当前数据范围须选择有权操作的班级", 403)
            org_id = cls.org_id if cls else resolve_write_org_id(user, None, key)
            names = dict(await repository.class_students(session, cls, body.happened_at.date())) if cls else {}
            if any(sid not in names for sid in body.student_ids):
                raise AppException("涉及学生在发生日期不属于所选班级", 422)
            reporter = await repository.actor_name(session, user)
            result = await repository.create(session, body, cls, names, reporter, user, org_id=org_id,
                                             kind="hazard" if self.hazard else "incident")
            if self.hazard:
                await session.commit()
                return result
            try:
                async with session.begin_nested():
                    from app.modules.education.family_notice import notify_safety_staff
                    incident = await session.get(EduSafetyIncident, UUID(result["id"]))
                    if incident is not None:
                        await notify_safety_staff(session, incident, user.user_id)
            except Exception:
                logger.exception("safety staff notice skipped")
            await session.commit()
            return result

    async def _notify_parents(self, session, row, note: str, created_by: UUID) -> int:
        """按涉事学生向监护人发送安全事件通知；同一事件每位学生只发一次。"""
        text = (note or "").strip()
        if not text:
            raise AppException("联系家长时必须填写处理说明")
        from app.modules.education.family_notice import notify_safety_parent

        students = (
            await session.exec(
                select(EduSafetyIncidentStudent).where(EduSafetyIncidentStudent.incident_id == row.id)
            )
        ).all()
        sent = 0
        for student in students:
            result = await notify_safety_parent(
                session, row, student.student_id, student.student_name, text, created_by
            )
            if result is not None and result.created:
                sent += result.recipient_count
        return sent

    async def process(self, incident_id, body, user):
        key = self.require(user, "accept" if body.to_status == "已处置" else "process")
        if self.hazard and body.parent_contacted:
            raise AppException("隐患上报不发送家长通知", 422)
        async with get_session_context() as session:
            row = await repository.require_incident(session, incident_id, user, key, lock=True)
            if row.version != body.expected_version:
                raise AppException("记录已更新，请刷新后重试", 409)
            if NEXT_STATUS.get(row.status) != body.to_status:
                raise AppException("请按上报、处置、待验收、已处置顺序办理", 409)
            actor = await repository.actor_name(session, user)
            result = await repository.process(session, row, body, actor, user)
            # 勾选「联系家长」时，用本次处理说明同步写入家长端通知。
            if body.parent_contacted:
                result["parent_notice_sent"] = await self._notify_parents(
                    session, row, body.note, user.user_id
                )
            await session.commit()
            return result

    async def notify_parent(self, incident_id, note, user):
        text = (note or "").strip()
        if not text:
            raise AppException("请填写要发给家长的说明")
        if "*:*:*" in user.permissions or "safety_incident:process" in user.permissions:
            permission = "safety_incident:process"
        elif "safety_incident:accept" in user.permissions:
            permission = "safety_incident:accept"
        else:
            raise AppException("缺少权限：safety_incident:process", 403)
        async with get_session_context() as session:
            row = await repository.require_incident(session, incident_id, user, permission, lock=True)
            sent = await self._notify_parents(session, row, text, user.user_id)
            row.parent_contacted = True
            session.add(row)
            await session.commit()
            return {"id": str(row.id), "sent": sent}


service = SafetyIncidentService()
hazard_service = SafetyIncidentService(hazard=True)
