from uuid import UUID
from fastapi import APIRouter, Depends, Query, UploadFile, File
from fastapi.responses import Response
from app.auth.dependencies import require_permissions
from app.core.exceptions import AppException
from app.core.response import success_response
from .grade_service import PERM_VIEW, PERM_ENTRY
from . import remediation_service as service
from .remediation_schemas import RemediationWrite
from . import remediation_excel as excel

router=APIRouter(prefix='/grades/sheets',tags=['grade-remediation'])


@router.get('/{sheet_id}/remediation')
async def roster(sheet_id:UUID,page:int=Query(1,ge=1),page_size:int=Query(50,ge=1,le=100),
                 user=Depends(require_permissions([PERM_VIEW]))):
    return success_response(await service.read(sheet_id,user,page=page,page_size=page_size))


@router.post('/{sheet_id}/remediation')
async def save(sheet_id:UUID,payload:RemediationWrite,user=Depends(require_permissions([PERM_VIEW,PERM_ENTRY]))):
    return success_response(await service.write(sheet_id,payload,user))


@router.get('/{sheet_id}/remediation/template')
async def template(sheet_id:UUID,page:int=Query(1,ge=1),page_size:int=Query(50,ge=1,le=100),
                   user=Depends(require_permissions([PERM_VIEW,PERM_ENTRY]))):
    data=await service.read(sheet_id,user,page=page,page_size=page_size)
    return Response(excel.template(data),media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
                    headers={'Content-Disposition':'attachment; filename=remediation-template.xlsx'})


@router.post('/{sheet_id}/remediation/import')
async def import_results(sheet_id:UUID,file:UploadFile=File(...),user=Depends(require_permissions([PERM_VIEW,PERM_ENTRY]))):
    if not (file.filename or '').lower().endswith('.xlsx'):
        raise AppException('请上传.xlsx格式的补考重修模板',status_code=422)
    content=await file.read(10*1024*1024+1)
    if not content or len(content)>10*1024*1024:raise AppException('Excel不能为空且不能超过10MB',status_code=422)
    payload,errors,identities=excel.parse(content)
    if errors:return success_response({'valid':False,'saved':0,'errors':errors})
    result=await service.write(sheet_id,payload,user,identities=identities)
    return success_response({'valid':True,'errors':[],**result})
