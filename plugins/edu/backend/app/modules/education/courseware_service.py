"""课件云盘业务逻辑。"""

import logging
import re
from secrets import token_hex
from uuid import UUID

from sqlalchemy.exc import IntegrityError
from starlette.concurrency import run_in_threadpool

from app.auth.data_scope import DATA_SCOPE_RELATED, DATA_SCOPE_SELF
from app.auth.password import hash_password, verify_password
from app.auth.plugin_repository import repository as tenant_repository
from app.auth.scope_filters import accessible_org_ids, has_all_organization_access, resolve_effective_data_scope
from app.core.config import get_settings
from app.core.exceptions import AppException
from app.framework.db.models import utc_now
from app.framework.db.list_sorting import sort_list_records
from app.framework.db.session import get_session_context
from app.framework.db.tenant import use_tenant_schema
from app.framework.deployment import effective_plugin_keys
from app.framework.files.storage import get_storage
from app.framework.harness_context import is_model_request

from .courseware_archive import archive_name, build_folder_archive, folder_subtree
from .courseware_models import EduCourseware, EduCoursewareExternalShare, EduCoursewareFolder
from .courseware_repository import RECIPIENT_PERMISSIONS, courseware_repository as repository
from .course_knowledge_repository import OWNER_KEY as COURSE_KNOWLEDGE_OWNER
from .inspection_preview import extract_preview
from app.modules.file.models import FileAttachment
from app.modules.file.service import COURSEWARE_MAX_BYTES, file_item, register_file_access, register_file_scene, service as file_service
from app.modules.user_profile.public import business_assignee_options, business_assignee_reference, user_display_names
from app.modules.user_profile.avatar_service import service as avatars

FILE_TYPES = {
    "ppt": "ppt", "pptx": "ppt", "pdf": "pdf", "doc": "word", "docx": "word",
    "png": "image", "jpg": "image", "jpeg": "image", "webp": "image",
    "mp4": "video", "webm": "video",
}
# 课件文件统一使用文件模块（file-attachment-design.md）：场景 courseware，单个文件 100 MB
BUSINESS_TYPE = "edu_res_courseware"
SCENE_COURSEWARE = "courseware"
EXTERNAL_TEXT_PREVIEW_MAX_BYTES = 20 * 1024 * 1024
KNOWLEDGE_WRITE_PERMISSIONS = {"knowledge:contribute", "knowledge:authorization:manage"}
logger = logging.getLogger(__name__)
register_file_scene(SCENE_COURSEWARE, kinds={"image", "document", "video"}, max_bytes=COURSEWARE_MAX_BYTES, max_count=1)


async def configure_course_knowledge(session, course, user, *, create_base, org_changed,
                                     update_binding=False, base_id=None, is_review_exempt=None):
    if "knowledge" not in user.enabled_plugin_keys:
        if create_base:
            raise AppException("当前租户未启用知识库，请取消勾选开启知识库", 409)
        if update_binding:
            raise AppException("当前租户未启用知识库", 409)
        return
    if org_changed:
        from app.modules.knowledge.service import require_owner_org_in_session
        await require_owner_org_in_session(session, COURSE_KNOWLEDGE_OWNER, course.id, course.org_id)
    if update_binding:
        if create_base and base_id is None:
            raise AppException("请先选择要补同步课件的知识库", 422)
        from app.modules.knowledge.service import set_owner_base_in_session
        await set_owner_base_in_session(session, COURSE_KNOWLEDGE_OWNER, course.id, course.org_id, base_id, user,
            is_review_exempt=is_review_exempt)
    if create_base:
        from app.modules.knowledge.service import ensure_default_owner_base_in_session
        base = await ensure_default_owner_base_in_session(
            session, COURSE_KNOWLEDGE_OWNER, course.id, course.org_id, f"课程·{course.course_name}"[:128], user,
            is_review_exempt=True if is_review_exempt is None else is_review_exempt, reuse_by_name=True,
        )
        if not base.is_active:
            raise AppException("课程已绑定停用的知识库，请先在知识管理中启用该库", 409)


async def sync_courseware_knowledge(user, course_id, org_id, *, source=None, folder=None):
    if "knowledge" not in user.enabled_plugin_keys or is_model_request():
        return None
    from app.modules.knowledge.governance import archive_owner_attachments
    try:
        async with get_session_context() as session:
            folders = await repository.course_folders(session, course_id, org_id) if source is None or source[2] else {}
            if source is None:
                folder_ids = [row.id for row in folder_subtree(folders.values(), folder)] if folder else None
                sources = await repository.archive_sources(session, course_id, org_id, folder_ids=folder_ids)
            else:
                sources = [source]
    except Exception as error:
        logger.warning("读取待同步课件目录失败 (%s): %s", course_id, type(error).__name__)
        return {"archived": 0, "drafts": 0, "failed": 1}
    summary = None
    draft_reasons = set()
    for courseware_id, file_id, folder_id in sources:
        try:
            names = []
            while folder_id is not None:
                row = folders.get(folder_id)
                if row is None:
                    raise AppException("课件所在文件夹不存在", 404)
                names.append(row.folder_name)
                folder_id = row.parent_folder_id
            result = await archive_owner_attachments(user, owner_key=COURSE_KNOWLEDGE_OWNER,
                owner_entity_id=course_id, org_id=org_id, source_scene=SCENE_COURSEWARE,
                source_type=BUSINESS_TYPE, source_id=courseware_id, file_ids=[file_id], single_file_source=True,
                folder_parts=tuple(reversed(names)))
        except Exception as error:
            logger.warning("课件知识库同步失败 (%s): %s", courseware_id, type(error).__name__)
            result = {"archived": 0, "drafts": 0, "failed": 1}
        if result is not None:
            if summary is None:
                summary = {"archived": 0, "drafts": 0, "failed": 0}
            for key in summary:
                summary[key] += result[key]
            draft_reasons.update(result.get("draft_reasons", ()))
    if draft_reasons:
        summary["draft_reasons"] = sorted(draft_reasons)
    return summary


