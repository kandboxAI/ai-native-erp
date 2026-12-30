"""统一响应、动作权限和租户启用守卫；计算及持久化由 Service 处理。"""

import importlib.util
from urllib.parse import quote as url_quote
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from sqlalchemy.exc import IntegrityError

from app.auth.dependencies import require_permissions, require_plugin_enabled
from app.core.response import success_response
from app.core.exceptions import AppException
from ..drawing_formats import drawing_limits_mb
from .config import plan_targets, quick_providers, settings
from .native_cad import dwg_converter, general_converter, hoops_reader, parasolid_reader
from .pricing import IncompleteQuote
from .repository import LIST, MANAGE, ANALYZE, APPROVE, RULES
from .rules import ApplyRules, ManualFieldsEdit, NewQuoteProcess, RulesEdit
from .schemas import PartEdit, AnalysisRequest, AdoptDraft, Approval, MaterialSelectionRequest
from .service import service

router = APIRouter(prefix="/cnc", dependencies=[Depends(require_plugin_enabled("mes"))])


@router.get("/health")
async def health(user=Depends(require_permissions([LIST]))):
    config = settings()
    providers = quick_providers(config)
    targets = plan_targets(config)
    planning = targets[0]
    return success_response(
        {
            "drawing_limits_mb": drawing_limits_mb(),
            "ai_configured": bool(config.ai_api_key.get_secret_value()),
            "ai_model": config.ai_model,
            "plan_configured": any(target.configured for target in targets),
            "plan_primary_configured": planning.configured,
            "plan_fallback_provider": targets[1].provider if len(targets) > 1 else None,
            "plan_fallback_model": targets[1].model if len(targets) > 1 else None,
            "plan_provider": planning.provider,
            "plan_model": planning.model,
            "ocr_configured": bool(providers),
            "ocr": config.qwen_model if "qwen" in providers else config.paddleocr_model,
            "dwg_configured": dwg_converter(config) is not None,
            "native_cad_configured": general_converter(config) is not None,
            "parasolid_configured": parasolid_reader(config) is not None,
            "hoops_reader_configured": hoops_reader(config) is not None,
            "cad_available": hoops_reader(config) is not None or importlib.util.find_spec("OCP") is not None,
        }
    )


@router.get("/parts")
async def listing(
    deleted: bool = False,
    search: str = Query("", max_length=200),
    page: int = Query(1, ge=1),
    page_size: int = Query(200, ge=1, le=200),
    user=Depends(require_permissions([LIST])),
):
    return success_response(await service.listing(user, deleted, search, page, page_size))


@router.post("/pdf-groups")
async def pdf_groups(file: UploadFile = File(...), user=Depends(require_permissions([LIST, MANAGE]))):
    return success_response(await service.pdf_groups(file, user))


@router.post("/parts")
async def create(
    files: list[UploadFile] = File(...),
    name: str = Form("", max_length=200),
    quantity: int = Form(1),
    pdf_pages: list[int] | None = Form(None),
    user=Depends(require_permissions([LIST, MANAGE])),
):
    return success_response(await service.create(files, name, quantity, user, pdf_pages=pdf_pages))


@router.post("/parts/{part_id}/files")
async def revise_files(
    part_id: UUID,
    files: list[UploadFile] = File(...),
    version_no: int = Form(..., ge=1),
    remove_ids: list[UUID] | None = Form(None),
    cloud_allowed: bool = Form(False),
    user=Depends(require_permissions([LIST, MANAGE, ANALYZE])),
):
    return success_response(await service.revise_files(
        part_id, version_no, files, remove_ids or [], cloud_allowed, user
    ))


@router.get("/parts/{part_id}")
async def detail(part_id: UUID, user=Depends(require_permissions([LIST]))):
    return success_response(await service.detail(part_id, user))


@router.get("/parts/{part_id}/status")
async def status(part_id: UUID, user=Depends(require_permissions([LIST]))):
    return success_response(await service.detail(part_id, user, status_only=True))


@router.get("/parts/{part_id}/processes")
async def process_options(part_id:UUID,user=Depends(require_permissions([LIST]))):
    return success_response(await service.process_options(part_id,user))


@router.put("/parts/{part_id}")
async def edit(part_id: UUID, body: PartEdit, user=Depends(require_permissions([LIST, MANAGE]))):
    return success_response(await service.edit(part_id, body, user))


@router.post("/parts/{part_id}/create-process-and-bind")
async def create_process_and_bind(
    part_id: UUID, body: NewQuoteProcess,
    user=Depends(require_permissions([LIST, MANAGE, RULES, "mes:archive:process:manage"])),
):
    try:
        return success_response(await service.create_process_and_bind(part_id, body, user))
    except IntegrityError as error:
        raise AppException("工艺档案或报价规则已变化，请核对工艺编号后重试", 409) from error


