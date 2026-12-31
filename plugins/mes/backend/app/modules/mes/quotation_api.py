import asyncio
from .drawing_preview import inspect_pdf, render_pdf_page
from io import BytesIO
from pathlib import Path
from typing import Literal
from urllib.parse import quote as url_quote
from uuid import UUID
from zipfile import ZipFile, ZIP_DEFLATED
from fastapi import APIRouter, Depends, File, UploadFile, Query
from fastapi.responses import Response
from sqlalchemy.exc import IntegrityError
from app.auth.dependencies import require_permissions, require_plugin_enabled
from app.core.exceptions import AppException
from app.core.response import success_response, paginated_response
from app.framework.db.session import get_session_context
from app.modules.file.service import service as files
from .quotation_schemas import QuotationBody, EngineeringBody, QuotationCommand, QuotationCncBody, QuotationAdoptBody, QuotationApprovalBody, QuotationFinalApprovalBody, QuotationAdoptionPreview, QuotationBatchAdopt
from .quotation_schemas import ManualCost, ProcessCost, ManualMaterial, QuotationExportContact, QuotationFinalReviewSubmission, QuotationRecognitionBody
from .drawing_formats import drawing_limits_mb
from .quotation_schemas import DrawingReviewRetry
from .quotation_service import calculate_manual_cost, service
from .quotation_repository import repository
from .quotation_exports import workbook
from .quotation_imports import import_template, inspect_import
from .xlsx_import import MAX_BYTES

router = APIRouter(prefix="/quotations", dependencies=[Depends(require_plugin_enabled("mes"))])
LIST = "mes:quotation:list"
EXPORT = "mes:quotation:export"


@router.get("/drawing-limits")
async def drawing_limits(user=Depends(require_permissions([LIST, "mes:quotation:manage"]))):
    return success_response(drawing_limits_mb())


@router.get("/historical-prices")
async def historical_prices(drawing_no: str = Query(min_length=1, max_length=64), customer_id: UUID | None = None,
        page: int = Query(default=1, ge=1), page_size: int = Query(default=20, ge=1, le=100),
        user=Depends(require_permissions([LIST, "mes:quotation:price"]))):
    return paginated_response(**await service.historical_prices(user, drawing_no, customer_id, page, page_size))


