from fastapi import APIRouter, Depends, File, Form, UploadFile
from fastapi.responses import FileResponse

from .attachment_bridge import download_response

from app.auth.dependencies import require_permissions
from app.auth.schemas import AuthenticatedUser
from app.core.response import success_response

from .inspection_schemas import (
    MaterialPatch,
    TaskCreate,
    TaskPatch,
    TaskQuery,
    TemplateSave,
)
from .inspection_service import (
    PERM_EXPORT,
    PERM_MANAGE,
    PERM_TEMPLATE,
    PERM_VIEW,
    inspection_service as service,
)

templates_router = APIRouter(prefix="/inspection-templates")
tasks_router = APIRouter(prefix="/inspection-tasks")

VIEW = require_permissions([PERM_VIEW])
TEMPLATE = require_permissions([PERM_TEMPLATE])
MANAGE = require_permissions([PERM_MANAGE])
EXPORT = require_permissions([PERM_EXPORT])


# ───────── 模板 ─────────
@templates_router.get("")
async def list_templates(user: AuthenticatedUser = Depends(VIEW)):
    return success_response(await service.list_templates(user))


@templates_router.post("")
async def create_template(payload: TemplateSave, user: AuthenticatedUser = Depends(TEMPLATE)):
    return success_response(await service.create_template(payload, user))


@templates_router.get("/{template_id}")
async def template_detail(template_id: str, user: AuthenticatedUser = Depends(VIEW)):
    return success_response(await service.template_detail(template_id, user))


@templates_router.put("/{template_id}")
async def update_template(template_id: str, payload: TemplateSave, user: AuthenticatedUser = Depends(TEMPLATE)):
    return success_response(await service.update_template(template_id, payload, user))


@templates_router.delete("/{template_id}")
async def delete_template(template_id: str, user: AuthenticatedUser = Depends(TEMPLATE)):
    return success_response(await service.delete_template(template_id, user))


@templates_router.post("/{template_id}/copy")
async def copy_template(template_id: str, user: AuthenticatedUser = Depends(TEMPLATE)):
    return success_response(await service.copy_template(template_id, user))


# ───────── 任务 ─────────
@tasks_router.get("/options")
async def task_options(user: AuthenticatedUser = Depends(VIEW)):
    return success_response(await service.options(user))


@tasks_router.get("")
async def list_tasks(query: TaskQuery = Depends(), user: AuthenticatedUser = Depends(VIEW)):
    return success_response(await service.list_tasks(query, user))


@tasks_router.post("")
async def create_task(payload: TaskCreate, user: AuthenticatedUser = Depends(MANAGE)):
    return success_response(await service.create_task(payload, user))


@tasks_router.get("/{task_id}")
async def task_detail(task_id: str, user: AuthenticatedUser = Depends(VIEW)):
    return success_response(await service.task_detail(task_id, user))


@tasks_router.patch("/{task_id}")
async def patch_task(task_id: str, payload: TaskPatch, user: AuthenticatedUser = Depends(MANAGE)):
    return success_response(await service.patch_task(task_id, payload, user))


@tasks_router.delete("/{task_id}")
async def delete_task(task_id: str, user: AuthenticatedUser = Depends(MANAGE)):
    return success_response(await service.delete_task(task_id, user))


@tasks_router.post("/{task_id}/confirm")
async def confirm_task(task_id: str, user: AuthenticatedUser = Depends(MANAGE)):
    return success_response(await service.confirm_task(task_id, user))


@tasks_router.post("/{task_id}/archive")
async def archive_task(task_id: str, user: AuthenticatedUser = Depends(MANAGE)):
    return success_response(await service.archive_task(task_id, user))


@tasks_router.post("/{task_id}/export")
async def export_task(task_id: str, user: AuthenticatedUser = Depends(EXPORT)):
    path, filename, content_type = await service.export_task(task_id, user)
    return FileResponse(path, filename=filename, media_type=content_type)


@tasks_router.post("/{task_id}/materials")
async def upload_material(
    task_id: str,
    title: str = Form(...),
    indicator_id: str | None = Form(None),
    material_id: str | None = Form(None),
    is_required: bool = Form(False),
    file: UploadFile = File(...),
    user: AuthenticatedUser = Depends(MANAGE),
):
    return success_response(
        await service.upload_material(task_id, title, indicator_id, is_required, file, user, material_id)
    )


@tasks_router.get("/{task_id}/materials/{material_id}/download")
async def download_material(task_id: str, material_id: str, user: AuthenticatedUser = Depends(VIEW)):
    url, path, filename, content_type = await service.download_material(task_id, material_id, user)
    return download_response(url=url, path=path, filename=filename, content_type=content_type)


@tasks_router.get("/{task_id}/materials/{material_id}/preview")
async def preview_material(task_id: str, material_id: str, user: AuthenticatedUser = Depends(VIEW)):
    return success_response(await service.preview_material(task_id, material_id, user))


@tasks_router.patch("/{task_id}/materials/{material_id}")
async def patch_material(
    task_id: str,
    material_id: str,
    payload: MaterialPatch,
    user: AuthenticatedUser = Depends(MANAGE),
):
    return success_response(
        await service.patch_material(task_id, material_id, payload, user)
    )


@tasks_router.post("/{task_id}/materials/{material_id}/confirm")
async def confirm_material(task_id: str, material_id: str, user: AuthenticatedUser = Depends(MANAGE)):
    return success_response(await service.confirm_material(task_id, material_id, user))


@tasks_router.delete("/{task_id}/materials/{material_id}")
async def delete_material(task_id: str, material_id: str, user: AuthenticatedUser = Depends(MANAGE)):
    return success_response(await service.delete_material(task_id, material_id, user))


__all__ = ["templates_router", "tasks_router"]