@router.delete("/parts/{part_id}")
async def remove(
    part_id: UUID, version_no: int = Query(ge=1), user=Depends(require_permissions([LIST, MANAGE]))
):
    return success_response(await service.delete_or_restore(part_id, user, version=version_no))


@router.post("/parts/{part_id}/restore")
async def restore(part_id: UUID, user=Depends(require_permissions([LIST, MANAGE]))):
    return success_response(await service.delete_or_restore(part_id, user, restore=True))


@router.get("/quote-rules")
async def rules(org_id: UUID | None = None, user=Depends(require_permissions([LIST]))):
    return success_response(await service.rules(user, org_id=org_id))


@router.put("/quote-rules")
async def save_rules(
    body: RulesEdit | ManualFieldsEdit, org_id: UUID | None = None, user=Depends(require_permissions([LIST, RULES]))
):
    return success_response(await service.rules(user, body, org_id))


@router.post("/parts/{part_id}/apply-rules")
async def fill(part_id: UUID, body: ApplyRules, user=Depends(require_permissions([LIST, MANAGE]))):
    return success_response(await service.fill_rules(part_id, body, user))


@router.post("/parts/{part_id}/adopt-draft")
async def adopt(part_id: UUID, body: AdoptDraft, user=Depends(require_permissions([LIST, MANAGE]))):
    return success_response(await service.fill_rules(part_id, body, user, adopt=True))


@router.post("/parts/{part_id}/analyze")
async def analyze(
    part_id: UUID, body: AnalysisRequest, user=Depends(require_permissions([LIST, MANAGE, ANALYZE]))
):
    return success_response(await service.queue(part_id, body, user))


@router.post("/parts/{part_id}/select-material")
async def select_material(
    part_id: UUID,
    body: MaterialSelectionRequest,
    user=Depends(require_permissions([LIST, MANAGE, ANALYZE])),
):
    return success_response(await service.select_material(part_id, body, user))


@router.post("/jobs/{job_id}/reconcile")
async def reconcile(job_id: UUID, user=Depends(require_permissions([LIST, ANALYZE]))):
    return success_response(await service.reconcile(job_id, user))


@router.post("/jobs/{job_id}/cancel")
async def cancel(job_id: UUID, user=Depends(require_permissions([LIST, MANAGE, ANALYZE]))):
    return success_response(await service.cancel(job_id, user))


@router.get("/files/{file_id}")
async def original(file_id: UUID, user=Depends(require_permissions([LIST]))):
    content, media, name = await service.file_content(file_id, user)
    return Response(
        content,
        media_type=media,
        headers={"Content-Disposition": f"inline; filename*=UTF-8''{url_quote(name)}"},
    )


@router.get("/parts/{part_id}/assets/{filename}")
async def asset(part_id: UUID, filename: str, user=Depends(require_permissions([LIST]))):
    return FileResponse(await service.artifact(part_id, filename, user))


@router.get("/parts/{part_id}/ocr-export")
async def ocr_export(part_id: UUID, user=Depends(require_permissions([LIST]))):
    return Response(
        await service.ocr_export(part_id, user),
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="document-{part_id}.zip"'},
    )


@router.post("/parts/{part_id}/quote")
async def evaluate(part_id: UUID, user=Depends(require_permissions([LIST, MANAGE]))):
    try:
        return success_response(await service.evaluate(part_id, user))
    except IncompleteQuote as error:
        return JSONResponse(
            status_code=422, content={"code": 422, "message": str(error), "data": {"missing": error.missing}}
        )


@router.post("/quotes/{quote_id}/approve")
async def approve(quote_id: UUID, body: Approval, user=Depends(require_permissions([LIST, APPROVE]))):
    return success_response(await service.approve(quote_id, user))


@router.get("/quotes/{quote_id}/export/{format}")
async def export(quote_id: UUID, format: str, user=Depends(require_permissions([LIST]))):
    quote = await service.export_context(quote_id, user)
    if format == "xlsx":
        from .exports import xlsx_bytes

        data, media = xlsx_bytes(quote), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    elif format == "pdf":
        from .exports import pdf_bytes

        data, media = pdf_bytes(quote), "application/pdf"
    else:
        raise AppException("不支持的导出格式", 404)
    return Response(
        data,
        media_type=media,
        headers={"Content-Disposition": f'attachment; filename="quote-{quote_id}.{format}"'},
    )
