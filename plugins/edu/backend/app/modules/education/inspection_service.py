"""迎检资料业务：模板树维护、任务生成、材料上传/确认、归档与导出。

AI 生成本期不做（#6 已确认）：source_code 仅取 uploaded/system，POST /{id}/generate 不实现。
"""

import json
import zipfile
from pathlib import Path
from uuid import UUID

from app.modules.education.settings import get_settings
from app.core.exceptions import AppException
from app.framework.datetime_local import format_display_datetime, local_now
from app.framework.db.models import utc_now
from app.framework.db.session import get_session_context
from sqlmodel import select

from . import attachment_bridge
from .attachment_bridge import BUSINESS_INSPECTION_TASK, SCENE_INSPECTION_MATERIAL
from .evaluation_support import parse_uuid
from .inspection_models import (
    EduInspectionIndicator,
    EduInspectionMaterial,
    EduInspectionTask,
    EduInspectionTemplate,
)
from .inspection_repository import inspection_repository as repo
from .inspection_storage import delete as delete_legacy_file
from .inspection_storage import resolve_path as resolve_legacy_path

PERM_VIEW = "education:inspection:view"
PERM_TEMPLATE = "education:inspection:template"
PERM_MANAGE = "education:inspection:manage"
PERM_EXPORT = "education:inspection:export"

TASK_STATUS_LABELS = {
    "pending_generate": "待生成",
    "generating": "生成中",
    "pending_confirm": "待确认",
    "confirmed": "已确认",
    "archived": "已归档",
}
MATERIAL_STATUS_LABELS = {"existing": "已有", "generated": "已生成", "missing": "缺失", "confirmed": "已确认"}
MATERIAL_SOURCE_LABELS = {"uploaded": "人工上传", "ai": "AI 生成", "system": "系统生成"}

MATERIAL_EXTENSIONS = {
    ".doc", ".docx", ".pdf", ".xls", ".xlsx", ".csv", ".ppt", ".pptx", ".txt",
    ".jpg", ".jpeg", ".png", ".gif", ".webp", ".zip", ".rar", ".7z",
}
FILE_TYPE_BY_EXT = {
    ".doc": "DOCX", ".docx": "DOCX", ".pdf": "PDF",
    ".xls": "XLSX", ".xlsx": "XLSX", ".csv": "XLSX",
    ".ppt": "PDF", ".pptx": "PDF", ".txt": "DOCX",
    ".jpg": "IMG", ".jpeg": "IMG", ".png": "IMG", ".gif": "IMG", ".webp": "IMG",
}


def size_label(size: int | None) -> str:
    if not size:
        return ""
    if size < 1024:
        return f"{size} B"
    if size < 1024 * 1024:
        return f"{round(size / 1024)} KB"
    return f"{size / 1024 / 1024:.1f} MB"