@router.get("/import-template")
async def template(user=Depends(require_permissions([LIST, "mes:quotation:manage"]))):
    return Response(import_template(), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{url_quote('询价货品导入模板.xlsx')}"})


@router.post("/import-preview")
async def preview(file: UploadFile = File(...), user=Depends(require_permissions([LIST, "mes:quotation:manage"]))):
    if not (file.filename or "").lower().endswith(".xlsx"):
        raise AppException("请上传系统模板格式的 .xlsx 文件", 422)
    async with get_session_context() as session:
        options = await service.fee_options(session)
    return success_response(inspect_import(await file.read(MAX_BYTES+1), options))


@router.get("")
async def listing(keyword: str = Query("", max_length=128), status: str = Query("", max_length=32),
        page: int = Query(1, ge=1), page_size: int = Query(50, ge=1, le=200), user=Depends(require_permissions([LIST]))):
    return paginated_response(**await service.page(user, keyword, status, page, page_size))


@router.get("/customers")
async def customers(org_id: UUID | None = None, user=Depends(require_permissions([LIST, "mes:quotation:manage"]))):
    return success_response(await service.customers(org_id, user))


@router.post("/files")
async def upload(file: UploadFile = File(...), user=Depends(require_permissions([LIST, "mes:quotation:manage"]))):
    return success_response(await service.upload(file, user))


@router.post("")
async def create(body: QuotationBody, user=Depends(require_permissions([LIST, "mes:quotation:manage"]))):
    return success_response(await service.save(None, body, user))


@router.post("/submit")
async def create_and_submit(body: QuotationBody, user=Depends(require_permissions([LIST, "mes:quotation:manage"]))):
    return success_response(await service.save(None, body, user, submit=True))


@router.get("/{identifier}")
async def detail(identifier: UUID, user=Depends(require_permissions([LIST]))):
    return success_response(await service.detail(identifier, user))


@router.get("/{identifier}/drawing-review")
async def drawing_review(identifier: UUID, user=Depends(require_permissions([LIST, "mes:quotation:manage"]))):
    return success_response(await service.drawing_reviews(identifier, user))


@router.post("/{identifier}/drawing-review/retry")
async def retry_drawing_review(identifier: UUID, body: DrawingReviewRetry,
                               user=Depends(require_permissions([LIST, "mes:quotation:manage"]))):
    return success_response(await service.drawing_reviews(identifier, user, retry=body))


@router.get("/{identifier}/recognition")
async def recognition_progress(identifier: UUID, user=Depends(require_permissions([LIST, "mes:quotation:price"]))):
    return success_response(await service.recognition_progress(identifier, user))


@router.post("/{identifier}/recognition")
async def recognize(identifier: UUID, body: QuotationRecognitionBody,
        user=Depends(require_permissions([LIST, "mes:quotation:price", "mes:quote:list", "mes:quote:manage", "mes:quote:analyze"]))):
    return success_response(await service.recognition_progress(identifier, user, body))


@router.get("/{identifier}/cnc-records")
async def cnc_progress(identifier: UUID,
        user=Depends(require_permissions([LIST, "mes:quotation:price", "mes:quote:list"]))):
    return success_response(await service.cnc_progress(identifier, user))


@router.get("/{identifier}/exchange-rate")
async def exchange_rate(identifier: UUID, quote_currency: Literal["CNY", "EUR", "USD"],
        user=Depends(require_permissions([LIST, "mes:quotation:price"]))):
    return success_response(await service.exchange_rate(identifier, quote_currency, user))


@router.put("/{identifier}")
async def save(identifier: UUID, body: QuotationBody, user=Depends(require_permissions([LIST, "mes:quotation:manage"]))):
    return success_response(await service.save(identifier, body, user))


@router.delete("/{identifier}")
async def delete_draft(identifier: UUID, version_no: int = Query(ge=1),
        user=Depends(require_permissions([LIST, "mes:quotation:manage"]))):
    return success_response(await service.delete_draft(identifier, version_no, user))


@router.post("/{identifier}/submit")
async def save_and_submit(identifier: UUID, body: QuotationBody, user=Depends(require_permissions([LIST, "mes:quotation:manage"]))):
    return success_response(await service.save(identifier, body, user, submit=True))


@router.get("/{identifier}/manual-history/{line_id}")
async def manual_history(identifier: UUID, line_id: UUID,
                         user=Depends(require_permissions([LIST, "mes:quotation:price"]))):
    return success_response(await service.manual_history(identifier, line_id, user))


@router.get("/{identifier}/manual-materials")
async def manual_materials(identifier: UUID, convert: bool = True, include_fields: bool = False,
                           user=Depends(require_permissions([LIST, "mes:quotation:price"]))):
    return success_response(await service.manual_materials(identifier, user, convert=convert, include_fields=include_fields))


@router.post("/{identifier}/manual-materials")
async def add_manual_material(identifier: UUID, body: ManualMaterial, convert: bool = True,
                              user=Depends(require_permissions([LIST, "mes:quotation:price"]))):
    try:
        return success_response(await service.manual_materials(identifier, user, body, convert=convert))
    except IntegrityError as exc:
        raise AppException("材料库已变化，请重新打开核价窗口", 409) from exc


@router.post("/manual-cost/batch-preview")
async def batch_manual_cost(body: list[ManualCost | ProcessCost], user=Depends(require_permissions([LIST, "mes:quotation:price"]))):
    if not 1 <= len(body) <= 500:
        raise AppException("一次请选择 1 至 500 项货品", 422)
    return success_response([calculate_manual_cost(item) for item in body])


@router.post("/manual-cost/preview")
async def preview_manual_cost(body: ManualCost | ProcessCost, user=Depends(require_permissions([LIST, "mes:quotation:price"]))):
    return success_response(calculate_manual_cost(body))


@router.put("/{identifier}/engineering")
async def engineering(identifier: UUID, body: EngineeringBody, user=Depends(require_permissions([LIST, "mes:quotation:price"]))):
    return success_response(await service.engineering(identifier, body, user))


@router.post("/{identifier}/engineering/submit")
async def engineering_and_submit(identifier: UUID, body: EngineeringBody, user=Depends(require_permissions([LIST, "mes:quotation:price"]))):
    return success_response(await service.engineering(identifier, body, user, submit=True))


@router.post("/{identifier}/revisions")
async def revision(identifier: UUID, body: QuotationCommand, user=Depends(require_permissions([LIST, "mes:quotation:manage"]))):
    try:
        result = await service.revise(identifier, body, user)
    except IntegrityError as error:
        raise AppException("报价已产生新修订，请刷新后重试", 409) from error
    return success_response(result)


@router.post("/{identifier}/actions/{action}")
async def command(identifier: UUID, action: str, body: QuotationCommand, user=Depends(require_permissions([LIST]))):
    return success_response(await service.command(identifier, action, body, user))


@router.post("/{identifier}/approve")
async def approve(identifier: UUID, body: QuotationApprovalBody, user=Depends(require_permissions([LIST, "mes:quotation:approve"]))):
    return success_response(await service.approve(identifier, body, user))


@router.post("/{identifier}/submit-final-review")
async def submit_final_review(identifier: UUID, body: QuotationFinalReviewSubmission,
        user=Depends(require_permissions([LIST, "mes:quotation:manage"]))):
    return success_response(await service.submit_final_review(identifier, body, user))


@router.post("/{identifier}/final-approve")
async def final_approve(identifier: UUID, body: QuotationFinalApprovalBody, user=Depends(require_permissions([LIST, "mes:quotation:final_approve"]))):
    return success_response(await service.final_approve(identifier, body, user))


@router.post("/{identifier}/lines/{line_id}/cnc")
async def prepare_cnc(identifier: UUID, line_id: UUID, body: QuotationCncBody,
        user=Depends(require_permissions([LIST, "mes:quotation:price", "mes:quote:list", "mes:quote:manage", "mes:quote:analyze"]))):
    return success_response(await service.prepare_cnc(identifier, line_id, body, user))


@router.post("/{identifier}/lines/{line_id}/adopt")
async def adopt(identifier: UUID, line_id: UUID, body: QuotationAdoptBody,
        user=Depends(require_permissions([LIST, "mes:quotation:price", "mes:quote:list"]))):
    return success_response(await service.adopt(identifier, line_id, body, user))


@router.post("/{identifier}/adoption-preview")
async def adoption_preview(identifier: UUID, body: QuotationAdoptionPreview,
        user=Depends(require_permissions([LIST, "mes:quotation:price", "mes:quote:list"]))):
    return success_response(await service.adoption_preview(identifier, body, user))


@router.post("/{identifier}/adopt-batch")
async def adopt_batch(identifier: UUID, body: QuotationBatchAdopt,
        user=Depends(require_permissions([LIST, "mes:quotation:price", "mes:quote:list"]))):
    return success_response(await service.adopt_batch(identifier, body, user))


@router.get("/{identifier}/export-contact")
async def export_contact(identifier: UUID, response: Response, user=Depends(require_permissions([LIST, EXPORT]))):
    async with get_session_context() as session:
        quote = await repository.get(session, identifier, user, EXPORT)
        response.headers["Cache-Control"] = "no-store"
        return success_response(await service.export_contact(session, quote, user))


@router.get("/{identifier}/export")
async def export(identifier: UUID, with_drawings: bool = False, user=Depends(require_permissions([LIST, EXPORT]))):
    return await export_file(identifier, with_drawings, user)


async def write_original(session, archive, binding, user, total, folder=""):
    original, raw = await files.read_content(session, binding.attachment_id, user=user)
    total += len(raw)
    if total > 200 * 1024 * 1024:
        raise AppException("打包原件超过 200MB，请分批下载", 413)
    name = Path(original.original_file_name.replace("\\", "/")).name
    path = folder + name
    number = 1
    while path in archive.NameToInfo:
        number += 1
        path = f"{folder}{number}_{name}"
    archive.writestr(path, raw)
    return total


@router.get("/{identifier}/lines/{line_id}/attachments")
async def line_archive(identifier: UUID, line_id: UUID, user=Depends(require_permissions([LIST]))):
    async with get_session_context() as session:
        quote = await repository.get(session, identifier, user, LIST)
        bindings = await repository.line_files(session, quote, line_id)
        if not bindings:
            raise AppException("该货品没有已保存的附件", 404)
        output = BytesIO()
        total = 0
        with ZipFile(output, "w", ZIP_DEFLATED) as archive:
            for binding in bindings:
                total = await write_original(session, archive, binding, user, total)
    return Response(output.getvalue(), media_type="application/zip",
                    headers={"Cache-Control": "no-store", "Content-Disposition": "attachment; filename=drawings.zip"})


@router.get("/{identifier}/lines/{line_id}/files/{attachment_id}/preview")
async def pdf_preview(identifier: UUID, line_id: UUID, attachment_id: UUID, user=Depends(require_permissions([LIST]))):
    content = await service.drawing_content(identifier, line_id, attachment_id, user)
    return success_response({"pages": await asyncio.to_thread(inspect_pdf, content)})


@router.get("/{identifier}/lines/{line_id}/files/{attachment_id}/preview/{page_no}")
async def pdf_page(identifier: UUID, line_id: UUID, attachment_id: UUID, page_no: int,
                   user=Depends(require_permissions([LIST]))):
    content = await service.drawing_content(identifier, line_id, attachment_id, user)
    return Response(await asyncio.to_thread(render_pdf_page, content, page_no), media_type="image/png",
                    headers={"Cache-Control": "no-store"})


@router.post("/{identifier}/export")
async def export_with_contact(identifier: UUID, body: QuotationExportContact, with_drawings: bool = False,
                              user=Depends(require_permissions([LIST, EXPORT]))):
    return await export_file(identifier, with_drawings, user, contact=body.model_dump())


async def export_file(identifier, with_drawings, user, *, contact=None):
    async with get_session_context() as session:
        quote = await repository.get(session, identifier, user, EXPORT)
        data = await service.data(session, quote, user)
        if contact is None:
            contact = await service.export_contact(session, quote, user)
        content = workbook(data, **contact)
        name = f"{quote.quote_no}_R{quote.revision}"
        media = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        suffix = ".xlsx"
        if with_drawings:
            output = BytesIO()
            total = 0
            with ZipFile(output, "w", ZIP_DEFLATED) as archive:
                archive.writestr(name+".xlsx", content)
                for index, line in enumerate(await repository.lines(session, quote), 1):
                    for binding in await repository.files(session, line.id):
                        total = await write_original(session, archive, binding, user, total, f"drawings/{index}/")
            content, media, suffix = output.getvalue(), "application/zip", ".zip"
    return Response(content, media_type=media, headers={"Content-Disposition": f"attachment; filename*=UTF-8''{url_quote(name+suffix)}",
                                                         "Cache-Control": "no-store"})
