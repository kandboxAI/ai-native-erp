"""团委工作：维护团籍与领证月份，按团青进度发送学生通知。"""

from __future__ import annotations

from datetime import date
from typing import Literal
from uuid import UUID, uuid4
import logging

from redis.exceptions import RedisError

from pydantic import BaseModel, Field

from app.auth.schemas import AuthenticatedUser
from app.core.exceptions import AppException
from app.framework.db.session import get_session_context
from app.framework.db.models import utc_now
from app.framework.datetime_local import local_now
from app.core.rate_limit import enforce_fixed_window_rate_limit
from app.framework.harness_context import is_model_request

from . import league_repository
from .models import EduStuLeagueApplication
from .repository import repository

LEAGUE_FEE_SCENE_KEY = "education.league.notice"
logger = logging.getLogger(__name__)


def require_draft_access(user, *, writing=False):
    if writing and is_model_request():
        raise AppException("请由老师在团委工作页面起草或保存文书", 403)
    for permission in ("student:list", "student:update", league_repository.DRAFT_PERMISSION):
        if permission not in user.permissions:
            raise AppException("缺少入团文书起草权限", 403)


LEAGUE_NEXT_STATUS = {
    "volunteer_submitted": "volunteer_received",
    "interview_completed": "volunteer_received",  # 旧流程已交书且谈话完成，仍须团委确认收件。
    "volunteer_received": "joined",
}


class LeagueFeeReminderPayload(BaseModel):
    stages: list[Literal["not_applied", "application_submitted", "rejected", "interview_pending", "volunteer_pending", "volunteer_submitted", "interview_completed", "volunteer_received", "joined"]] = Field(default_factory=lambda: ["joined"], min_length=1)
    title: str = Field(min_length=1, max_length=128)
    content: str = Field(min_length=1, max_length=2000)


class LeagueFeeReminderResult(BaseModel):
    member_count: int
    recipient_count: int
    unmatched_names: list[str] = Field(default_factory=list)


