"""学生作品业务：建档、评分、发布与移动端查看。"""

import math
import hashlib
from pathlib import Path
from uuid import UUID

from app.modules.education.settings import get_settings
from app.core.exceptions import AppException
from app.auth.data_scope import effective_data_scope
from app.auth.scope_filters import ensure_org_access
from app.modules.file.service import service as file_service
from app.framework.datetime_local import format_display_datetime, local_now
from app.framework.db.models import utc_now
from app.framework.db.session import get_session_context

from . import attachment_bridge
from .attachment_bridge import BUSINESS_STUDENT_WORK, SCENE_WORK_COVER, SCENE_WORK_MATERIAL
from .evaluation_support import parse_uuid
from .guardian_repository import guardian_repository
from .student_work_models import EduStudentWork, EduStudentWorkAttachment
from .student_work_repository import student_work_repository as repo
from .student_work_storage import delete as delete_legacy_file
from .student_work_storage import resolve_path as resolve_legacy_path

PERM_VIEW = "education:student-work:view"
PERM_MANAGE = "education:student-work:manage"
PERM_PUBLISH = "education:student-work:publish"

STATUS_LABELS = {"pending": "待评分", "scored": "已评分", "published": "已发布"}

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp", ".svg"}
COVER_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
VIDEO_EXTENSIONS = {".mp4", ".mov", ".avi", ".mkv", ".webm", ".m4v"}
SHEET_EXTENSIONS = {".xls", ".xlsx", ".csv"}
MATERIAL_EXTENSIONS = IMAGE_EXTENSIONS | VIDEO_EXTENSIONS | SHEET_EXTENSIONS | {
    ".doc", ".docx", ".pdf", ".ppt", ".pptx", ".txt", ".zip", ".rar", ".7z", ".psd", ".ai",
}
MATERIAL_TYPE_LABELS = {"image": "图片", "video": "视频", "sheet": "表格", "document": "文档"}


def material_type_of(extension: str) -> str:
    if extension in IMAGE_EXTENSIONS:
        return "image"
    if extension in VIDEO_EXTENSIONS:
        return "video"
    if extension in SHEET_EXTENSIONS:
        return "sheet"
    return "document"


def size_label_of(size: int) -> str:
    if size < 1024:
        return f"{size} B"
    if size < 1024 * 1024:
        return f"{math.ceil(size / 1024)} KB"
    return f"{size / 1024 / 1024:.1f} MB"


