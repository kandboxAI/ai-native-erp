"""生成学生画像：先读取一次档案，再调用模型，最后写入静态快照。"""

from uuid import UUID

from app.auth.schemas import AuthenticatedUser
from app.auth.scope_filters import ensure_org_access
from app.core.exceptions import AppException
from app.framework.db.session import get_session_context
from app.framework.db.models import utc_now
from app.framework.harness_context import is_model_request
from . import student_portrait_repository as repository
from app.modules.class_log.service import service as class_logs

from .student_portrait_llm import build_portrait_facts, complete_portrait, source_counts
from .student_portrait_repository import insert_portrait, visible_student
from .student_portrait_text import editable_portrait_text, parse_edited_portrait
from .student_repository import profile


class StudentPortraitService:
    async def writing_reference(self, session, user: AuthenticatedUser, student_id):
        self._require(user, "student:list")
        student = await visible_student(session, user, student_id, "student:list")
        return await self.league_writing_reference(session, student)

    async def league_writing_reference(self, session, student):
        """EDU文书专用只读契约：调用方先校验本人身份或已批准流程，不向学生接口返回画像正文。"""
        version = await repository.latest_writing_text(session, student)
        if version is None or not (version[2] or "").strip():
            raise AppException("该生尚无完整文本画像，请先生成学生画像；学生仍可查看通用写作模板", 409)
        return {"portrait_id": version[0], "version_no": version[1], "plain_text": version[2], "org_id": student.org_id}

    async def latest(self, user: AuthenticatedUser, student_id: str):
        self._require(user, "student:list")
        async with get_session_context() as session:
            student = await visible_student(session, user, student_id, "student:list")
            versions, _ = await repository.versions(session, student, page_size=1)
            if not versions:
                return None
            version = versions[0]
            result = await repository.revision_payload(session, version)
            result["editable_text"] = editable_portrait_text(version.plain_text, result.get("items", []))
            sources = await class_logs.confirmed_portrait_sources(session, user, student.id, student.org_id, utc_now())
            result["changed_interview_count"] = await repository.changed_interviews(session, version.id, sources)
            return result

    async def interview_guide(self, session, user: AuthenticatedUser, student_id: str):
        """只读取授权学生最新画像版本的访谈提纲。"""
        self._require(user, "student:list")
        student = await visible_student(session, user, student_id, "student:list")
        versions, _ = await repository.versions(session, student, page_size=1)
        if not versions:
            raise AppException("该生尚无学生画像，请先生成画像", 409)
        version = versions[0]
        if version.scope_revision != student.portrait_scope_revision:
            raise AppException('画像取数范围已变化，请先重新生成画像和访谈提纲', 409)
        guide = await repository.read_interview_guide(session, version)
        if guide is None:
            raise AppException("当前画像尚无访谈提纲，请先更新学生画像", 409)
        return guide, version.id, version.version_no, student.org_id

    async def generate(self, user: AuthenticatedUser, student_id: str):
        self._require(user, "student:update")
        self._require(user, "student:list")
        async with get_session_context() as session:
            student = await visible_student(session, user, student_id, "student:update")
            payload = await profile(session, student.id, user)
            from .student_portrait_scope_repository import filter_profile
            payload = await filter_profile(session, student, payload)
            scope_revision = student.portrait_scope_revision
            cutoff = utc_now()
            await class_logs.ensure_portrait_sources_ready(session, user, student.id, student.org_id, cutoff)
            interviews = await class_logs.confirmed_portrait_sources(session, user, student.id, student.org_id, cutoff)
            facts = build_portrait_facts(payload)
            facts["访谈"] = [{"日期": s["date"], "访谈总结": s["summary"], "摘要已截取": s["is_truncated"]} for s in interviews]
            counts = source_counts(payload)
            counts["interviews"] = len(interviews)
            org_id, student_key = student.org_id, student.id
        parsed = await complete_portrait(facts)
        async with get_session_context() as session:
            student = await visible_student(session, user, student_key, "student:update", lock=True)
            if student.org_id != org_id:
                raise AppException("学生不存在或无权访问", 404)
            if student.portrait_scope_revision != scope_revision:
                raise AppException('生成期间画像取数范围已变化，请重新生成', 409)
            await class_logs.ensure_portrait_sources_ready(session, user, student.id, student.org_id, cutoff)
            fresh = await class_logs.confirmed_portrait_sources(session, user, student.id, student.org_id, cutoff)
            if [(s["log_id"], s["hash"]) for s in fresh] != [(s["log_id"], s["hash"]) for s in interviews]:
                raise AppException("生成期间访谈依据或权限已变化，请重新生成", 409)
            row = await insert_portrait(session, user, student, parsed, counts,
                cutoff=cutoff, sources=interviews, facts=facts)
            result = await repository.revision_payload(session, row)
            await session.commit()
            return result

    async def edit(self, user: AuthenticatedUser, student_id, base_portrait_id, text: str):
        if is_model_request():
            raise AppException("画像编辑仅供人工使用", 403)
        self._require(user, "student:list")
        self._require(user, "student:update")
        async with get_session_context() as session:
            student = await visible_student(session, user, student_id, "student:update", lock=True)
            await visible_student(session, user, student_id, "student:list")
            versions, _ = await repository.versions(session, student, page_size=1)
            if not versions or versions[0].id != base_portrait_id:
                raise AppException("画像已有新版本，请重新打开编辑器", 409)
            base = versions[0]
            if base.scope_revision != student.portrait_scope_revision:
                raise AppException('画像取数范围已变化，请重新生成后再编辑', 409)
            previous = await repository.revision_payload(session, base)
            text = text.strip()
            if text == editable_portrait_text(base.plain_text, previous["items"]).strip():
                raise AppException("画像内容没有变化", 422)
            parsed = parse_edited_portrait(text)
            parsed["model_name"] = base.model_name
            # 旧正文可能没有「简历自我评价」章节：保留上一版，避免编辑画像时被清空。
            if not parsed.get("resume_self_intro"):
                parsed["resume_self_intro"] = getattr(base, "resume_self_intro", "") or ""
            parsed["interview_guide"] = await repository.read_interview_guide(session, base)
            sources = [
                {"log_id": UUID(row["log_id"]), "hash": row["source_hash_snapshot"],
                 "recording_ids": [UUID(row["recording_id"])] if row["recording_id"] else []}
                for row in previous["sources"]
            ]
            row = await insert_portrait(session, user, student, parsed, base.source_counts,
                cutoff=base.source_cutoff_at, sources=sources, facts=base.facts_snapshot)
            result = await repository.revision_payload(session, row)
            await session.commit()
            return result

    async def history(self, user, student_id, page=1, page_size=20):
        self._require(user, "student:list")
        async with get_session_context() as session:
            student = await visible_student(session, user, student_id, "student:list")
            versions, total = await repository.versions(session, student, page=page, page_size=page_size)
            return {"items": [repository.version_metadata(v) for v in versions],
                "total": total, "page": page, "page_size": page_size}

    async def send_to_guardians(self, user, student_id, portrait_id):
        if is_model_request():
            raise AppException("请由人工确认发送画像", 403)
        for permission in ("student:list", "student:update", "notification_center:publish"):
            self._require(user, permission)
        from .family_notice import send_student_portrait

        async with get_session_context() as session:
            student = await visible_student(session, user, student_id, "student:update", lock=True)
            await visible_student(session, user, student_id, "student:list")
            ensure_org_access(user, student.org_id, "notification_center:publish")
            versions, _ = await repository.versions(session, student, portrait_id=portrait_id, page_size=1)
            if not versions:
                raise AppException("画像版本不存在或无权访问", 404)
            if not versions[0].plain_text.strip():
                raise AppException("该版本没有可发送的画像正文", 409)
            student_name, class_id, class_name = await repository.notice_context(session, student)
            result = await send_student_portrait(session, portrait=versions[0], student_name=student_name,
                class_id=class_id, class_name=class_name, actor=user.user_id)
            await session.commit()
            return result

    async def revision(self, user, student_id, portrait_id):
        self._require(user, "student:list")
        async with get_session_context() as session:
            student = await visible_student(session, user, student_id, "student:list")
            versions, _ = await repository.versions(session, student, portrait_id=portrait_id)
            if not versions:
                raise AppException("画像版本不存在或无权访问", 404)
            return await repository.revision_payload(session, versions[0])

    @staticmethod
    def _require(user: AuthenticatedUser, permission: str) -> None:
        if permission not in user.permissions:
            raise AppException(f"缺少权限：{permission}", status_code=403)


student_portrait_service = StudentPortraitService()