class LeagueService:
    async def save_certificate_month(self, student_id: UUID, received_on: date | None, user: AuthenticatedUser) -> None:
        async with get_session_context() as session:
            await league_repository.save_certificate_month(session, student_id, received_on, user)
            await session.commit()

    async def draft(self, student_id: UUID, field: str, user: AuthenticatedUser) -> dict:
        require_draft_access(user)
        async with get_session_context() as session:
            student, progress = await league_repository.get_progress(session, student_id, user, permission=league_repository.DRAFT_PERMISSION)
            return {"content": getattr(progress, field) if progress and progress.org_id == student.org_id else None}

    async def save_draft(self, student_id: UUID, field: str, content: str, user: AuthenticatedUser) -> None:
        require_draft_access(user, writing=True)
        async with get_session_context() as session:
            student, progress = await league_repository.lock_progress(session, student_id, user, permission=league_repository.DRAFT_PERMISSION)
            if progress is None:
                if not content:
                    return
                progress = EduStuLeagueApplication(
                    student_id=student.id, org_id=student.org_id,
                    status_code="not_applied", created_by=user.user_id,
                )
            if progress.org_id != student.org_id:
                raise AppException("学生组织已变化，无法保存原组织的团员文书", 409)
            setattr(progress, field, content or None)
            progress.updated_at, progress.updated_by = utc_now(), user.user_id
            session.add(progress)
            await session.commit()

    async def generate_draft(self, student_id: UUID, kind: str, user: AuthenticatedUser) -> dict:
        require_draft_access(user, writing=True)
        if kind not in {"application", "volunteer"}:
            raise AppException("不支持的文书类型", 422)
        from . import league_draft_llm
        from .student_portrait_service import student_portrait_service

        async with get_session_context() as session:
            student, _ = await league_repository.lock_progress(session, student_id, user, permission=league_repository.DRAFT_PERMISSION)
            reference = await student_portrait_service.writing_reference(session, user, student.id)
        # 完整文本只在后端读取；预检没有可用资料时不占用生成额度。
        league_draft_llm.writing_text(reference["plain_text"])
        token = uuid4().hex
        try:
            acquired = await league_repository.acquire_draft_generation(user, student_id, kind, token)
        except RedisError:
            raise AppException("起草服务暂时不可用，请稍后重试", 503) from None
        if not acquired:
            raise AppException("该生的这份文书正在生成，请勿重复提交", 409)
        try:
            await enforce_fixed_window_rate_limit(namespace="league-draft-teacher",
                key_parts=[str(user.tenant_id), user.tenant_schema, str(user.user_id)], limit=20, window_seconds=3600,
                message="本小时起草次数已达上限，请稍后再试")
            await enforce_fixed_window_rate_limit(namespace="league-draft-student",
                key_parts=[str(user.tenant_id), user.tenant_schema, str(student_id), kind], limit=1, window_seconds=60,
                message="同一份文书请间隔一分钟再生成")
            content, model = await league_draft_llm.generate(kind, reference["plain_text"])
            async with get_session_context() as session:
                fresh_student, _ = await league_repository.lock_progress(session, student_id, user, permission=league_repository.DRAFT_PERMISSION)
                fresh = await student_portrait_service.writing_reference(session, user, fresh_student.id)
                if fresh["org_id"] != reference["org_id"] or fresh["portrait_id"] != reference["portrait_id"]:
                    raise AppException("生成期间学生或文本画像已更新，请重新起草", 409)
            logger.info("入团文书起草完成 user_id=%s student_id=%s kind=%s portrait_id=%s model=%s",
                user.user_id, student_id, kind, reference["portrait_id"], model)
            return {"content": content, "portrait_version": reference["version_no"]}
        except RedisError:
            raise AppException("起草服务暂时不可用，请稍后重试", 503) from None
        finally:
            try:
                await league_repository.release_draft_generation(user, student_id, kind, token)
            except RedisError:
                logger.warning("入团文书生成锁释放失败，将自动过期 student_id=%s", student_id)

    async def mobile_drafts(self, user: AuthenticatedUser) -> list[dict]:
        async with get_session_context() as session:
            rows = await league_repository.own_drafts(session, user)
            if not rows:
                raise AppException("当前账号没有可查看的本人学生档案", 403)
            from .league_generation_repository import states
            from .league_generation_service import available
            jobs = await states(session, [row[3] for row in rows])
            return [
                {"student_no": student_no, "application": application, "volunteer": volunteer,
                 "student_id": str(student_id), "status": "joined" if political == "共青团员" else ("not_applied" if status == "application_submitted" and workflow_id is None else (status or "not_applied")),
                 "application_text": application_text,
                 "application_id": str(application_id) if application_id else None,
                 "has_approval": workflow_id is not None,
                 "generation": {kind: available(kind, status or 'not_applied', content,
                    jobs.get((student_id, kind)), political) for kind, content in (
                        ('application', application), ('volunteer', volunteer))}}
                for student_no, application, volunteer, student_id, political, status,
                    application_text, workflow_id, application_id in rows
            ]

    async def progress(self, user: AuthenticatedUser) -> dict[str, str]:
        async with get_session_context() as session:
            rows = await league_repository.list_progress(session, user)
            return {
                str(student_id): "application_approving" if status == "application_submitted" and workflow_id else status
                for student_id, status, workflow_id in rows
            }

    async def advance(self, student_ids: list[UUID], target: str, user: AuthenticatedUser, *, join_date: date | None = None) -> dict[str, int]:
        async with get_session_context() as session:
            candidates = []
            registration_orgs = set()
            for student_id in sorted(set(student_ids)):
                student, progress = await league_repository.lock_progress(session, student_id, user)
                if student.status_code != "enrolled" or student.political_status in {"共青团员", "中共党员"}:
                    raise AppException("仅可为尚未入团的在籍学生办理", 409)
                if progress and progress.org_id != student.org_id:
                    raise AppException("学生组织已变化，无法继续原组织的入团办理", 409)
                current = progress.status_code if progress else "not_applied"
                if target in {"volunteer_received", "joined"} and (not progress or not progress.interview_log_id):
                    raise AppException("须完成团委谈心谈话并由学生确认上交志愿书后才能办理", 409)
                if target == "volunteer_received":
                    interview_todo = await league_repository.interview_todo(session, progress.id)
                    if not interview_todo or interview_todo.status_code != "completed":
                        raise AppException("谈心谈话尚未完成，不能确认收到志愿书", 409)
                if LEAGUE_NEXT_STATUS.get(current) != target:
                    raise AppException("所选学生的办理阶段不一致或已变化，请刷新后重试", 409)
                if target in {"volunteer_received", "joined"} and "student_league:register" not in user.permissions:
                    raise AppException("缺少团委登记权限", 403)
                if target == "volunteer_received" and not await league_repository.application_in_scope_for_registration(
                        session, progress.id, user, receipt_only=True):
                    raise AppException("学生不在当前账号的志愿书确收范围内", 403)
                if target == "joined":
                    if not await league_repository.application_in_scope_for_registration(session, progress.id, user):
                        raise AppException("学生不在当前账号的入团登记范围内", 403)
                    registration_orgs.add(student.org_id)
                candidates.append((student, progress))

            updated_at = utc_now()
            today = local_now().date()
            joined_on = (join_date or today).replace(day=1)
            if target == "joined" and joined_on > today:
                raise AppException("入团月份不能晚于当前月份", 422)
            for student, progress in candidates:
                if progress is None:
                    progress = EduStuLeagueApplication(
                        student_id=student.id, org_id=student.org_id,
                        status_code=target, created_by=user.user_id,
                    )
                progress.org_id = student.org_id
                progress.status_code = target
                progress.updated_at, progress.updated_by = updated_at, user.user_id
                session.add(progress)
                if target == "volunteer_received":
                    registration_orgs.add(student.org_id)
                if target == "joined":
                    student.political_status = "共青团员"
                    student.league_join_date = joined_on
                    student.updated_at, student.updated_by = updated_at, user.user_id
                    session.add(student)
            if registration_orgs:
                from .league_workflow import sync_registration
                for org_id in sorted(registration_orgs):
                    await sync_registration(session, org_id, user.user_id)
            await session.commit()
            return {"updated_count": len(candidates)}

    async def remind_fees(self, payload: LeagueFeeReminderPayload, current_user: AuthenticatedUser) -> LeagueFeeReminderResult:
        permission = "student:list"
        if permission not in current_user.permissions:
            raise AppException(f"缺少权限：{permission}", status_code=403)
        async with get_session_context() as session:
            rows = await league_repository.notice_accounts(session, current_user, payload.stages)
            user_ids = []
            unmatched = []
            for name, user_id in rows:
                if user_id:
                    user_ids.append(user_id)
                else:
                    unmatched.append(name or "未命名学生")
            if not rows:
                raise AppException("所选团青进度下没有可通知的在籍学生")
            if not user_ids:
                raise AppException("所选学生都没有登录账号，无法发送通知")
            await self._ensure_scene(session)
            from app.modules.notification_center.service import notify

            result = await notify(
                session,
                scene_key=LEAGUE_FEE_SCENE_KEY,
                recipients=user_ids, recipient_limit=user_ids,
                payload={"title": payload.title.strip(), "content": payload.content.strip()},
                org_id=current_user.org_id,
                event_key=f"{LEAGUE_FEE_SCENE_KEY}:{uuid4().hex}"[:128],
                source_module_code="education",
                created_by=current_user.user_id,
            )
            if result.skipped_reason:
                raise AppException(self._skip_message(result.skipped_reason))
            await session.commit()
        return LeagueFeeReminderResult(member_count=len(rows), recipient_count=result.recipient_count, unmatched_names=unmatched)

    @staticmethod
    async def _ensure_scene(session) -> None:
        from app.modules.notification_center.repository import repository as notification_repository
        from app.modules.notification_center.tenant_setup import setup_tenant

        scene = await notification_repository.scene_by_key(session, LEAGUE_FEE_SCENE_KEY)
        if scene is None or not scene.is_active:
            await setup_tenant(session, None)

    @staticmethod
    def _skip_message(reason: str) -> str:
        if reason == "no_recipients":
            return "没有可接收通知的学生账号"
        if reason == "scene_disabled":
            return "团员通知已停用"
        return "团员通知场景未开通"


league_service = LeagueService()