class InspectionService:
    # ───────── 选项 ─────────
    async def options(self, user):
        async with get_session_context() as session:
            templates = await repo.templates(session)
        return {
            "templates": [
                {
                    "id": str(item.id),
                    "name": item.name,
                    "inspectionType": item.inspection_type_code,
                    "version": item.version,
                    "enabled": item.is_enabled,
                }
                for item in templates
            ],
            "canTemplate": PERM_TEMPLATE in (user.permissions or []),
            "canManage": PERM_MANAGE in (user.permissions or []),
        }

    # ───────── 模板 ─────────
    async def list_templates(self, user):
        async with get_session_context() as session:
            templates = await repo.templates(session)
            indicators = await repo.indicators(session, [item.id for item in templates])
            return [self._template_item(tpl, indicators.get(tpl.id, [])) for tpl in templates]

    async def template_detail(self, template_id, user):
        async with get_session_context() as session:
            tpl = await repo.template(session, parse_uuid(template_id, "模板"))
            if not tpl:
                raise AppException("迎检模板不存在", 404)
            indicators = (await repo.indicators(session, [tpl.id])).get(tpl.id, [])
            return self._template_item(tpl, indicators)

    async def create_template(self, payload, user):
        async with get_session_context() as session, session.begin():
            tpl = EduInspectionTemplate(
                org_id=user.org_id,
                name=payload.name.strip(),
                inspection_type_code=payload.inspection_type_code,
                version=payload.version,
                is_enabled=payload.is_enabled,
                description=payload.description,
                created_by=user.user_id,
                updated_by=user.user_id,
            )
            await repo.add(session, tpl)
            await self._write_indicators(session, tpl, payload.categories, user)
        return await self.template_detail(str(tpl.id), user)

    async def update_template(self, template_id, payload, user):
        async with get_session_context() as session, session.begin():
            tpl = await repo.template(session, parse_uuid(template_id, "模板"), lock=True)
            if not tpl:
                raise AppException("迎检模板不存在", 404)
            tpl.name = payload.name.strip()
            tpl.inspection_type_code = payload.inspection_type_code
            tpl.version = payload.version
            tpl.is_enabled = payload.is_enabled
            tpl.description = payload.description
            tpl.updated_by = user.user_id
            session.add(tpl)
            await repo.delete_indicators(session, tpl.id)
            await session.flush()
            await self._write_indicators(session, tpl, payload.categories, user)
        return await self.template_detail(str(tpl.id), user)

    async def delete_template(self, template_id, user):
        async with get_session_context() as session, session.begin():
            tpl = await repo.template(session, parse_uuid(template_id, "模板"), lock=True)
            if not tpl:
                raise AppException("迎检模板不存在", 404)
            tpl.deleted_at = utc_now()
            tpl.deleted_by = user.user_id
            tpl.updated_by = user.user_id
            session.add(tpl)
        return {"deleted": True}

    async def copy_template(self, template_id, user):
        async with get_session_context() as session, session.begin():
            tpl = await repo.template(session, parse_uuid(template_id, "模板"))
            if not tpl:
                raise AppException("迎检模板不存在", 404)
            cloned = EduInspectionTemplate(
                org_id=tpl.org_id,
                name=f"{tpl.name}（副本）",
                inspection_type_code=tpl.inspection_type_code,
                version=tpl.version,
                is_enabled=tpl.is_enabled,
                description=tpl.description,
                created_by=user.user_id,
                updated_by=user.user_id,
            )
            await repo.add(session, cloned)
            for row in (await repo.indicators(session, [tpl.id])).get(tpl.id, []):
                await repo.add(
                    session,
                    EduInspectionIndicator(
                        org_id=row.org_id,
                        template_id=cloned.id,
                        parent_id=None,
                        node_type_code=row.node_type_code,
                        level_no=row.level_no,
                        indicator_code=row.indicator_code,
                        indicator_name=row.indicator_name,
                        requirement=row.requirement,
                        description=row.description,
                        color=row.color,
                        responsible_dept=row.responsible_dept,
                        responsible_person=row.responsible_person,
                        materials_json=list(row.materials_json or []),
                        sort_no=row.sort_no,
                        is_enabled=row.is_enabled,
                        created_by=user.user_id,
                        updated_by=user.user_id,
                    ),
                )
            # 复制后重建父子关系：按 order 一一对应
        await self._rebuild_parent_after_copy(str(tpl.id), str(cloned.id), user)
        return await self.template_detail(str(cloned.id), user)

    # ───────── 任务 ─────────
    async def list_tasks(self, params, user):
        async with get_session_context() as session:
            rows, total = await repo.list_tasks(session, params)
            materials = await repo.materials(session, [row.id for row in rows])
            counts = await repo.task_status_counts(session)
            missing = await repo.missing_material_count(session)
            payload = [self._task_item(row, materials.get(row.id, []), with_tree=False) for row in rows]
        summary = {
            "total": sum(counts.values()),
            "active": counts.get("pending_confirm", 0) + counts.get("confirmed", 0) + counts.get("generating", 0) + counts.get("pending_generate", 0),
            "pendingConfirm": counts.get("pending_confirm", 0),
            "archived": counts.get("archived", 0),
            "missingMaterials": missing,
        }
        return {"list": payload, "total": total, "page": params.page, "pageSize": params.page_size, "summary": summary}

    async def task_detail(self, task_id, user):
        async with get_session_context() as session:
            task = await repo.task(session, parse_uuid(task_id, "迎检任务"))
            if not task:
                raise AppException("迎检任务不存在", 404)
            materials = (await repo.materials(session, [task.id])).get(task.id, [])
            indicators = []
            if task.template_id:
                indicators = (await repo.indicators(session, [task.template_id])).get(task.template_id, [])
            return self._task_item(task, materials, indicators=indicators, with_tree=True)

    async def create_task(self, payload, user):
        async with get_session_context() as session, session.begin():
            template = None
            if payload.template_id:
                template = await repo.template(session, parse_uuid(payload.template_id, "模板"))
                if not template:
                    raise AppException("迎检模板不存在", 404)
            prefix = f"YJ-{local_now():%Y%m}-"
            sequence = await repo.task_sequence(session, prefix) + 1
            task = EduInspectionTask(
                org_id=user.org_id,
                task_no=f"{prefix}{sequence:03d}",
                name=payload.name.strip(),
                inspection_type_code=payload.inspection_type_code,
                template_id=template.id if template else None,
                template_name_snapshot=template.name if template else None,
                academic_term=payload.academic_term,
                inspection_date=payload.inspection_date,
                issuer=payload.issuer,
                owner_user_id=user.user_id,
                owner_name=payload.owner,
                departments_json=list(payload.departments or []),
                status_code="pending_confirm",
                progress=0,
                remark=payload.remark,
                generated_at=utc_now(),
                created_by=user.user_id,
                updated_by=user.user_id,
            )
            await repo.add(session, task)

            if template:
                for row in (await repo.indicators(session, [template.id])).get(template.id, []):
                    if row.node_type_code == "category":
                        continue
                    for sort_no, definition in enumerate(row.materials_json or []):
                        await repo.add(
                            session,
                            EduInspectionMaterial(
                                org_id=task.org_id,
                                task_id=task.id,
                                indicator_id=row.id,
                                title=str(definition.get("title") or row.indicator_name)[:200],
                                file_type_code=str(definition.get("file_type_code") or "DOCX"),
                                source_code="system",
                                status_code="missing",
                                is_required=bool(definition.get("is_required")),
                                sort_no=sort_no,
                                created_by=user.user_id,
                                updated_by=user.user_id,
                            ),
                        )
            await self._refresh_progress(session, task)
        return await self.task_detail(str(task.id), user)

    async def patch_task(self, task_id, payload, user):
        async with get_session_context() as session, session.begin():
            task = await repo.task(session, parse_uuid(task_id, "迎检任务"), lock=True)
            if not task:
                raise AppException("迎检任务不存在", 404)
            for field in ("name", "academic_term", "inspection_date", "issuer", "owner", "remark"):
                value = getattr(payload, field)
                if value is not None:
                    setattr(task, "owner_name" if field == "owner" else field, value)
            if payload.departments is not None:
                task.departments_json = list(payload.departments)
            task.updated_by = user.user_id
            session.add(task)
        return await self.task_detail(str(task.id), user)

    async def delete_task(self, task_id, user):
        async with get_session_context() as session, session.begin():
            task = await repo.task(session, parse_uuid(task_id, "迎检任务"), lock=True)
            if not task:
                raise AppException("迎检任务不存在", 404)
            task.deleted_at = utc_now()
            task.deleted_by = user.user_id
            task.updated_by = user.user_id
            session.add(task)
        return {"deleted": True}

    async def confirm_task(self, task_id, user):
        async with get_session_context() as session, session.begin():
            task = await repo.task(session, parse_uuid(task_id, "迎检任务"), lock=True)
            if not task:
                raise AppException("迎检任务不存在", 404)
            task.status_code = "confirmed"
            task.confirmed_at = utc_now()
            task.confirmed_by = user.user_id
            task.updated_by = user.user_id
            session.add(task)
        return await self.task_detail(str(task.id), user)

    async def archive_task(self, task_id, user):
        async with get_session_context() as session, session.begin():
            task = await repo.task(session, parse_uuid(task_id, "迎检任务"), lock=True)
            if not task:
                raise AppException("迎检任务不存在", 404)
            if task.status_code != "confirmed":
                raise AppException("请先确认任务后再归档", 409)
            task.status_code = "archived"
            task.archived_at = utc_now()
            task.updated_by = user.user_id
            session.add(task)
        return await self.task_detail(str(task.id), user)

    # ───────── 材料 ─────────
    async def upload_material(self, task_id, title, indicator_id, is_required, file, user, material_id=None):
        if file is None:
            raise AppException("请上传材料文件")
        stored_ids: list[UUID] = []
        replaced_file_id: UUID | None = None
        replaced_key: str | None = None
        try:
            async with get_session_context() as session, session.begin():
                task = await repo.task(session, parse_uuid(task_id, "迎检任务"), lock=True)
                if not task:
                    raise AppException("迎检任务不存在", 404)
                if task.status_code == "archived":
                    raise AppException("已归档任务不可再上传材料", 409)
                filename = Path(file.filename or "").name
                extension = Path(filename).suffix.lower()
                if extension not in MATERIAL_EXTENSIONS:
                    raise AppException(f"不支持的迎检材料类型：{extension or '无扩展名'}")
                indicator_uuid = parse_uuid(indicator_id, "指标") if indicator_id else None
                max_bytes = get_settings().inspection_max_file_size_mb * 1024 * 1024
                material = None
                if material_id:
                    candidate = await repo.material(session, parse_uuid(material_id, "材料"))
                    if candidate and candidate.task_id == task.id:
                        material = candidate
                if material is None:
                    material = await self._find_material(session, task.id, indicator_uuid, title)
                stored = await attachment_bridge.store(
                    session,
                    scene_code=SCENE_INSPECTION_MATERIAL,
                    business_type_code=BUSINESS_INSPECTION_TASK,
                    business_id=task.id,
                    business_sub_id=material.id if material else None,
                    upload=file,
                    max_bytes=max_bytes,
                    user=user,
                    org_id=task.org_id,
                )
                stored_ids.append(stored.file_id)
                if material:
                    replaced_file_id = material.file_id
                    replaced_key = material.file_storage_key
                    material.file_id = stored.file_id
                    material.file_storage_key = None
                    material.original_file_name = stored.file_name
                    material.extension = extension
                    material.content_type = stored.content_type
                    material.file_size = stored.size
                    material.file_type_code = FILE_TYPE_BY_EXT.get(extension, "DOCX")
                    material.source_code = "uploaded"
                    material.status_code = "existing"
                    material.confirmed_at = None
                    material.confirmed_by = None
                    material.updated_by = user.user_id
                    session.add(material)
                else:
                    material = EduInspectionMaterial(
                        org_id=task.org_id,
                        task_id=task.id,
                        indicator_id=indicator_uuid,
                        title=(title or filename)[:200],
                        file_type_code=FILE_TYPE_BY_EXT.get(extension, "DOCX"),
                        source_code="uploaded",
                        status_code="existing",
                        is_required=bool(is_required),
                        file_id=stored.file_id,
                        original_file_name=stored.file_name,
                        extension=extension,
                        content_type=stored.content_type,
                        file_size=stored.size,
                        sort_no=await repo.material_count(session, task.id),
                        created_by=user.user_id,
                        updated_by=user.user_id,
                    )
                    await repo.add(session, material)
                await self._refresh_progress(session, task)
        except Exception:
            await attachment_bridge.safe_discard(stored_ids, user)
            raise
        await attachment_bridge.purge(replaced_file_id)
        if replaced_key:
            delete_legacy_file(replaced_key)
        return await self.task_detail(task_id, user)

    async def confirm_material(self, task_id, material_id, user):
        async with get_session_context() as session, session.begin():
            task = await repo.task(session, parse_uuid(task_id, "迎检任务"), lock=True)
            if not task:
                raise AppException("迎检任务不存在", 404)
            material = await repo.material(session, parse_uuid(material_id, "材料"))
            if not material or material.task_id != task.id:
                raise AppException("迎检材料不存在", 404)
            if task.status_code == "archived":
                raise AppException("已归档任务不可再确认材料", 409)
            if not material.file_id and not material.file_storage_key and not material.content:
                raise AppException("材料尚未上传或生成，无法确认", 409)
            material.status_code = "confirmed"
            material.confirmed_at = utc_now()
            material.confirmed_by = user.user_id
            material.updated_by = user.user_id
            session.add(material)
            await self._refresh_progress(session, task)
        return await self.task_detail(str(task.id), user)

    async def patch_material(self, task_id, material_id, payload, user):
        """人工维护材料的标题/摘要/正文；已确认的材料修改后需重新确认。"""
        async with get_session_context() as session, session.begin():
            task = await repo.task(session, parse_uuid(task_id, "迎检任务"), lock=True)
            if not task:
                raise AppException("迎检任务不存在", 404)
            if task.status_code == "archived":
                raise AppException("已归档任务不可再修改材料", 409)
            material = await repo.material(session, parse_uuid(material_id, "材料"))
            if not material or material.task_id != task.id:
                raise AppException("迎检材料不存在", 404)
            if payload.title is not None:
                material.title = payload.title
            if payload.summary is not None:
                material.summary = payload.summary
            if payload.content is not None:
                material.content = payload.content
            if material.status_code == "confirmed":
                if material.file_id or material.file_storage_key:
                    material.status_code = "existing"
                elif material.content:
                    material.status_code = "generated"
                else:
                    material.status_code = "missing"
                material.confirmed_at = None
                material.confirmed_by = None
            material.updated_by = user.user_id
            session.add(material)
            await self._refresh_progress(session, task)
        return await self.task_detail(str(task.id), user)

    async def delete_material(self, task_id, material_id, user):
        stored_file_id: UUID | None = None
        legacy_key: str | None = None
        async with get_session_context() as session, session.begin():
            task = await repo.task(session, parse_uuid(task_id, "迎检任务"), lock=True)
            if not task:
                raise AppException("迎检任务不存在", 404)
            material = await repo.material(session, parse_uuid(material_id, "材料"))
            if not material or material.task_id != task.id:
                raise AppException("迎检材料不存在", 404)
            stored_file_id = material.file_id
            legacy_key = material.file_storage_key
            await session.delete(material)
            await session.flush()
            await self._refresh_progress(session, task)
        await attachment_bridge.purge(stored_file_id)
        if legacy_key:
            delete_legacy_file(legacy_key)
        return await self.task_detail(str(task.id), user)

    async def download_material(self, task_id, material_id, user):
        async with get_session_context() as session:
            task = await repo.task(session, parse_uuid(task_id, "迎检任务"))
            if not task:
                raise AppException("迎检任务不存在", 404)
            material = await repo.material(session, parse_uuid(material_id, "材料"))
            if not material or material.task_id != task.id:
                raise AppException("迎检材料不存在", 404)
            filename = material.original_file_name or "material"
            content_type = material.content_type or "application/octet-stream"
            url = await attachment_bridge.signed_url(session, material.file_id)
            if url:
                return url, None, filename, content_type
            if not material.file_storage_key:
                raise AppException("迎检材料不存在", 404)
            path = resolve_legacy_path(material.file_storage_key)
            if not path.is_file():
                raise AppException("迎检材料文件不存在", 404)
            return None, path, filename, content_type

    async def preview_material(self, task_id, material_id, user):
        from app.auth.scope_filters import resolve_write_org_id
        from .inspection_preview import extract_preview
        async with get_session_context() as session:
            task = await repo.task(session, parse_uuid(task_id, "迎检任务"))
            if not task:
                raise AppException("迎检任务不存在", 404)
            resolve_write_org_id(user, task.org_id, PERM_VIEW)
            material = await repo.material(session, parse_uuid(material_id, "材料"))
            if not material or material.task_id != task.id:
                raise AppException("迎检材料不存在", 404)
            if material.content:
                return {"text": material.content, "notice": ""}
            if (material.file_size or 0) > 20 * 1024 * 1024:
                return {"text": "", "notice": "文件超过20MB，请下载原文件查看"}
            content = await attachment_bridge.read_bytes(session, material.file_id)
            if content is None and material.file_storage_key:
                path = resolve_legacy_path(material.file_storage_key)
                if path.is_file() and path.stat().st_size <= 20 * 1024 * 1024:
                    content = path.read_bytes()
            if content is None:
                raise AppException("材料文件不存在，请重新上传", 404)
            return extract_preview(content, material.extension or Path(material.original_file_name or "").suffix)

    async def export_task(self, task_id, user):
        """导出任务资料包（ZIP：manifest.json + 已上传材料）。格式参数本期忽略，统一 ZIP。"""
        detail = await self.task_detail(task_id, user)
        async with get_session_context() as session:
            task = await repo.task(session, parse_uuid(task_id, "迎检任务"))
            materials = (await repo.materials(session, [task.id])).get(task.id, [])
            payloads: list[tuple[str, bytes]] = []
            for row in materials:
                name = row.original_file_name or str(row.id)
                if row.file_id:
                    content = await attachment_bridge.read_bytes(session, row.file_id)
                    if content is not None:
                        payloads.append((name, content))
                elif row.file_storage_key:
                    path = resolve_legacy_path(row.file_storage_key)
                    if path.is_file():
                        payloads.append((name, path.read_bytes()))
        # 导出包是即时生成的交付物，不属于附件，仍写在迎检资料目录下。
        target_dir = resolve_legacy_path(f"export/{task.id}")
        target_dir.mkdir(parents=True, exist_ok=True)
        target = target_dir / f"{task.task_no}-{local_now():%Y%m%d%H%M%S}.zip"
        manifest = {
            "taskNo": detail["taskNo"],
            "name": detail["name"],
            "inspectionType": detail["inspectionType"],
            "academicTerm": detail["academicTerm"],
            "inspectionDate": detail["inspectionDate"],
            "issuer": detail["issuer"],
            "owner": detail["owner"],
            "departments": detail["departments"],
            "status": detail["status"],
            "progress": detail["progress"],
            "categories": detail["categories"],
        }
        with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))
            for name, content in payloads:
                archive.writestr(f"materials/{name}", content)
        return target, target.name, "application/zip"

    # ───────── 内部工具 ─────────
    async def _find_material(self, session, task_id: UUID, indicator_id: UUID | None, title: str):
        rows = (await repo.materials(session, [task_id])).get(task_id, [])
        key = (title or "").strip()
        for row in rows:
            if row.indicator_id == indicator_id and (row.title or "").strip() == key:
                return row
        return None

    async def _refresh_progress(self, session, task: EduInspectionTask) -> None:
        rows = (await repo.materials(session, [task.id])).get(task.id, [])
        total = len(rows)
        if not total:
            task.progress = 0
        else:
            done = len([row for row in rows if row.status_code in ("existing", "generated", "confirmed")])
            task.progress = int(round(done * 100 / total))
        if task.status_code in ("pending_generate", "generating"):
            task.status_code = "pending_confirm"
        session.add(task)

    async def _write_indicators(self, session, tpl, categories, user) -> None:
        for category_index, category in enumerate(categories or []):
            node = EduInspectionIndicator(
                org_id=tpl.org_id,
                template_id=tpl.id,
                parent_id=None,
                node_type_code="category",
                level_no=0,
                indicator_code=category.indicator_code,
                indicator_name=category.indicator_name,
                description=category.description,
                color=category.color,
                sort_no=category_index,
                is_enabled=category.is_enabled,
                created_by=user.user_id,
                updated_by=user.user_id,
            )
            await repo.add(session, node)
            for indicator_index, indicator in enumerate(category.indicators or []):
                await repo.add(
                    session,
                    EduInspectionIndicator(
                        org_id=tpl.org_id,
                        template_id=tpl.id,
                        parent_id=node.id,
                        node_type_code="indicator",
                        level_no=1,
                        indicator_code=indicator.indicator_code,
                        indicator_name=indicator.indicator_name,
                        requirement=indicator.requirement,
                        responsible_dept=indicator.responsible_dept,
                        responsible_person=indicator.responsible_person,
                        materials_json=[item.model_dump() for item in (indicator.materials or [])],
                        sort_no=indicator_index,
                        is_enabled=indicator.is_enabled,
                        created_by=user.user_id,
                        updated_by=user.user_id,
                    ),
                )

    async def _rebuild_parent_after_copy(self, source_id: str, cloned_id: str, user) -> None:
        """复制模板时父节点为最后重建：按同一模板内节点的原始先后顺序一一对应重建父子。"""
        async with get_session_context() as session, session.begin():
            cloned = await repo.template(session, parse_uuid(cloned_id, "模板"))
            if not cloned:
                return
            rows = (
                await session.exec(
                    select(EduInspectionIndicator)
                    .where(EduInspectionIndicator.template_id == cloned.id)
                    .order_by(EduInspectionIndicator.level_no, EduInspectionIndicator.sort_no, EduInspectionIndicator.created_at)
                )
            ).all()
            current_category_id = None
            for row in rows:
                if row.node_type_code == "category":
                    current_category_id = row.id
                else:
                    row.parent_id = current_category_id
                    session.add(row)

    def _material_items(self, rows, indicator_id: UUID | None = None):
        return [self._material_item(row) for row in rows if indicator_id is None or row.indicator_id == indicator_id]

    def _material_item(self, row) -> dict:
        return {
            "id": str(row.id),
            "indicatorId": str(row.indicator_id) if row.indicator_id else "",
            "title": row.title,
            "fileType": row.file_type_code,
            "source": row.source_code,
            "status": row.status_code,
            "required": row.is_required,
            "size": size_label(row.file_size),
            "updatedAt": format_display_datetime(row.updated_at) or "",
            "summary": row.summary or "",
            "content": row.content or "",
            "fileName": row.original_file_name or "",
        }

    def _indicator_item(self, row, materials=None) -> dict:
        if materials is None:
            materials = [
                {
                    "id": "",
                    "title": str(item.get("title") or ""),
                    "fileType": str(item.get("file_type_code") or "DOCX"),
                    "source": "system",
                    "status": "missing",
                    "required": bool(item.get("is_required")),
                    "size": "",
                    "updatedAt": "",
                    "summary": "",
                    "content": "",
                    "fileName": "",
                }
                for item in (row.materials_json or [])
            ]
        return {
            "id": str(row.id),
            "code": row.indicator_code or "",
            "name": row.indicator_name,
            "requirement": row.requirement or "",
            "responsibleDepartment": row.responsible_dept or "",
            "responsiblePerson": row.responsible_person or "",
            "enabled": row.is_enabled,
            "materials": materials,
        }

    def _template_item(self, tpl, indicators) -> dict:
        return {
            "id": str(tpl.id),
            "name": tpl.name,
            "inspectionType": tpl.inspection_type_code,
            "version": tpl.version,
            "enabled": tpl.is_enabled,
            "updatedAt": format_display_datetime(tpl.updated_at) or "",
            "description": tpl.description or "",
            "categories": self._categories(indicators, materials_by_indicator=None),
        }

    def _categories(self, indicators, materials_by_indicator) -> list[dict]:
        categories = [row for row in indicators if row.node_type_code == "category"]
        plain = [row for row in indicators if row.node_type_code != "category"]
        grouped: dict[UUID, list] = {row.id: [] for row in categories}
        orphan: list = []
        for row in plain:
            if row.parent_id in grouped:
                grouped[row.parent_id].append(row)
            else:
                orphan.append(row)

        def build(rows):
            if materials_by_indicator is None:
                return [self._indicator_item(row) for row in rows]
            return [self._indicator_item(row, materials_by_indicator.get(row.id, [])) for row in rows]

        result = [
            {
                "id": str(row.id),
                "code": row.indicator_code or "",
                "name": row.indicator_name,
                "description": row.description or "",
                "color": row.color or "",
                "enabled": row.is_enabled,
                "indicators": build(grouped[row.id]),
            }
            for row in categories
        ]
        if orphan:
            result.insert(
                0,
                {
                    "id": "",
                    "code": "default",
                    "name": "未分类",
                    "description": "",
                    "color": "#909399",
                    "enabled": True,
                    "indicators": build(orphan),
                },
            )
        return result

    def _task_item(self, task, materials, *, indicators=None, with_tree: bool) -> dict:
        item = {
            "id": str(task.id),
            "taskNo": task.task_no,
            "name": task.name,
            "inspectionType": task.inspection_type_code,
            "academicTerm": task.academic_term or "",
            "inspectionDate": task.inspection_date.isoformat() if task.inspection_date else "",
            "issuer": task.issuer or "",
            "owner": task.owner_name or "",
            "departments": list(task.departments_json or []),
            "templateId": str(task.template_id) if task.template_id else "",
            "templateName": task.template_name_snapshot or "",
            "status": task.status_code,
            "statusLabel": TASK_STATUS_LABELS.get(task.status_code, task.status_code),
            "progress": task.progress,
            "createdAt": format_display_datetime(task.created_at) or "",
            "updatedAt": format_display_datetime(task.updated_at) or "",
            "remark": task.remark or "",
            "deletedAt": format_display_datetime(task.deleted_at) or "",
            "categories": [],
        }
        if with_tree:
            by_indicator: dict[UUID | None, list] = {}
            for row in materials:
                by_indicator.setdefault(row.indicator_id, []).append(row)
            item["categories"] = self._categories(
                indicators or [],
                materials_by_indicator={key: self._material_items(value) for key, value in by_indicator.items() if key is not None},
            )
            item["materials"] = [self._material_item(row) for row in materials]
        return item


inspection_service = InspectionService()