def _uuid(value: str | UUID, label: str) -> UUID:
    try:
        return value if isinstance(value, UUID) else UUID(value)
    except (TypeError, ValueError) as exc:
        raise AppException(f"{label}格式错误") from exc


def _preview(name: str, course_name: str) -> list[dict]:
    return [
        {"eyebrow": f"{course_name} · 课堂课件", "title": name, "body": "课件已上传至教学资源云盘，可用于课堂展示与班级分享。", "points": ["明确学习目标", "结合课件讲解", "组织课堂练习"]},
        {"eyebrow": "核心内容", "title": "知识要点与示例", "body": "当前授课模式展示课件元数据；原始文件可通过下载功能打开。", "points": ["重点概念", "典型案例", "易错提醒"]},
        {"eyebrow": "课堂小结", "title": "回顾、练习与拓展", "body": "教师可将课件分享给所授班级，学生端后续可直接查看。", "points": ["回顾关键知识", "完成巩固任务", "准备下节课内容"]},
    ]


class CoursewareService:
    @staticmethod
    def _folder_name(name):
        clean_name = name.strip()
        if not clean_name:
            raise AppException("文件夹名称不能为空", 422)
        if clean_name in {".", ".."} or re.search(r"[/\\\x00-\x1f\x7f]", clean_name):
            raise AppException("文件夹名称不能包含斜杠或控制字符，也不能使用 . 或 ..", 422)
        return clean_name

    @staticmethod
    async def _folders(session, user, *, mobile=False):
        rows = await repository.folders(session, user, mobile=mobile)
        visible_ids = {row.id for row, _, _ in rows}
        grants = await repository.folder_shares(session, visible_ids) if not mobile else {}
        return [
            {"id": row.id, "folder_name": row.folder_name, "course_id": row.course_id, "org_id": row.org_id,
             # 单独分享的子目录在接收人的可见根目录展示，避免暴露上级目录。
             "parent_folder_id": row.parent_folder_id if row.parent_folder_id in visible_ids else None,
             "course_name": course_name, "can_manage": bool(can_manage), "updated_at": row.updated_at,
             "shared_class_count": sum(grant.class_id is not None for grant in grants.get(row.id, [])),
             "shared_user_count": sum(grant.recipient_user_id is not None for grant in grants.get(row.id, []))}
            for row, course_name, can_manage in rows
        ]

    @staticmethod
    async def _require_owned_folder(session, folder_id, user, *, lock=True):
        folder = await repository.owned_folder(session, folder_id, user, lock=lock)
        if folder is None:
            raise AppException("文件夹不存在或无权管理", 404)
        return folder

    @staticmethod
    async def _save_folder(session, folder):
        session.add(folder)
        try:
            await session.flush()
        except IntegrityError as exc:
            cause = getattr(exc.orig, "__cause__", None) or exc.orig
            if getattr(cause, "constraint_name", None) == "uk_edu_res_courseware_folder_org_course_creator_parent_name":
                raise AppException("该目录下已有同名文件夹", 409) from exc
            raise
        return {"id": folder.id}

    async def create_folder(self, payload, user):
        name = self._folder_name(payload.folder_name)
        async with get_session_context() as session, session.begin():
            courses = await repository.course_options(session, user)
            course = next((row for row in courses if row.id == payload.course_id), None)
            if course is None:
                raise AppException("课程不存在或无权使用", 404)
            await self._require_destination(session, payload.parent_folder_id, course.id, course.org_id, user)
            folder = EduCoursewareFolder(
                org_id=course.org_id, course_id=course.id, folder_name=name,
                parent_folder_id=payload.parent_folder_id,
                created_by=user.user_id, updated_by=user.user_id,
            )
            return await self._save_folder(session, folder)

    async def rename_folder(self, folder_id, payload, user):
        name = self._folder_name(payload.folder_name)
        async with get_session_context() as session, session.begin():
            folder = await self._require_owned_folder(session, folder_id, user)
            folder.folder_name = name
            folder.updated_at = utc_now()
            folder.updated_by = user.user_id
            saved = await self._save_folder(session, folder)
        saved["knowledge_sync"] = await sync_courseware_knowledge(user, folder.course_id, folder.org_id, folder=folder)
        return saved

    async def delete_folder(self, folder_id, user):
        async with get_session_context() as session, session.begin():
            folder = await self._require_owned_folder(session, folder_id, user)
            if await repository.folder_has_children(session, folder_id):
                raise AppException("请先清空文件夹中的子文件夹", 409)
            if await repository.folder_has_courseware(session, folder_id):
                raise AppException("请先移出文件夹中的课件", 409)
            await repository.replace_folder_shares(session, folder, [], [], user)
            folder.deleted_at = folder.updated_at = utc_now()
            folder.deleted_by = folder.updated_by = user.user_id
            session.add(folder)
        return {"deleted": True}

    async def _require_destination(self, session, folder_id, course_id, org_id, user):
        if folder_id is not None:
            folder = await self._require_owned_folder(session, folder_id, user)
            if folder.course_id != course_id or folder.org_id != org_id:
                raise AppException("请选择同一组织和课程下的文件夹", 422)

    async def move(self, courseware_id, folder_id, user):
        async with get_session_context() as session, session.begin():
            (row, _, _), _ = await self._require_writable(session, courseware_id, user, lock=True)
            await self._require_destination(session, folder_id, row.course_id, row.org_id, user)
            row.folder_id = folder_id
            row.updated_at = utc_now()
            row.updated_by = user.user_id
            session.add(row)
        sync = await sync_courseware_knowledge(user, row.course_id, row.org_id, source=(row.id, row.file_id, folder_id))
        return {"id": courseware_id, "folder_id": folder_id, "knowledge_sync": sync}

    async def _require_writable(self, session, courseware_id, user, *, lock=False):
        permission = "courseware:update" if "courseware:update" in user.permissions else "courseware:create"
        if permission not in user.permissions:
            raise AppException("没有维护课件的权限", 403)
        result = await repository.get(session, courseware_id, user, permission, lock=lock)
        if not result or not self._can_share(result[0], user):
            raise AppException("课件不存在或无权维护", 404)
        return result, permission

    async def rename(self, courseware_id, name, user):
        name = name.strip()
        if not name:
            raise AppException("课件名称不能为空", 422)
        async with get_session_context() as session, session.begin():
            (row, _, _), _ = await self._require_writable(session, courseware_id, user, lock=True)
            if row.preview_json and row.preview_json[0].get("title") == row.name:
                row.preview_json = [{**row.preview_json[0], "title": name}, *row.preview_json[1:]]
            row.name = name
            row.updated_at = utc_now()
            row.updated_by = user.user_id
        return {"id": courseware_id, "name": name}

    @staticmethod
    def _can_add_knowledge(row, user):
        return ("knowledge" in user.enabled_plugin_keys and row.org_id == user.org_id
                and bool(KNOWLEDGE_WRITE_PERMISSIONS.intersection(user.permissions))
                and CoursewareService._can_share(row, user))

    async def _knowledge_source(self, courseware_id, user):
        async with get_session_context() as session:
            (row, _, _), _ = await self._require_writable(session, courseware_id, user)
            if not self._can_add_knowledge(row, user):
                raise AppException("无权将此课件添加到知识库", 403)
            return row.org_id, row.file_id, row.name

    async def knowledge_options(self, courseware_id, user):
        org_id, _, _ = await self._knowledge_source(courseware_id, user)
        from app.modules.knowledge.service import bases
        return [{"value": item["id"], "label": item["knowledge_base_name"]}
                for item in await bases(user)
                if item["org_id"] == str(org_id) and item["is_active"] and item["can_contribute"]]

    async def knowledge_review_requirements(self, courseware_id, base_id, user):
        org_id, _, _ = await self._knowledge_source(courseware_id, user)
        from app.modules.knowledge.governance import upload_review_requirements
        return await upload_review_requirements(base_id, user, source_id=courseware_id, source_org_id=org_id)

    async def add_to_knowledge(self, courseware_id, base_id, user, *, starter_choices=None):
        org_id, file_id, name = await self._knowledge_source(courseware_id, user)
        from app.modules.knowledge.governance import archive_and_submit_attachment
        return await archive_and_submit_attachment(user, base_id=base_id, org_id=org_id,
            source_scene=SCENE_COURSEWARE, source_type=BUSINESS_TYPE, source_id=courseware_id,
            file_id=file_id, name=name, starter_choices=starter_choices)

    async def _share_target(self, session, target_id, user, *, folder, lock=False):
        if folder:
            row = await self._require_owned_folder(session, target_id, user, lock=lock)
            permission = "courseware:update" if "courseware:update" in user.permissions else "courseware:create"
            return row, permission
        (row, _, _), permission = await self._require_writable(session, target_id, user, lock=lock)
        return row, permission

    async def share_recipients(self, courseware_id, keyword, user, *, folder=False):
        if is_model_request():
            raise AppException("接收人搜索仅支持人工操作", 403)
        async with get_session_context() as session:
            row, permission = await self._share_target(session, courseware_id, user, folder=folder)
            return await business_assignee_options(session, user, row.org_id, permission,
                required_permissions=RECIPIENT_PERMISSIONS, keyword=keyword)

    async def current_recipients(self, courseware_id, user):
        if is_model_request():
            raise AppException("个人接收人仅可人工查看", 403)
        async with get_session_context() as session:
            (row, _, _), _ = await self._require_writable(session, courseware_id, user)
            user_ids = (await repository.user_shares(session, [row.id])).get(row.id, [])
            names = await user_display_names(session, user_ids)
            return [{"id": user_id, "name": names.get(user_id) or "已停用或删除的账号"} for user_id in user_ids]

    @staticmethod
    def _external_link_item(share, tenant_id):
        return {
            "link_token": f"{tenant_id}.{share.link_token}",
            "has_password": share.password_hash is not None,
            "expires_at": share.expires_at,
            "is_recursive": share.is_recursive,
        }

    async def external_link(self, target_id, user, *, folder=False):
        if is_model_request():
            raise AppException("外部分享仅支持人工操作", 403)
        async with get_session_context() as session:
            row, _ = await self._share_target(session, target_id, user, folder=folder)
            share = await repository.external_share(session, row.id, folder=folder)
            if share is None or (share.expires_at is not None and share.expires_at <= utc_now()):
                return None
            return self._external_link_item(share, user.tenant_id)

    async def my_shares(self, page, page_size, user):
        if is_model_request():
            raise AppException("我的分享仅支持人工查看", 403)
        permission = "courseware:update" if "courseware:update" in user.permissions else "courseware:create"
        async with get_session_context() as session:
            result = await repository.my_shares(session, user, permission, utc_now(), page, page_size)
        for row in result["list"]:
            if row["link_token"]:
                row["link_token"] = f"{user.tenant_id}.{row['link_token']}"
        return result

    async def revoke_my_share(self, target_id, user, *, folder, external):
        if is_model_request():
            raise AppException("取消分享仅支持人工操作", 403)
        async with get_session_context() as session, session.begin():
            row, _ = await self._share_target(session, target_id, user, folder=folder, lock=True)
            await repository.revoke_my_share(session, row, user, folder=folder, external=external)
        return {"deleted": True}

    async def publish_external_link(self, target_id, password, user, *, folder=False):
        if is_model_request():
            raise AppException("外部分享仅支持人工操作", 403)
        if password and (len(password.strip()) < 6 or len(password.encode("utf-8")) > 72):
            raise AppException("访问密码至少 6 个字符，且最多 72 字节", 422)
        async with get_session_context() as session, session.begin():
            row, permission = await self._share_target(session, target_id, user, folder=folder, lock=True)
            if folder:
                folders = await repository.course_folders(session, row.course_id, row.org_id)
                folder_ids = [entry.id for entry in folder_subtree(folders.values(), row)]
                if await repository.folder_has_unshareable_courseware(session, row, user, permission, folder_ids=folder_ids):
                    raise AppException("文件夹包含当前账号无权分享的课件", 403)
            password_hash = await run_in_threadpool(hash_password, password) if password else None
            share = await repository.external_share(session, row.id, folder=folder)
            now = utc_now()
            if share is None:
                share = EduCoursewareExternalShare(org_id=row.org_id, created_by=user.user_id,
                                                  folder_id=row.id if folder else None,
                                                  courseware_id=None if folder else row.id)
            share.link_token = token_hex(32)
            share.password_hash = password_hash
            share.is_recursive = folder
            share.expires_at = None
            share.updated_at = now
            share.updated_by = user.user_id
            session.add(share)
            return self._external_link_item(share, user.tenant_id)

    async def revoke_external_link(self, target_id, user, *, folder=False):
        if is_model_request():
            raise AppException("外部分享仅支持人工操作", 403)
        async with get_session_context() as session, session.begin():
            row, _ = await self._share_target(session, target_id, user, folder=folder, lock=True)
            share = await repository.external_share(session, row.id, folder=folder)
            if share is not None:
                await session.delete(share)
        return {"deleted": True}

    async def access_external_link(self, token, password, action, courseware_id=None):
        unavailable = AppException("分享链接无效或已失效", 404)
        tenant_part, _, secret = token.partition(".")
        if not re.fullmatch(r"[0-9a-f]{64}", secret):
            raise unavailable
        try:
            tenant_id = UUID(tenant_part)
        except ValueError:
            raise unavailable from None
        # 链接里的租户 ID 只用于定位；实际 schema 来自租户目录，凭据只在该租户内匹配。
        async with get_session_context() as session:
            tenant = await tenant_repository.get_tenant(session, tenant_id)
            if tenant is None or not tenant.is_active:
                raise unavailable
            if "edu" not in effective_plugin_keys(await tenant_repository.active_keys(session, tenant_id)):
                raise unavailable
            schema = tenant.schema_name
        with use_tenant_schema(schema):
            async with get_session_context() as session:
                target = await repository.external_share_by_token(session, secret, utc_now())
                if target is None:
                    raise unavailable
                share, folder = target
                if share.password_hash:
                    if password is None:
                        if action == "archive":
                            raise AppException("请输入访问密码", 403)
                        return {"requires_password": True}
                    if len(password.encode("utf-8")) > 72 or not await run_in_threadpool(verify_password, password, share.password_hash):
                        raise AppException("访问密码不正确", 403)
                if folder is not None and courseware_id is None and action == "download":
                    raise AppException("请选择要下载的课件", 422)
                if action == "archive" and (folder is None or courseware_id is not None):
                    raise AppException("请选择分享的文件夹", 422)
                folders = [folder] if folder is not None else []
                if folder is not None and share.is_recursive:
                    candidates = await repository.course_folders(session, folder.course_id, folder.org_id)
                    folders = folder_subtree(candidates.values(), folder)
                folder_ids = [entry.id for entry in folders]
                if action == "archive":
                    files = await repository.external_share_files(
                        session, share, folder, None, folder_ids=folder_ids, archive=True,
                    )
                    target, size = await build_folder_archive(
                        session, folders, files, business_type=BUSINESS_TYPE, scene=SCENE_COURSEWARE, public=True,
                    )
                    return target, size, f"{archive_name(folder.folder_name)}.zip"
                result = await repository.external_share_files(session, share, folder, courseware_id, folder_ids=folder_ids)
        if folder is not None and courseware_id is None:
            return {
                "folder_name": folder.folder_name, "folder_id": folder.id, "files": result,
                "folders": [{"id": entry.id, "parent_id": entry.parent_folder_id, "name": entry.folder_name}
                            for entry in folders[1:]],
            }
        if result is None:
            raise unavailable
        name, file = result
        storage = get_storage(file.storage_backend)
        preview_text = ""
        if action == "view" and file.extension.lower() in {"docx", "pptx"} and file.file_size <= EXTERNAL_TEXT_PREVIEW_MAX_BYTES:
            try:
                content = await storage.read(file.storage_key, max_bytes=EXTERNAL_TEXT_PREVIEW_MAX_BYTES)
                preview = await run_in_threadpool(extract_preview, content, "." + file.extension.lower())
                preview_text = preview["text"]
            except Exception as error:
                logger.warning("外部分享正文预览失败：%s", type(error).__name__)
        # 永久的是分享链接，每次访问仍只签发短时有效的文件地址。
        expires = get_settings().file_download_url_expires_seconds
        if share.expires_at is not None:
            expires = min(expires, int((share.expires_at - utc_now()).total_seconds()))
            if expires <= 0:
                raise unavailable
        return {
            "name": name,
            "file_name": file.original_file_name,
            "file_size": file.file_size,
            "content_type": file.content_type,
            "preview_text": preview_text,
            "url": storage.download_url(
                file.storage_key, file_name=file.original_file_name, content_type=file.content_type,
                expires=expires, image=file.file_kind_code == "image", as_attachment=action == "download",
            ),
        }

    async def current_folder_shares(self, folder_id, user):
        if is_model_request():
            raise AppException("个人接收人仅可人工查看", 403)
        async with get_session_context() as session:
            folder = await self._require_owned_folder(session, folder_id, user, lock=False)
            grants = (await repository.folder_shares(session, [folder_id])).get(folder_id, [])
            user_ids = [grant.recipient_user_id for grant in grants if grant.recipient_user_id is not None]
            names = await user_display_names(session, user_ids)
            return {
                "classes": [{"value": class_id, "label": name, "grade": "", "org_id": folder.org_id}
                            for class_id, name in await repository.folder_share_classes(session, folder)],
                "users": [{"id": user_id, "name": names.get(user_id) or "已停用或删除的账号"} for user_id in user_ids],
            }

    @staticmethod
    def _can_share(row, user):
        # 上传者可以分发自己的课件；管理他人课件仍须原有修改权限及数据范围。
        return ("courseware:create" in user.permissions and row.uploader_user_id == user.user_id) or (
            "courseware:update" in user.permissions and (
                row.uploader_user_id == user.user_id or
                resolve_effective_data_scope(user, "courseware:update") not in (None, DATA_SCOPE_RELATED, DATA_SCOPE_SELF)
            )
        )

    @staticmethod
    def _can_delete_own(row, user):
        return ("courseware:create" in user.permissions and row.uploader_user_id == user.user_id
                and (has_all_organization_access(user, "courseware:create") or row.org_id in accessible_org_ids(user)))

    @staticmethod
    def _item(row, course, uploader, class_ids, user, file, user_count=0, inherited_share=False, knowledge_status=None,
              uploader_avatar_url=None):
        status, version_id = knowledge_status or (None, None)
        owns_row = row.uploader_user_id == user.user_id
        manages_scope = "courseware:list" in user.permissions and resolve_effective_data_scope(user, "courseware:list") not in (
            DATA_SCOPE_RELATED,
            DATA_SCOPE_SELF,
        )
        return {
            "id": str(row.id), "name": row.name, "fileId": str(row.file_id), "org_id": str(row.org_id),
            "fileName": file.original_file_name if file else "", "fileType": row.file_type_code,
            "extension": file.extension.upper() if file else "", "size": file.file_size if file else 0,
            "courseId": str(row.course_id), "courseName": course.course_name, "folder_id": row.folder_id,
            "description": row.description or "", "uploaderId": str(row.uploader_user_id),
            "uploaderName": uploader.display_name, "uploadedAt": row.created_at.isoformat(), "updated_at": row.updated_at,
            "uploader_avatar_url": uploader_avatar_url,
            "sharedClassIds": [str(item) for item in class_ids], "pageCount": row.page_count,
            "shared_user_count": user_count,
            "inherited_share": inherited_share,
            "slides": row.preview_json,
            "canUpdate": "courseware:update" in user.permissions and (owns_row or manages_scope),
            "canShare": CoursewareService._can_share(row, user),
            "canDelete": CoursewareService._can_delete_own(row, user) or (
                "courseware:delete" in user.permissions and (owns_row or manages_scope)),
            "can_add_knowledge": CoursewareService._can_add_knowledge(row, user),
            "knowledge_status": status,
            "knowledge_version_id": version_id if KNOWLEDGE_WRITE_PERMISSIONS.intersection(user.permissions) else None,
        }

    @staticmethod
    async def _knowledge_statuses(session, rows, files, user):
        if not rows or "knowledge" not in user.enabled_plugin_keys or is_model_request():
            return {}
        from app.modules.knowledge.governance import owner_attachment_statuses
        return await owner_attachment_statuses(session, COURSE_KNOWLEDGE_OWNER,
            [(row.id, row.course_id, row.org_id, files.get(row.file_id)) for row, _, _ in rows])

    async def options(self, user):
        async with get_session_context() as session:
            courses = await repository.course_options(session, user)
            classes = await repository.class_options(session, user)
            scope = resolve_effective_data_scope(user, "courseware:list")
            return {
                "courses": [{"value": str(row.id), "label": row.course_name} for row in courses],
                "classes": [{"value": str(row.id), "label": row.class_name, "grade": f"{row.cohort}级", "org_id": str(row.org_id)} for row in classes],
                "canUpload": "courseware:create" in user.permissions,
                "manageAll": scope not in (DATA_SCOPE_RELATED, DATA_SCOPE_SELF),
            }

    async def list(self, params, user):
        async with get_session_context() as session:
            rows, total = await repository.list(session, params, user)
            shares = await repository.shares(session, [row[0].id for row in rows])
            recipients = await repository.user_shares(session, [row[0].id for row in rows])
            files = await _files(session, [row[0].file_id for row in rows])
            statuses = await self._knowledge_statuses(session, rows, files, user)
            folders = await self._folders(session, user)
            folders = sort_list_records(folders, getters={"name": lambda folder: folder["folder_name"]})
            uploader_avatars = {}
            if not is_model_request() and resolve_effective_data_scope(user, "courseware:list") not in (
                DATA_SCOPE_RELATED, DATA_SCOPE_SELF,
            ):
                uploader_avatars = await avatars.urls_for_users(
                    session, {uploader.id: uploader.avatar_url for _, _, uploader in rows},
                )
            shared_folders = {folder["id"] for folder in folders if folder["shared_class_count"] or folder["shared_user_count"]}
            return {
                "list": [self._item(row, course, uploader, shares.get(row.id, []), user, files.get(row.file_id),
                                    len(recipients.get(row.id, [])), row.folder_id in shared_folders,
                                    statuses.get(row.id), uploader_avatars.get(uploader.id)) for row, course, uploader in rows],
                "folders": folders,
                "total": total, "page": params.page, "pageSize": params.page_size,
                "summary": await repository.summary(session, user),
            }

    async def detail(self, courseware_id, user):
        async with get_session_context() as session:
            row_id = _uuid(courseware_id, "课件")
            result = await repository.get(session, row_id, user, "courseware:detail", readable=True)
            if not result and "courseware:list" in user.permissions:
                result = await repository.get(session, row_id, user, "courseware:list", readable=True)
            if not result:
                raise AppException("课件不存在或无权查看", 404)
            row, course, uploader = result
            shares = await repository.shares(session, [row.id])
            files = await _files(session, [row.file_id])
            recipients = await repository.user_shares(session, [row.id])
            inherited = row.folder_id is not None and await repository.has_folder_share(session, row.id)
            statuses = await self._knowledge_statuses(session, [result], files, user)
            return self._item(row, course, uploader, shares.get(row.id, []), user, files.get(row.file_id),
                              len(recipients.get(row.id, [])), inherited, statuses.get(row.id))

    # ───────── 移动端（小程序） ─────────
    @staticmethod
    def _mobile_item(row, course, uploader, my_class_names, file, user):
        # 移动端只返回真实文件信息；预览由客户端用临时签名地址打开原文件，
        # 不再下发 PC 端演示用的 preview_json 占位页。
        return {
            "id": str(row.id), "name": row.name,
            "fileName": file.original_file_name if file else "", "fileType": row.file_type_code,
            "extension": file.extension.upper() if file else "", "size": file.file_size if file else 0,
            "courseId": str(row.course_id), "courseName": course.course_name,
            "description": row.description or "",
            "uploaderName": uploader.display_name, "uploadedAt": row.created_at.isoformat(),
            "myClassNames": my_class_names,
            "canShare": row.uploader_user_id == user.user_id and CoursewareService._can_share(row, user)
            and all(permission in user.permissions for permission in ("courseware:list", "courseware:detail")),
        }

    async def mobile_list(self, params, user):
        async with get_session_context() as session:
            rows, total = await repository.list_shared(session, params, user)
            files = await _files(session, [row[0].file_id for row in rows])
            names = await repository.shared_class_names(session, [row[0].id for row in rows], user)
            return {
                "list": [
                    self._mobile_item(row, course, uploader, names.get(row.id, []), files.get(row.file_id), user)
                    for row, course, uploader in rows
                ],
                "folders": await self._folders(session, user, mobile=True),
                "total": total, "page": params.page, "pageSize": params.page_size,
            }

    async def mobile_detail(self, courseware_id, user):
        async with get_session_context() as session:
            result = await repository.get_shared(session, _uuid(courseware_id, "课件"), user)
            if not result:
                raise AppException("课件不存在或无权查看", 404)
            row, course, uploader = result
            names = await repository.shared_class_names(session, [row.id], user)
            files = await _files(session, [row.file_id])
            return self._mobile_item(row, course, uploader, names.get(row.id, []), files.get(row.file_id), user)

    async def mobile_download(self, courseware_id, user):
        """返回课件文件的临时签名下载链接；可见性同 `mobile_detail`。"""
        async with get_session_context() as session:
            result = await repository.get_shared(session, _uuid(courseware_id, "课件"), user)
            if not result:
                raise AppException("课件不存在或无权下载", 404)
            file = await session.get(FileAttachment, result[0].file_id)
            if file is None:
                raise AppException("课件文件不存在", 404)
            return file_item(file)

    async def create(self, *, name: str, course_id: UUID, description: str, file_id: UUID, user, folder_id: UUID | None = None):
        clean_name = name.strip()
        if not clean_name:
            raise AppException("课件名称不能为空")
        async with get_session_context() as session:
            courses = {row.id: row for row in await repository.course_options(session, user)}
            course = courses.get(course_id)
            if not course:
                raise AppException("课程不存在或无权使用", 404)
            await self._require_destination(session, folder_id, course.id, course.org_id, user)
            file = await session.get(FileAttachment, file_id)
            if file is None or FILE_TYPES.get(file.extension.lower()) is None:
                raise AppException("暂不支持该文件类型")
            row = EduCourseware(
                org_id=course.org_id, course_id=course.id, folder_id=folder_id, name=clean_name, description=description.strip() or None,
                file_id=file.id, file_type_code=FILE_TYPES[file.extension.lower()], page_count=3,
                preview_json=_preview(clean_name, course.course_name), uploader_user_id=user.user_id,
                created_by=user.user_id, updated_by=user.user_id,
            )
            session.add(row)
            await session.flush()
            await file_service.bind(session, [file.id], user=user, org_id=course.org_id, scene_code=SCENE_COURSEWARE,
                                    business_type_code=BUSINESS_TYPE, business_id=row.id)
            courseware_id, org_id = row.id, course.org_id
            await session.commit()
        # 原课件先保存，知识库归档结果单独返回。
        sync = await sync_courseware_knowledge(user, course_id, org_id, source=(courseware_id, file_id, folder_id))
        detail = await self.detail(courseware_id, user)
        if sync is not None:
            detail["knowledge_sync"] = sync
        return detail

    async def replace_file(self, courseware_id, file_id, user):
        async with get_session_context() as session, session.begin():
            (row, course, _), _ = await self._require_writable(session, courseware_id, user, lock=True)
            if row.file_id == file_id:
                old_file = None
            else:
                old_id = row.file_id
                binding = dict(org_id=row.org_id, scene_code=SCENE_COURSEWARE, business_type_code=BUSINESS_TYPE, business_id=row.id)
                file, = await file_service.bind(session, [file_id], user=user, **binding)
                file_type = FILE_TYPES.get(file.extension.lower())
                if file_type is None:
                    raise AppException("暂不支持该文件类型", 422)
                row.file_id, row.file_type_code = file.id, file_type
                row.page_count, row.preview_json = 3, _preview(row.name, course.course_name)
                row.updated_at, row.updated_by = utc_now(), user.user_id
                await session.flush()
                old_file = await file_service.remove_bound_reference(session, old_id, **binding)
        if old_file is not None:
            try:
                await file_service.delete_storage_object(old_file)
            except Exception as error:
                logger.warning("清理已替换的课件附件失败 (%s): %s", old_file.id, type(error).__name__)
        sync = await sync_courseware_knowledge(user, row.course_id, row.org_id, source=(courseware_id, file_id, row.folder_id))
        return {"id": courseware_id, "knowledge_sync": sync}

    async def retry_knowledge_sync(self, courseware_id, user):
        async with get_session_context() as session:
            (row, _, _), _ = await self._require_writable(session, courseware_id, user)
        sync = await sync_courseware_knowledge(user, row.course_id, row.org_id, source=(row.id, row.file_id, row.folder_id))
        if sync is None:
            raise AppException("课程未绑定已启用的知识库", 409)
        return {"knowledge_sync": sync}

    async def share(self, courseware_id, class_ids, user, *, preserve_unavailable=False, user_ids=None, folder=False):
        if (folder or user_ids is not None) and is_model_request():
            raise AppException("文件夹和个人分享仅支持人工操作", 403)
        row_id = _uuid(courseware_id, "课件")
        async with get_session_context() as session, session.begin():
            row, permission = await self._share_target(session, row_id, user, folder=folder, lock=True)
            allowed = {item.id for item in await repository.class_options(session, user) if item.org_id == row.org_id}
            if folder:
                grants = (await repository.folder_shares(session, [row.id])).get(row.id, [])
                existing_classes = [grant.class_id for grant in grants if grant.class_id is not None]
                existing_users = [grant.recipient_user_id for grant in grants if grant.recipient_user_id is not None]
                if set(class_ids).difference(existing_classes) or set(user_ids or []).difference(existing_users):
                    if await repository.folder_has_unshareable_courseware(session, row, user, permission):
                        raise AppException("文件夹包含当前账号无权分享的课件", 403)
            else:
                existing_classes = (await repository.shares(session, [row.id])).get(row.id, []) if preserve_unavailable else []
                existing_users = (await repository.user_shares(session, [row.id])).get(row.id, []) if user_ids is not None else []
            if any(item not in allowed and (not folder or item not in existing_classes) for item in class_ids):
                raise AppException("包含无权分享的班级", 403)
            if preserve_unavailable:
                class_ids = [*class_ids, *(item for item in existing_classes if item not in allowed)]
            # 旧客户端只提交班级，省略个人接收人时保留原有授权。
            if user_ids is not None:
                user_ids = list(dict.fromkeys(user_ids))
                for recipient_id in user_ids:
                    if recipient_id not in existing_users:
                        await business_assignee_reference(session, user, row.org_id, permission, recipient_id,
                            required_permissions=RECIPIENT_PERMISSIONS)
            if folder:
                await repository.replace_folder_shares(
                    session, row, class_ids, existing_users if user_ids is None else user_ids, user,
                )
            else:
                await repository.replace_shares(session, row, class_ids, user)
                if user_ids is not None:
                    await repository.replace_user_shares(session, row, user_ids, user)
            row.updated_at = utc_now()
            row.updated_by = user.user_id
            session.add(row)
        return {"id": row_id} if folder else await self.detail(row_id, user)

    async def download(self, courseware_id, user):
        async with get_session_context() as session:
            row_id = _uuid(courseware_id, "课件")
            result = await repository.get(session, row_id, user, "courseware:export", readable=True)
            if not result and "courseware:list" in user.permissions:
                result = await repository.get(session, row_id, user, "courseware:list", readable=True)
            if not result:
                raise AppException("课件不存在或无权下载", 404)
            file = await session.get(FileAttachment, result[0].file_id)
            if file is None:
                raise AppException("课件文件不存在", 404)
            return file_item(file)

    async def download_folder(self, folder_id, user):
        if is_model_request():
            raise AppException("文件夹下载仅支持人工操作", 403)
        async with get_session_context() as session:
            folders = {row.id: row for row, _, _ in await repository.folders(session, user)}
            root = folders.get(folder_id)
            if root is None:
                raise AppException("文件夹不存在或无权下载", 404)
            subtree = folder_subtree(folders.values(), root)
            rows = await repository.folder_files(session, [folder.id for folder in subtree], root.course_id, root.org_id, user)
            target, size = await build_folder_archive(session, subtree, rows, business_type=BUSINESS_TYPE, scene=SCENE_COURSEWARE)
            return target, size, f"{archive_name(root.folder_name)}.zip"

    async def delete(self, courseware_id, user):
        row_id = _uuid(courseware_id, "课件")
        async with get_session_context() as session, session.begin():
            result = None
            if "courseware:delete" in user.permissions:
                result = await repository.get(session, row_id, user, "courseware:delete", lock=True)
            if not result and "courseware:create" in user.permissions:
                owned = await repository.get(session, row_id, user, "courseware:create", lock=True)
                # 上传权限仅允许删除本人课件，仍须满足组织范围。
                if owned and self._can_delete_own(owned[0], user):
                    result = owned
            if not result:
                raise AppException("课件不存在或无权删除", 404)
            row = result[0]
            await repository.replace_shares(session, row, [], user)
            await repository.replace_user_shares(session, row, [], user)
            row.deleted_at = utc_now()
            row.deleted_by = user.user_id
            row.updated_by = user.user_id
            session.add(row)
        return {"deleted": True}


courseware_service = CoursewareService()


async def _files(session, file_ids) -> dict:
    from sqlmodel import select

    if not file_ids:
        return {}
    return {row.id: row for row in (await session.exec(select(FileAttachment).where(FileAttachment.id.in_(file_ids)))).all()}


async def _can_read_courseware_files(session, user, courseware_id) -> bool:
    """附件访问与管理端课件读取、小程序分享范围保持一致。"""
    try:
        row_id = courseware_id if isinstance(courseware_id, UUID) else UUID(str(courseware_id))
    except (TypeError, ValueError):
        return False
    for permission in ("courseware:export", "courseware:detail", "courseware:list"):
        if permission in user.permissions and await repository.get(
            session, row_id, user, permission, readable=True,
        ):
            return True
    return "courseware:mobile" in user.permissions and await repository.is_visible_on_mobile(session, user, row_id)


register_file_access(BUSINESS_TYPE, _can_read_courseware_files)
