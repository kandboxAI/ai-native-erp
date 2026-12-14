from __future__ import annotations

from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, UploadFile
from fastapi.responses import Response

from app.auth.dependencies import get_current_user
from app.auth.schemas import AuthenticatedUser
from app.core.exceptions import AppException
from app.core.response import success_response

from .import_excel import XLSX_MEDIA_TYPE, build_import_template, import_max_bytes
from .import_service import import_service
from .insurance_policy_schemas import InsuranceType
from .repository import ENTITY_SPECS


router = APIRouter()


@router.get("/import/template")
async def download_import_template(
    entity: str,
    current_user: AuthenticatedUser = Depends(get_current_user),
) -> Response:
    if entity == "feeStructure":
        if "ar_fee_standard:manage" not in current_user.permissions:
            raise AppException("缺少收费标准维护权限", 403)
        content = build_import_template(entity)
        return Response(content=content, media_type=XLSX_MEDIA_TYPE,
                        headers={"Content-Disposition": "attachment; filename=fee-standards-template.xlsx"})
    spec = ENTITY_SPECS.get(entity)
    if spec is None:
        raise AppException(f"不支持的导入类型：{entity}")
    import_service._import_permission(current_user, spec, entity)
    room_types = None
    if entity == 'room':
        from app.modules.dictionary.service import service as dictionary_service
        options = await dictionary_service.options(['edu_room_type'])
        room_types = {r['item_name']: r['item_code'] for r in options.get('edu_room_type', [])}
    content = build_import_template(entity, room_types=room_types)
    filename = quote(f"教务基础数据-{entity}-导入模板.xlsx")
    return Response(
        content=content,
        media_type=XLSX_MEDIA_TYPE,
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{filename}"},
    )


@router.post("/import")
async def import_education_data(
    response: Response,
    entity: str = Form(...),
    allow_update_existing: bool = Form(False),
    org_id: UUID | None = Form(None),
    file: UploadFile = File(...),
    insurance_type_codes: list[InsuranceType] | None = Form(None),
    current_user: AuthenticatedUser = Depends(get_current_user),
) -> dict:
    if entity == "teacher":
        response.headers["Cache-Control"] = "no-store"
    if not file.filename:
        raise AppException("请选择导入文件")
    content = await file.read(import_max_bytes(entity) + 1)
    if entity == "feeStructure":
        from .fee_standard_import import import_standards
        result = await import_standards(content, file.filename, current_user, allow_update_existing)
        return success_response(result.model_dump())
    result = await import_service.import_file(
        entity=entity,
        content=content,
        filename=file.filename,
        allow_update_existing=allow_update_existing,
        current_user=current_user,
        org_id=org_id,
        insurance_type_codes=insurance_type_codes,
    )
    return success_response(result.model_dump())


__all__ = ["router"]