class StudentWorkService:
    # ───────── 数据范围 ─────────
    @staticmethod
    def scope_of(user) -> str:
        permissions = user.permissions or []
        if PERM_MANAGE in permissions or PERM_PUBLISH in permissions:
            key = PERM_MANAGE if PERM_MANAGE in permissions else PERM_PUBLISH
            return "all" if effective_data_scope(key, user.permission_scopes) in {"all", "organization"} else "teacher"
        if user.is_guardian:
            return "guardian"
        if PERM_VIEW in permissions:
            return "student"
        return "none"

    async def _visible_student_ids(self, session, user) -> list[UUID]:
        if user.is_guardian:
            guardian = await guardian_repository.guardian_of_user(session, user.user_id)
            if guardian is not None:
                rows = await guardian_repository.wards(session, guardian.id)
                return list({student.id for _link, student in rows})
        return await repo.students_of_party(session, user.party_id)

    async def _restriction(self, session, user, scope: str) -> dict:
        if scope == "all":
            return {"instructor_user_id": None, "student_ids": None, "published_only": False, "user": user}
        if scope == "teacher":
            return {"instructor_user_id": user.user_id, "student_ids": None, "published_only": False, "user": user}
        student_ids = await self._visible_student_ids(session, user) if scope != "none" else []
        return {
            "instructor_user_id": None,
            "student_ids": student_ids,
            "published_only": scope in ("student", "guardian"),
            "user": user,
        }

    # ───────── 选项 ─────────
    async def options(self, user):
        scope = self.scope_of(user)
        async with get_session_context() as session:
            current = await repo.current_teacher(session, user)
            students = await repo.student_options(session, local_now().date(), user=user, limited=scope == "teacher",
                student_ids=await self._visible_student_ids(session, user) if scope in {"guardian", "student", "none"} else None)
            majors = await repo.student_majors(session, [student.id for student, _p, _k in students])
            teachers = await repo.teacher_options(session, user=user, limited=scope != "all")
            classes = await repo.class_options(session, user=user, limited=scope == "teacher")
        return {
            "students": [
                {
                    "id": str(student.id),
                    "name": (person.full_name if person and person.full_name else student.student_no),
                    "className": klass.class_name,
                    "classId": str(klass.id),
                    "major": (majors[student.id].major_name if student.id in majors else ""),
                    "majorId": str(majors[student.id].id) if student.id in majors else "",
                }
                for student, person, klass in students
            ],
            "teachers": [
                {
                    "id": str(teacher.id),
                    "name": (person.full_name if person and person.full_name else teacher.teacher_no),
                    "teacherCode": teacher.teacher_no,
                    "department": (department.department_name if department else ""),
                }
                for teacher, person, department in teachers
            ],
            "classes": [{"id": str(item.id), "name": item.class_name} for item in classes],
            "currentTeacherId": str(current[0].id) if current else "",
            "canManage": PERM_MANAGE in user.permissions,
            "canPublish": PERM_PUBLISH in user.permissions,
        }

    # ───────── 列表与详情 ─────────
    async def list_works(self, params, user):
        scope = self.scope_of(user)
        async with get_session_context() as session:
            restriction = await self._restriction(session, user, scope)
            rows, total = await repo.list_works(session, params, **restriction)
            attachments = await repo.attachments(session, [row.id for row in rows])
            items = [self._item(row, attachments.get(row.id, [])) for row in rows]
        return {"list": items, "total": total, "page": params.page, "pageSize": params.page_size}

    async def detail(self, work_id, user):
        scope = self.scope_of(user)
        async with get_session_context() as session:
            restriction = await self._restriction(session, user, scope)
            work = await repo.work(
                session,
                parse_uuid(work_id, "学生作品"),
                instructor_user_id=restriction["instructor_user_id"],
                student_ids=restriction["student_ids"], user=user,
            )
            if not work:
                raise AppException("作品不存在或无权查看", 404)
            if restriction["published_only"] and work.status_code != "published":
                raise AppException("作品不存在或无权查看", 404)
            attachments = (await repo.attachments(session, [work.id])).get(work.id, [])
            return self._item(work, attachments)

    # ───────── 建档 ─────────
    async def create(self, payload, cover, materials, user, *, cover_file_id=None, material_file_ids=None):
        if PERM_MANAGE not in user.permissions:
            raise AppException("没有上传学生作品的权限", 403)
        if cover is None and cover_file_id is None:
            raise AppException("请上传作品封面图片")
        stored_ids: list[UUID] = []
        try:
            async with get_session_context() as session, session.begin():
                await self._assert_cover(cover)
                student, person, klass = await self._require_student(session, parse_uuid(payload["student_id"], "学生"), user)
                teacher_row = await repo.teacher_row(session, parse_uuid(payload["instructor_id"], "指导教师"))
                if not teacher_row:
                    raise AppException("指导教师不存在", 404)
                teacher, teacher_person = teacher_row
                ensure_org_access(user, teacher.org_id, PERM_MANAGE)
                if student.org_id != teacher.org_id:
                    raise AppException("学生与指导教师必须属于同一学校", 403)
                await self._assert_instructor(session, user, teacher.id)
                if not klass:
                    raise AppException("该学生当前没有有效班级，无法建档")
                major = await repo.student_major(session, student.id)
                work = EduStudentWork(
                    org_id=teacher.org_id,
                    student_id=student.id,
                    class_id=klass.id,
                    major_id=major.id if major else None,
                    course_id=parse_uuid(payload["course_id"], "课程") if payload.get("course_id") else None,
                    offering_id=parse_uuid(payload["offering_id"], "开课计划") if payload.get("offering_id") else None,
                    title=payload["title"].strip(),
                    description=payload["description"].strip(),
                    instructor_id=teacher.id,
                    instructor_user_id=teacher_person.user_id if teacher_person else None,
                    instructor_name_snapshot=self._teacher_name(teacher, teacher_person),
                    student_name_snapshot=self._student_name(student, person),
                    class_name_snapshot=klass.class_name,
                    major_name_snapshot=major.major_name if major else None,
                    status_code="pending",
                    created_by=user.user_id,
                    updated_by=user.user_id,
                )
                await repo.add(session, work)
                if cover_file_id is not None:
                    await self._bind_mobile_files(session, work, cover_file_id, material_file_ids or [], user)
                else:
                    await self._store_cover(session, work, cover, stored_ids, user)
                await self._store_materials(session, work, materials or [], stored_ids, user)
                work_id = work.id
        except Exception:
            await attachment_bridge.safe_discard(stored_ids, user)
            raise
        return await self.detail(str(work_id), user)

    async def update(self, work_id, payload, cover, materials, user):
        stored_ids: list[UUID] = []
        old_cover_file_id: UUID | None = None
        old_cover_key: str | None = None
        try:
            async with get_session_context() as session, session.begin():
                work = await self._authorize(session, work_id, user, lock=True)
                if "student_id" in payload and payload["student_id"]:
                    student, person, klass = await self._require_student(session, parse_uuid(payload["student_id"], "学生"), user)
                    if student.org_id != work.org_id:
                        raise AppException("学生与作品必须属于同一学校", 403)
                    if not klass:
                        raise AppException("该学生当前没有有效班级，无法建档")
                    major = await repo.student_major(session, student.id)
                    work.student_id = student.id
                    work.class_id = klass.id
                    work.major_id = major.id if major else None
                    work.student_name_snapshot = self._student_name(student, person)
                    work.class_name_snapshot = klass.class_name
                    work.major_name_snapshot = major.major_name if major else None
                if payload.get("instructor_id"):
                    teacher_row = await repo.teacher_row(session, parse_uuid(payload["instructor_id"], "指导教师"))
                    if not teacher_row:
                        raise AppException("指导教师不存在", 404)
                    teacher, teacher_person = teacher_row
                    await self._assert_instructor(session, user, teacher.id)
                    work.instructor_id = teacher.id
                    work.instructor_user_id = teacher_person.user_id if teacher_person else None
                    work.instructor_name_snapshot = self._teacher_name(teacher, teacher_person)
                if payload.get("title"):
                    work.title = payload["title"].strip()
                if payload.get("description"):
                    work.description = payload["description"].strip()
                if payload.get("course_id"):
                    work.course_id = parse_uuid(payload["course_id"], "课程")
                if payload.get("offering_id"):
                    work.offering_id = parse_uuid(payload["offering_id"], "开课计划")
                if cover is not None:
                    await self._assert_cover(cover)
                    old_cover_file_id = work.cover_file_id
                    old_cover_key = work.cover_storage_key
                    await self._store_cover(session, work, cover, stored_ids, user)
                self._unpublish(work)
                work.updated_by = user.user_id
                session.add(work)
                await self._store_materials(session, work, materials or [], stored_ids, user)
                work_id = work.id
        except Exception:
            await attachment_bridge.safe_discard(stored_ids, user)
            raise
        await attachment_bridge.purge(old_cover_file_id)
        if old_cover_key:
            delete_legacy_file(old_cover_key)
        return await self.detail(str(work_id), user)

    async def delete(self, work_id, user):
        async with get_session_context() as session, session.begin():
            work = await self._authorize(session, work_id, user, lock=True)
            work.deleted_at = utc_now()
            work.deleted_by = user.user_id
            work.updated_by = user.user_id
            session.add(work)
        return {"deleted": True}

    # ───────── 评分与发布 ─────────
    async def score(self, work_id, payload, user):
        async with get_session_context() as session, session.begin():
            work = await self._authorize(session, work_id, user, lock=True)
            work.score = payload.score
            work.comment = payload.comment.strip()
            work.scored_at = utc_now()
            work.scored_by = user.user_id
            work.status_code = "scored"
            work.visible_to_guardian = False
            work.published_at = None
            work.published_by = None
            work.updated_by = user.user_id
            session.add(work)
        return {"scored": True}

    async def publish(self, work_id, user):
        async with get_session_context() as session, session.begin():
            work = await self._authorize(session, work_id, user, lock=True, require_publish=True)
            if work.score is None:
                raise AppException("请先完成作品评分", 409)
            if work.status_code == "published":
                return {"published": True}
            work.status_code = "published"
            work.visible_to_guardian = True
            work.published_at = utc_now()
            work.published_by = user.user_id
            work.updated_by = user.user_id
            session.add(work)
        return {"published": True}

    # ───────── 附件 ─────────
    async def add_attachments(self, work_id, files, user):
        if not files:
            raise AppException("请至少选择一个作品资料文件")
        stored_ids: list[UUID] = []
        try:
            async with get_session_context() as session, session.begin():
                work = await self._authorize(session, work_id, user, lock=True)
                await self._store_materials(session, work, files, stored_ids, user)
                self._unpublish(work)
                work.updated_by = user.user_id
                session.add(work)
                work_id = work.id
        except Exception:
            await attachment_bridge.safe_discard(stored_ids, user)
            raise
        return await self.detail(str(work_id), user)

    async def remove_attachment(self, work_id, attachment_id, user):
        stored_file_id: UUID | None = None
        legacy_key: str | None = None
        async with get_session_context() as session, session.begin():
            work = await self._authorize(session, work_id, user, lock=True)
            attachment = await repo.attachment(session, parse_uuid(attachment_id, "作品资料"))
            if not attachment or attachment.work_id != work.id:
                raise AppException("作品资料不存在", 404)
            stored_file_id = attachment.file_id
            legacy_key = attachment.file_storage_key
            await session.delete(attachment)
            self._unpublish(work)
            work.updated_by = user.user_id
            session.add(work)
        await attachment_bridge.purge(stored_file_id)
        if legacy_key:
            delete_legacy_file(legacy_key)
        return {"deleted": True}

    async def download(self, work_id, attachment_id, user):
        async with get_session_context() as session:
            work = await self._authorize(session, work_id, user)
            attachment = await repo.attachment(session, parse_uuid(attachment_id, "作品资料"))
            if not attachment or attachment.work_id != work.id:
                raise AppException("作品资料不存在", 404)
            url = await attachment_bridge.signed_url(session, attachment.file_id)
            if url:
                return url, None, attachment.original_file_name, attachment.content_type
            if not attachment.file_storage_key:
                raise AppException("作品资料文件不存在", 404)
            path = resolve_legacy_path(attachment.file_storage_key)
            if not path.is_file():
                raise AppException("作品资料文件不存在", 404)
            return None, path, attachment.original_file_name, attachment.content_type

    async def cover(self, work_id, user):
        async with get_session_context() as session:
            work = await self._authorize(session, work_id, user)
            filename = work.cover_file_name or "cover"
            url = await attachment_bridge.signed_url(session, work.cover_file_id)
            if url:
                return url, None, filename, self._cover_media_type(work.cover_file_name)
            if not work.cover_storage_key:
                raise AppException("作品暂无封面", 404)
            path = resolve_legacy_path(work.cover_storage_key)
            if not path.is_file():
                raise AppException("作品封面文件不存在", 404)
            return None, path, filename, self._cover_media_type(work.cover_file_name)

    # ───────── 移动端 ─────────
    async def mobile_mine(self, params, user):
        scope = self.scope_of(user)
        if scope in {"teacher", "all"}:
            return await self.list_works(params, user)
        async with get_session_context() as session:
            student_ids = await self._visible_student_ids(session, user)
            if not student_ids:
                return {"list": [], "total": 0, "page": params.page, "pageSize": params.page_size}
            rows, total = await repo.list_works(
                session,
                params,
                instructor_user_id=None,
                student_ids=student_ids,
                published_only=True, user=user,
            )
            attachments = await repo.attachments(session, [row.id for row in rows])
            items = [self._item(row, attachments.get(row.id, [])) for row in rows]
        return {"list": items, "total": total, "page": params.page, "pageSize": params.page_size}

    @staticmethod
    def _unpublish(work):
        work.status_code = "scored" if work.score is not None else "pending"
        work.visible_to_guardian = False
        work.published_at = None
        work.published_by = None

    async def _require_student(self, session, student_id, user):
        rows = await repo.student_options(session, local_now().date(), user=user,
            limited=self.scope_of(user) == "teacher", student_ids=[student_id])
        if not rows:
            raise AppException("只能上传授权班级学生的作品", 403)
        return rows[0]

    async def _bind_mobile_files(self, session, work, cover_id, material_ids, user):
        covers = await file_service.bind(session, [cover_id], user=user, org_id=work.org_id,
            scene_code=SCENE_WORK_COVER, business_type_code=BUSINESS_STUDENT_WORK, business_id=work.id)
        cover = covers[0]
        if "." + cover.extension.lower().lstrip(".") not in COVER_EXTENSIONS:
            raise AppException("作品封面仅支持 JPG、PNG、WEBP 图片")
        work.cover_file_id = cover.id
        work.cover_file_name = cover.original_file_name
        files = await file_service.bind(session, material_ids, user=user, org_id=work.org_id,
            scene_code=SCENE_WORK_MATERIAL, business_type_code=BUSINESS_STUDENT_WORK, business_id=work.id)
        for index, item in enumerate(files):
            extension = "." + item.extension.lower().lstrip(".")
            if extension not in MATERIAL_EXTENSIONS:
                raise AppException("不支持的作品资料类型")
            content = await attachment_bridge.read_bytes(session, item.id)
            if not content:
                raise AppException("作品资料文件不存在，请重新上传", 404)
            await repo.add(session, EduStudentWorkAttachment(org_id=work.org_id, work_id=work.id,
                file_id=item.id, original_file_name=item.original_file_name, extension=extension,
                content_type=item.content_type, file_size=item.file_size, material_type_code=material_type_of(extension),
                checksum_sha256=hashlib.sha256(content).hexdigest(), sort_no=index+1, created_by=user.user_id, updated_by=user.user_id))
        session.add(work)

    async def mobile_media(self, work_id, user):
        async with get_session_context() as session:
            work = await self._authorize(session, work_id, user)
            attachments = (await repo.attachments(session, [work.id])).get(work.id, [])
            cover = await attachment_bridge.signed_url(session, work.cover_file_id)
            return {"cover_url": cover or (f"/api/education/student-works/{work.id}/cover" if work.cover_storage_key else ""),
                "materials": [{"id": str(item.id), "name": item.original_file_name, "type_code": item.material_type_code,
                    "url": await attachment_bridge.signed_url(session, item.file_id) or f"/api/education/student-works/{work.id}/attachments/{item.id}/download"}
                    for item in attachments]}

    # ───────── 内部工具 ─────────
    @staticmethod
    def _teacher_name(teacher, person) -> str:
        return person.full_name if person and person.full_name else teacher.teacher_no

    @staticmethod
    def _student_name(student, person) -> str:
        return person.full_name if person and person.full_name else student.student_no

    @staticmethod
    def _cover_media_type(file_name: str | None) -> str:
        suffix = Path(file_name or "").suffix.lower()
        return {
            ".png": "image/png",
            ".gif": "image/gif",
            ".webp": "image/webp",
            ".bmp": "image/bmp",
            ".svg": "image/svg+xml",
        }.get(suffix, "image/jpeg")

    async def _assert_instructor(self, session, user, instructor_id: UUID) -> None:
        """有教师身份的教师只能为自己指导的作品建档；教务（发布权限）可代建。"""
        if self.scope_of(user) == "all":
            return
        current = await repo.current_teacher(session, user)
        if current is None or current[0].id != instructor_id:
            raise AppException("只能为自己指导的学生作品建档", 403)

    async def _authorize(self, session, work_id, user, *, lock: bool = False, require_publish: bool = False):
        scope = self.scope_of(user)
        if require_publish and PERM_PUBLISH not in user.permissions:
            raise AppException("没有发布学生作品的权限", 403)
        if lock and not require_publish and PERM_MANAGE not in user.permissions:
            raise AppException("没有管理学生作品的权限", 403)
        restriction = await self._restriction(session, user, scope)
        work = await repo.work(
            session,
            parse_uuid(work_id, "学生作品"),
            instructor_user_id=restriction["instructor_user_id"],
            student_ids=restriction["student_ids"],
            lock=lock, user=user,
        )
        if not work:
            raise AppException("作品不存在或无权操作", 404)
        if restriction["published_only"] and work.status_code != "published":
            raise AppException("作品不存在或无权操作", 404)
        return work

    @staticmethod
    async def _assert_cover(cover) -> None:
        if cover is None:
            return
        suffix = Path(cover.filename or "").suffix.lower()
        # 统一附件后封面走 file_attachment 的 image 类别（JPEG/PNG/WEBP）：
        # GIF/BMP 不再接受（封面按照片场景处理），SVG 不接受（内联渲染有脚本风险）。
        if suffix not in COVER_EXTENSIONS:
            raise AppException("作品封面仅支持 JPG、PNG、WEBP 图片")
        max_bytes = get_settings().student_work_max_cover_size_mb * 1024 * 1024
        if cover.size is not None and cover.size > max_bytes:
            raise AppException(f"单张作品封面不能超过 {max_bytes // 1024 // 1024}MB")

    async def _store_cover(self, session, work, cover, stored_ids: list[UUID], user) -> None:
        max_bytes = get_settings().student_work_max_cover_size_mb * 1024 * 1024
        stored = await attachment_bridge.store(
            session,
            scene_code=SCENE_WORK_COVER,
            business_type_code=BUSINESS_STUDENT_WORK,
            business_id=work.id,
            upload=cover,
            max_bytes=max_bytes,
            user=user,
            org_id=work.org_id,
        )
        stored_ids.append(stored.file_id)
        work.cover_file_id = stored.file_id
        work.cover_storage_key = None
        work.cover_file_name = stored.file_name
        session.add(work)

    async def _store_materials(self, session, work, files, stored_ids: list[UUID], user) -> None:
        if not files:
            return
        max_bytes = get_settings().student_work_max_file_size_mb * 1024 * 1024
        sort_no = await repo.attachment_count(session, work.id)
        for upload in files:
            filename = Path(upload.filename or "").name
            extension = Path(filename).suffix.lower()
            if extension not in MATERIAL_EXTENSIONS:
                raise AppException(f"不支持的作品资料类型：{extension or '无扩展名'}")
            stored = await attachment_bridge.store(
                session,
                scene_code=SCENE_WORK_MATERIAL,
                business_type_code=BUSINESS_STUDENT_WORK,
                business_id=work.id,
                upload=upload,
                max_bytes=max_bytes,
                user=user,
                org_id=work.org_id,
            )
            stored_ids.append(stored.file_id)
            sort_no += 1
            await repo.add(
                session,
                EduStudentWorkAttachment(
                    org_id=work.org_id,
                    work_id=work.id,
                    file_id=stored.file_id,
                    original_file_name=stored.file_name,
                    extension=extension,
                    content_type=stored.content_type,
                    file_size=stored.size,
                    material_type_code=material_type_of(extension),
                    checksum_sha256=stored.sha256,
                    sort_no=sort_no,
                    created_by=user.user_id,
                    updated_by=user.user_id,
                ),
            )

    def _item(self, work, attachments) -> dict:
        return {
            "id": str(work.id),
            "title": work.title,
            "studentId": str(work.student_id),
            "studentName": work.student_name_snapshot,
            "className": work.class_name_snapshot,
            "major": work.major_name_snapshot or "",
            "coverUrl": f"/api/education/student-works/{work.id}/cover" if (work.cover_file_id or work.cover_storage_key) else "",
            "coverName": work.cover_file_name or "",
            "instructorId": str(work.instructor_id),
            "instructor": work.instructor_name_snapshot,
            "uploadedAt": format_display_datetime(work.created_at),
            "description": work.description,
            "score": float(work.score) if work.score is not None else None,
            "comment": work.comment or "",
            "status": work.status_code,
            "statusLabel": STATUS_LABELS.get(work.status_code, work.status_code),
            "visibleToGuardian": work.visible_to_guardian,
            "scoredAt": format_display_datetime(work.scored_at),
            "publishedAt": format_display_datetime(work.published_at),
            "materials": [
                {
                    "id": str(item.id),
                    "name": item.original_file_name,
                    "type": MATERIAL_TYPE_LABELS.get(item.material_type_code, item.material_type_code),
                    "typeCode": item.material_type_code,
                    "size": item.file_size,
                    "sizeLabel": size_label_of(item.file_size),
                }
                for item in attachments
            ],
        }


student_work_service = StudentWorkService()
