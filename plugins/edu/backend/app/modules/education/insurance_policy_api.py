from datetime import date
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, Query, Request, UploadFile
from fastapi.responses import Response
from sqlmodel.ext.asyncio.session import AsyncSession

from app.auth.dependencies import require_permissions
from app.auth.schemas import AuthenticatedUser
from app.core.exceptions import AppException
from app.core.response import success_response
from app.framework.db.ids import uuid7
from app.framework.db.session import get_session

from . import insurance_purchase_notice_service as notices
from . import insurance_policy_service as service
from .insurance_policy_ocr import parse as parse_policy
from .import_excel import XLSX_MEDIA_TYPE, build_import_template, import_max_bytes
from .insurance_policy_schemas import (
    INSURANCE_TYPES, InsurancePurchaseNoticeInput, InsuranceType, InsuranceWaiverInput, PolicyImportInput, PolicyInput,
)

router = APIRouter(prefix="/insurance-policies")
Session = Annotated[AsyncSession, Depends(get_session)]
Viewer = Annotated[AuthenticatedUser, Depends(require_permissions([service.VIEW]))]
Manager = Annotated[AuthenticatedUser, Depends(require_permissions([service.VIEW, service.MANAGE]))]
Importer = Annotated[AuthenticatedUser, Depends(require_permissions([service.VIEW, service.IMPORT]))]
MobileViewer = Annotated[AuthenticatedUser, Depends(require_permissions([service.MOBILE_VIEW]))]
NoticeManager = Annotated[AuthenticatedUser, Depends(require_permissions([notices.MANAGE]))]


@router.get("")
async def list_policies(session: Session, user: Viewer, page: int = Query(1, ge=1),
                        page_size: int = Query(20, ge=1, le=100), keyword: str = Query("", max_length=160),
                        type_code: InsuranceType | None = None, effective_from: date | None = None,
                        effective_to: date | None = None):
    return success_response(await service.list_policies(session, user, page=page, page_size=page_size,
                            keyword=keyword.strip(), type_code=type_code,
                            effective_from=effective_from, effective_to=effective_to))


@router.get("/options")
async def options(session: Session, user: Viewer):
    return success_response(await service.options(session, user))


@router.get("/roster-template")
async def roster_template(user: Importer):
    return Response(build_import_template("policyRoster"), media_type=XLSX_MEDIA_TYPE,
                    headers={"Content-Disposition": "attachment; filename=insurance-roster.xlsx"})


@router.get("/mobile-records")
async def mobile_records(
    session: Session, user: MobileViewer, year: int | None = Query(None, ge=2000, le=2200),
    keyword: str = Query("", max_length=80), page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=50),
):
    result = await service.mobile_records(session, user, year=year, keyword=keyword, page=page, page_size=page_size)
    return success_response(result)


@router.get("/purchase-notices")
async def list_purchase_notices(session: Session, user: NoticeManager, page: int = Query(1, ge=1),
                                page_size: int = Query(20, ge=1, le=100)):
    return success_response(await notices.list_notices(session, user, page, page_size))


@router.get("/purchase-notices/options")
async def purchase_notice_options(session: Session, user: NoticeManager):
    return success_response(await notices.options(session, user))


@router.post("/purchase-notices", summary="发布学生保险购买通知")
async def publish_purchase_notice(body: InsurancePurchaseNoticeInput, session: Session, user: NoticeManager):
    return success_response(await notices.publish(session, user, body))


@router.get("/purchase-notices/{notice_id}/family")
async def family_purchase_notice(notice_id: UUID, session: Session, user: MobileViewer):
    return success_response(await notices.family_notice(session, user, notice_id))


@router.post("/purchase-notices/waivers/{target_id}", summary="确认学生保险放弃投保")
async def confirm_purchase_waiver(target_id: UUID, body: InsuranceWaiverInput, session: Session, user: MobileViewer):
    return success_response(await notices.confirm_waiver(session, user, target_id, body))


@router.get("/purchase-notices/{notice_id}/waivers")
async def purchase_notice_waivers(notice_id: UUID, session: Session, user: NoticeManager, page: int = Query(1, ge=1),
                                  page_size: int = Query(20, ge=1, le=100)):
    return success_response(await notices.results(session, user, notice_id, page, page_size))


@router.get("/{policy_id}")
async def detail(policy_id: UUID, session: Session, user: Viewer):
    return success_response(await service.detail(session, policy_id, user))


@router.get("/{policy_id}/students")
async def linked_students(
    policy_id: UUID, session: Session, user: Viewer, keyword: str = Query("", max_length=80),
    page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100),
):
    return success_response(await service.linked_students(
        session, policy_id, user, keyword=keyword, page=page, page_size=page_size,
    ))


@router.post("/parse", summary="识别学生保单文件")
async def parse_upload(user: Manager, file: Annotated[UploadFile, File()]):
    content = await file.read(service.DOCUMENT_MAX_BYTES + 1)
    return success_response(await parse_policy(content))


@router.post("/{policy_id}/attachments/{file_id}/parse", summary="识别学生保单附件")
async def parse_attachment(policy_id: UUID, file_id: UUID, session: Session, user: Manager):
    content = await service.read_parse_attachment(session, policy_id, file_id, user)
    return success_response(await parse_policy(content))


@router.post("", summary="新增学生保单")
async def create(payload: PolicyInput, session: Session, user: Manager):
    return success_response(await service.save(session, payload, user))


@router.put("/{policy_id}", summary="修改学生保单")
async def update(policy_id: UUID, payload: PolicyInput, session: Session, user: Manager):
    return success_response(await service.save(session, payload, user, policy_id))


@router.post("/{policy_id}/roster", summary="处理学生保单参保名单")
async def import_roster(policy_id: UUID, request: Request, session: Session, user: Importer,
                        insurance_year: Annotated[int, Form(ge=2000, le=2200)],
                        type_codes: Annotated[list[InsuranceType], Form(min_length=1)],
                        file: Annotated[UploadFile, File()], preview: Annotated[bool, Form()] = True):
    request_id = getattr(request.state, "audit_request_id", None) or uuid7()
    request.state.audit_request_id = request_id
    audit = request.state.operation_audit = {
        "module_code": "education", "target_type_code": "edu_insurance_policy", "target_id": policy_id,
        "action_code": "read" if preview else "import",
        "summary": "预览参保名单" if preview else "正式导入参保名单",
        "request_parameters": {
            "保单 ID": str(policy_id), "保险年度": insurance_year, "预览": "是" if preview else "否",
            "险种": "、".join(label for code, label in INSURANCE_TYPES.items() if code in type_codes),
        },
    }
    if not file.filename:
        raise AppException("请选择参保名单 Excel 文件")
    content = await file.read(import_max_bytes("policyRoster") + 1)
    payload = PolicyImportInput(insurance_year=insurance_year, type_codes=set(type_codes))
    result = await service.import_roster(
        session, policy_id, payload, content, file.filename, user, preview=preview, request_id=request_id,
    )
    audit["response_summary"] = {
        "名单行数": result["rows"], "匹配人数": result["matched"], "变更人数": result["changed"],
        "跳过行数": result["skipped"], "异常行数": len({error.row for error in result["errors"]}),
    }
    return success_response(result)
