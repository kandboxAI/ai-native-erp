"""学年收费统一入口，权限沿用原收费计划和标准维护权限。"""
from uuid import UUID
from typing import Literal
from fastapi.responses import Response
from fastapi import APIRouter,Depends,Query
from app.auth.dependencies import require_permissions
from app.core.response import success_response
from app.core.exceptions import AppException
from .fee_year_service import service
from .fee_year_schemas import YearSchemeCreate,YearProjectSave,YearConfirm,YearIssue
router=APIRouter(prefix='/fee/year-schemes',tags=['education:fee'])
read=require_permissions(['education:fee:plan'])
write=require_permissions(['education:fee:plan','ar_fee_standard:manage'])

@router.get('/options')
async def options(org_id:UUID|None=None,keyword:str=Query(default='',max_length=128),selected_student_ids:str=Query(default='',max_length=20000),user=Depends(read)):
    try:ids=[UUID(part) for part in selected_student_ids.split(',') if part]
    except ValueError:raise AppException('指定学生格式不正确',400)
    if len(ids)>500:raise AppException('指定学生数量过多，请缩小范围',400)
    return success_response(await service.options(user,org_id,keyword,ids))

@router.get('')
async def schemes(org_id:UUID|None=None,user=Depends(read)):
    return success_response(await service.list(user,org_id))

@router.post('')
async def create(body:YearSchemeCreate,user=Depends(write)):
    return success_response(await service.create(body,user))

@router.get('/{scheme_id}/price-template')
async def price_template(scheme_id:UUID,scope:Literal['grade','major','grade_major','class'],user=Depends(write)):
    content=await service.price_template(scheme_id,scope,user)
    return Response(content,media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',headers={'Content-Disposition':'attachment; filename="fee-price-template.xlsx"'})

@router.get('/{scheme_id}')
async def detail(scheme_id:UUID,user=Depends(read)):
    return success_response(await service.detail(scheme_id,user))

@router.delete('/{scheme_id}')
async def delete(scheme_id:UUID,revision:int=Query(ge=1),user=Depends(write)):
    return success_response(await service.delete(scheme_id,revision,user))

@router.post('/{scheme_id}/projects')
async def add_project(scheme_id:UUID,body:YearProjectSave,user=Depends(write)):
    return success_response(await service.save_project(scheme_id,body,user))

@router.put('/{scheme_id}/projects/{project_id}')
async def save_project(scheme_id:UUID,project_id:UUID,body:YearProjectSave,user=Depends(write)):
    return success_response(await service.save_project(scheme_id,body,user,project_id))

@router.delete('/{scheme_id}/projects/{project_id}')
async def remove_project(scheme_id:UUID,project_id:UUID,revision:int=Query(ge=1),user=Depends(write)):
    return success_response(await service.remove_project(scheme_id,project_id,revision,user))

@router.post('/{scheme_id}/confirm')
async def confirm(scheme_id:UUID,body:YearConfirm,user=Depends(write)):
    return success_response(await service.confirm(scheme_id,body,user))

@router.post('/{scheme_id}/issue')
async def issue(scheme_id:UUID,body:YearIssue,user=Depends(write)):
    return success_response(await service.issue(scheme_id,body,user))
